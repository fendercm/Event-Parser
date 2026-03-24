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
        countries = self._get_countries()
        if countries:
            return countries[0]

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

        events = self._fetch_via_api(country_code)
        if events:
            return events

        self.logger.info("JamBase: API failed, switching to HTML scraping")
        return self._fetch_via_html(country_code)

    def _fetch_via_api(self, country_code):
        api_key = self._get_api_key() or os.getenv('JAMBASE_API_KEY', '')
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
                    f"JamBase API {response.status_code}"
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
                    f"JamBase API non-JSON: {content_type}"
                )
                return []

            data = response.json()
            events = data.get('events', [])

            # ========== DEBUG: проверяем структуру первого события ==========
            if events:
                first = events[0]
                self.logger.info(
                    f"JamBase API: {len(events)} events. "
                    f"First event keys: {list(first.keys())}"
                )
                loc = first.get('location', {})
                if isinstance(loc, dict):
                    self.logger.info(
                        f"  location.name = {loc.get('name', '?')}, "
                        f"  address keys = "
                        f"{list(loc.get('address', {}).keys()) if isinstance(loc.get('address'), dict) else loc.get('address', '?')}"
                    )
                else:
                    self.logger.info(f"  location = {loc}")

                # Проверяем есть ли venue ключ (вдруг формат другой)
                if 'venue' in first:
                    self.logger.info(f"  venue = {first['venue']}")
            # ================================================================

            return events

        except requests.exceptions.RequestException as e:
            self.logger.warning(f"JamBase API error: {e}")
            return []
        except (ValueError, json.JSONDecodeError) as e:
            self.logger.warning(f"JamBase API JSON error: {e}")
            return []

    def _fetch_via_html(self, country_code):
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
                    'Accept': (
                        'text/html,application/xhtml+xml,'
                        'application/xml;q=0.9,*/*;q=0.8'
                    ),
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
        events = []

        jsonld_events = self._extract_jsonld(html)
        if jsonld_events:
            return jsonld_events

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
                        # Нормализуем в единый формат (schema.org)
                        # JSON-LD уже в schema.org формате — передаём как есть
                        events.append(item)
            except (json.JSONDecodeError, TypeError, AttributeError):
                continue

        return events

    # ==================== ГЛАВНОЕ ИСПРАВЛЕНИЕ ====================

    def _extract_venue(self, raw_data):
        """
        Извлечение данных площадки из ЛЮБОГО формата:
        - JamBase API:  raw_data['location'] (schema.org)
        - JSON-LD:      raw_data['location'] (schema.org)
        - HTML scraper:  может не быть
        - Старый формат: raw_data['venue']

        Returns:
            dict с ключами: name, address, city, region,
                            country, latitude, longitude
        """
        result = {
            'name': '',
            'address': '',
            'city': '',
            'region': '',
            'country': '',
            'latitude': None,
            'longitude': None,
        }

        # === Вариант 1: 'location' (schema.org / JamBase API) ===
        loc = raw_data.get('location')
        if isinstance(loc, dict):
            result['name'] = loc.get('name', '')

            addr = loc.get('address', {})
            if isinstance(addr, dict):
                result['address'] = addr.get('streetAddress', '')
                result['city'] = addr.get('addressLocality', '')
                result['region'] = addr.get('addressRegion', '')
                result['country'] = addr.get('addressCountry', '')

                # Если streetAddress пустой, собираем полный адрес
                if not result['address']:
                    parts = [
                        addr.get('streetAddress', ''),
                        addr.get('addressLocality', ''),
                        addr.get('addressRegion', ''),
                        addr.get('postalCode', ''),
                    ]
                    result['address'] = ', '.join(
                        p for p in parts if p
                    )
            elif isinstance(addr, str):
                result['address'] = addr

            geo = loc.get('geo', {})
            if isinstance(geo, dict):
                result['latitude'] = geo.get('latitude')
                result['longitude'] = geo.get('longitude')

        elif isinstance(loc, str):
            result['name'] = loc

        # === Вариант 2: 'venue' (старый/кастомный формат) ===
        if not result['name']:
            venue = raw_data.get('venue', {})
            if isinstance(venue, dict):
                result['name'] = venue.get('name', '')
                result['address'] = (
                    venue.get('address', '')
                    or venue.get('streetAddress', '')
                )
                result['city'] = (
                    venue.get('city', '')
                    or venue.get('addressLocality', '')
                )
                result['latitude'] = venue.get('latitude')
                result['longitude'] = venue.get('longitude')
            elif isinstance(venue, str):
                result['name'] = venue

        # === Вариант 3: поля верхнего уровня ===
        if not result['name']:
            result['name'] = (
                raw_data.get('venue_name', '')
                or raw_data.get('venueName', '')
            )
        if not result['address']:
            result['address'] = (
                raw_data.get('venue_address', '')
                or raw_data.get('venueAddress', '')
            )

        return result

    def _extract_artists(self, raw_data):
        """
        Извлечение артистов из ЛЮБОГО формата:
        - JamBase API:  raw_data['performer'] (schema.org)
        - Кастомный:    raw_data['artists']
        """
        # Пробуем оба ключа
        artists_raw = (
            raw_data.get('performer', [])
            or raw_data.get('artists', [])
            or []
        )

        if not isinstance(artists_raw, list):
            artists_raw = [artists_raw]

        names = []
        for a in artists_raw:
            if isinstance(a, dict):
                name = a.get('name', '')
                if name:
                    names.append(name)
            elif isinstance(a, str) and a:
                names.append(a)

        return names

    def _extract_ticket_url(self, raw_data):
        """Извлечение URL билетов из schema.org offers"""
        # schema.org format
        offers = raw_data.get('offers', {})
        if isinstance(offers, dict):
            return offers.get('url', '')
        if isinstance(offers, list) and offers:
            first = offers[0]
            if isinstance(first, dict):
                return first.get('url', '')

        return raw_data.get('ticketUrl', '') or ''

    def parse_event(self, raw_data):
        """Конвертация → Event dict"""
        country_code = self._get_country_code()

        # ===== VENUE (исправлено!) =====
        venue = self._extract_venue(raw_data)

        # ===== ARTISTS (исправлено!) =====
        artist_names = self._extract_artists(raw_data)

        # ===== TICKET URL =====
        ticket_url = self._extract_ticket_url(raw_data)

        # ===== ДАТА НАЧАЛА =====
        event_date = None
        date_str = (
            raw_data.get('startDate', '')
            or raw_data.get('date', '')
        )
        if date_str:
            event_date = self._parse_date(date_str)

        # ===== ДАТА ОКОНЧАНИЯ =====
        event_end = None
        end_str = raw_data.get('endDate', '')
        if end_str:
            event_end = self._parse_date(end_str)

        # ===== EXTERNAL ID =====
        ext_id = (
            raw_data.get('identifier', '')       # schema.org
            or raw_data.get('id', '')
            or f"jb-{hash(raw_data.get('url', '')) & 0xFFFFFFFF}"
        )

        # ===== SOURCE URL =====
        source_url = (
            raw_data.get('url', '')
            or f"https://www.jambase.com/event/{raw_data.get('id', '')}"
        )

        # ===== IMAGE =====
        image = raw_data.get('image', '') or ''
        if isinstance(image, list) and image:
            image = image[0]
        if isinstance(image, dict):
            image = image.get('url', '')

        # ===== ГОРОД: из venue → из country_code =====
        city = venue.get('city', '')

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
            'country': self._normalize_country(
                venue.get('country', '') or country_code
            ),
            'city': city,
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
            'ticket_url': ticket_url,
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': artist_names,
            'genre': raw_data.get('genre', ''),
            'image_url': image,
            'raw_data': raw_data,
            'is_processed': True,
        }

    def _parse_date(self, date_str):
        """Парсинг даты из различных форматов"""
        if not date_str:
            return None
        try:
            dt = datetime.fromisoformat(
                date_str.replace('Z', '+00:00')
            )
            return (
                timezone.make_aware(dt)
                if dt.tzinfo is None else dt
            )
        except (ValueError, TypeError):
            pass

        try:
            from dateutil import parser as date_parser
            dt = date_parser.parse(date_str)
            return (
                timezone.make_aware(dt)
                if dt.tzinfo is None else dt
            )
        except (ValueError, TypeError):
            pass

        return None