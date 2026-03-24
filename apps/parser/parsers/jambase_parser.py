import requests
import os
import json
import time
import random
import re
from datetime import datetime, timedelta

from apps.parser.base import BaseParser
from django.utils import timezone
from bs4 import BeautifulSoup

COUNTRY_CODES = {
    'indonesia': 'ID',
    'mexico': 'MX',
    'usa': 'US',
    'united states': 'US',
    'uk': 'GB',
    'united kingdom': 'GB',
    'germany': 'DE',
    'bali': 'ID',
}


class JamBaseParser(BaseParser):
    """Парсер JamBase: API → HTML scraping fallback"""

    API_URL = "https://www.jambase.com/jb-api/v1/events"
    SITE_URL = "https://www.jambase.com"

    def _get_country_code(self):
        """Определяем код страны из URL/имени или поля countries"""
        # Сначала проверяем поле countries из БД
        countries = self._get_countries()
        if countries:
            return countries[0]  # берём первую страну

        name = self.source.name.lower()
        url = self.source.url.lower()
        combined = f"{name} {url}"

        for key, code in COUNTRY_CODES.items():
            if key in combined:
                return code
        return ''

    def fetch_events(self):
        country_code = self._get_country_code()
        if not country_code:
            self.logger.warning(
                f"JamBase: can't determine country for {self.source.name}"
            )
            return []

        # Шаг 1: API (используем api_key из модели)
        events = self._fetch_via_api(country_code)
        if events:
            return events

        # Шаг 2: HTML scraping
        self.logger.info("JamBase: API failed, switching to HTML scraping")
        return self._fetch_via_html(country_code)

    def _fetch_via_api(self, country_code):
        """Загрузка через API"""
        # API-ключ: сначала из модели, потом из env
        api_key = (
            self._get_api_key()
            or os.getenv('JAMBASE_API_KEY', '')
        )

        if not api_key:
            self.logger.info("JamBase: no API key, skipping API")
            return []

        today = datetime.now().strftime('%Y-%m-%d')
        end_date = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d')

        params = {
            'apikey': api_key,
            'country': country_code,
            'eventDateFrom': today,
            'eventDateTo': end_date,
            'perPage': 50,
        }

        headers = {
            'User-Agent': self._get_random_ua(),
            'Accept': 'application/json',
            'Accept-Language': 'en-US,en;q=0.9',
            'Referer': 'https://www.jambase.com/',
        }

        try:
            response = requests.get(
                self.API_URL,
                params=params,
                headers=headers,
                timeout=30
            )

            if response.status_code in (401, 403, 404):
                self.logger.warning(
                    f"JamBase API {response.status_code} — "
                    f"key invalid or blocked"
                )
                return []

            if response.status_code != 200:
                self.logger.warning(
                    f"JamBase API status: {response.status_code}"
                )
                return []

            content_type = response.headers.get('Content-Type', '')
            if 'json' not in content_type:
                self.logger.warning(
                    f"JamBase API non-JSON response: {content_type}"
                )
                return []

            data = response.json()
            events = data.get('events', [])
            self.logger.info(
                f"JamBase API: {len(events)} events for {country_code}"
            )
            return events

        except requests.exceptions.RequestException as e:
            self.logger.warning(f"JamBase API error: {e}")
            return []
        except (ValueError, json.JSONDecodeError) as e:
            self.logger.warning(f"JamBase API JSON error: {e}")
            return []

    def _fetch_via_html(self, country_code):
        """HTML scraping fallback"""
        country_lower = country_code.lower()
        url = f"{self.SITE_URL}/concerts/{country_lower}"

        events = []
        page = 1
        max_pages = 5

        while page <= max_pages:
            page_url = f"{url}?page={page}" if page > 1 else url

            try:
                if page > 1:
                    time.sleep(random.uniform(2, 4))

                headers = {
                    'User-Agent': self._get_random_ua(),
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                    'Accept-Language': 'en-US,en;q=0.9',
                }

                response = requests.get(
                    page_url, headers=headers, timeout=30
                )

                if response.status_code == 200:
                    html = response.text
                else:
                    self.logger.info(
                        f"JamBase HTML {response.status_code}, "
                        f"trying Playwright..."
                    )
                    result = self._fetch_with_playwright(
                        url=page_url,
                        wait_selector='article, a[href*="/show/"]',
                        wait_time=6
                    )
                    if not result['success']:
                        break
                    html = result['html']

                if len(html) < 3000:
                    break

                page_events = self._parse_html_page(html)
                if not page_events:
                    break

                events.extend(page_events)
                self.logger.info(
                    f"JamBase HTML page={page}: "
                    f"{len(page_events)} events"
                )
                page += 1

            except Exception as e:
                self.logger.error(f"JamBase HTML error: {e}")
                break

        return events

    def _parse_html_page(self, html):
        """Парсинг HTML страницы"""
        events = []

        # JSON-LD
        jsonld_events = self._extract_jsonld(html)
        if jsonld_events:
            return jsonld_events

        # CSS fallback
        soup = BeautifulSoup(html, 'html.parser')
        links = soup.select('a[href*="/show/"]')
        seen = set()

        for link in links:
            href = link.get('href', '')
            if not href or href in seen:
                continue
            seen.add(href)

            title = link.get_text(strip=True)
            if len(title) < 3:
                continue

            full_url = (
                href if href.startswith('http')
                else f"{self.SITE_URL}{href}"
            )

            match = re.search(r'/show/([^/]+)', href)
            event_id = (
                match.group(1) if match
                else str(hash(href) & 0xFFFFFFFF)
            )

            events.append({
                'id': f'jb-{event_id}',
                'name': title[:200],
                'url': full_url,
                '_from_html': True,
            })

        return events

    def _extract_jsonld(self, html):
        """JSON-LD extraction"""
        events = []
        pattern = (
            r'<script[^>]*type="application/ld\+json"[^>]*>'
            r'(.*?)</script>'
        )
        matches = re.findall(pattern, html, re.DOTALL)

        for match in matches:
            try:
                data = json.loads(match)
                items = data if isinstance(data, list) else [data]
                for item in items:
                    if item.get('@type') in (
                        'Event', 'MusicEvent', 'Festival', 'Concert'
                    ):
                        location = item.get('location', {})
                        address = location.get('address', {})

                        events.append({
                            'id': item.get('identifier', ''),
                            'name': item.get('name', ''),
                            'url': item.get('url', ''),
                            'date': item.get('startDate', ''),
                            'endDate': item.get('endDate', ''),
                            'description': item.get('description', ''),
                            'imageUrl': item.get('image', ''),
                            'venue': {
                                'name': (
                                    location.get('name', '')
                                    if isinstance(location, dict)
                                    else ''
                                ),
                                'address': (
                                    address.get('streetAddress', '')
                                    if isinstance(address, dict)
                                    else str(address)
                                ),
                                'city': (
                                    address.get('addressLocality', '')
                                    if isinstance(address, dict)
                                    else ''
                                ),
                            },
                            'artists': [
                                {'name': p.get('name', '')}
                                for p in item.get('performer', [])
                                if isinstance(p, dict)
                            ],
                            '_from_jsonld': True,
                        })
            except (json.JSONDecodeError, TypeError, AttributeError):
                continue

        return events

    def parse_event(self, raw_data):
        """Конвертация → Event dict. Return ВСЕГДА выполняется."""
        country_code = self._get_country_code()

        venue = raw_data.get('venue', {}) or {}
        if isinstance(venue, str):
            venue = {'name': venue}

        artists = raw_data.get('artists', [])
        artist_names = [
            a.get('name', '')
            for a in artists
            if isinstance(a, dict) and a.get('name')
        ]

        # Дата начала
        event_date = None
        date_str = (
            raw_data.get('date', '')
            or raw_data.get('startDate', '')
        )
        if date_str:
            try:
                dt = datetime.fromisoformat(
                    date_str.replace('Z', '+00:00')
                )
                event_date = (
                    timezone.make_aware(dt)
                    if dt.tzinfo is None else dt
                )
            except (ValueError, TypeError):
                try:
                    from dateutil import parser as date_parser
                    dt = date_parser.parse(date_str)
                    event_date = (
                        timezone.make_aware(dt)
                        if dt.tzinfo is None else dt
                    )
                except (ValueError, TypeError):
                    pass

        # Дата окончания
        event_end = None
        end_str = raw_data.get('endDate', '')
        if end_str:
            try:
                dt = datetime.fromisoformat(
                    end_str.replace('Z', '+00:00')
                )
                event_end = (
                    timezone.make_aware(dt)
                    if dt.tzinfo is None else dt
                )
            except (ValueError, TypeError):
                pass

        ext_id = (
            raw_data.get('id', '')
            or f"jb-{hash(raw_data.get('url', '')) & 0xFFFFFFFF}"
        )

        source_url = (
            raw_data.get('url', '')
            or f"https://www.jambase.com/event/{raw_data.get('id', '')}"
        )

        # ← ИСПРАВЛЕН БАГ: return вне if
        return {
            'external_id': str(ext_id),
            'source_type': self.source.source_type,
            'source_url': source_url,
            'title': (
                raw_data.get('name', '')
                or raw_data.get('title', '')
            ),
            'description': raw_data.get('description', '') or '',
            'media_files': [],
            'country': country_code,
            'city': venue.get('city', ''),
            'venue_name': venue.get('name', ''),
            'venue_address': venue.get('address', ''),
            'location': '',
            'latitude': venue.get('latitude'),
            'longitude': venue.get('longitude'),
            'event_date': event_date,
            'event_end': event_end,
            'ticket_price': '',
            'ticket_price_min': None,
            'ticket_price_max': None,
            'ticket_url': raw_data.get('ticketUrl', ''),
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': artist_names,
            'genre': raw_data.get('genre', ''),
            'image_url': raw_data.get('imageUrl', '') or '',
            'raw_data': raw_data,
            'is_processed': True,
        }