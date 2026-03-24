import requests
import time
import random
import re
import json

from apps.parser.base import BaseParser
from django.utils import timezone
from datetime import datetime

COUNTRY_MAP = {
    'cairo':   {'country': 'EG', 'city': 'Cairo',   'lat': 30.0444, 'lng': 31.2357},
    'goa':     {'country': 'IN', 'city': 'Goa',     'lat': 15.2993, 'lng': 74.1240},
    'yerevan': {'country': 'AM', 'city': 'Yerevan', 'lat': 40.1792, 'lng': 44.4991},
    'dubai':   {'country': 'AE', 'city': 'Dubai',   'lat': 25.2048, 'lng': 55.2708},
}

# AllEvents.in: несколько возможных API-эндпоинтов
ALLEVENTS_API_URLS = [
    "https://allevents.in/api/index.php/events/web",
    "https://allevents.in/api/index.php/events/web/search",
]


class AllEventsParser(BaseParser):
    """
    Парсер AllEvents.in

    1. API (несколько эндпоинтов)
    2. Прямой HTML scraping
    3. Playwright fallback
    """

    def _get_location(self):
        url = self.source.url.lower()
        for key, location in COUNTRY_MAP.items():
            if key in url:
                return location
        return {'country': '', 'city': '', 'lat': 0, 'lng': 0}

    def _extract_city_from_url(self):
        url = self.source.url.lower()
        for key in COUNTRY_MAP:
            if key in url:
                return key
        return None

    def _extract_category_from_url(self):
        url = self.source.url.lower()
        parts = url.rstrip('/').split('/')
        if len(parts) >= 2:
            last = parts[-1]
            if last not in COUNTRY_MAP:
                return last
        return "all"

    def fetch_events(self):
        # Шаг 1: API
        events = self._fetch_via_api()
        if events:
            return events

        # Шаг 2: HTML (requests)
        self.logger.info("AllEvents: API не вернул данных, пробуем HTML")
        events = self._fetch_via_html()
        if events:
            return events

        # Шаг 3: Playwright
        self.logger.info("AllEvents: HTML не сработал, пробуем Playwright")
        return self._fetch_via_playwright()

    def _fetch_via_api(self):
        city_name = self._extract_city_from_url()
        location = self._get_location()
        category = self._extract_category_from_url()

        if not city_name:
            self.logger.warning(
                f"AllEvents: не удалось определить город из "
                f"{self.source.url}"
            )
            return []

        for api_url in ALLEVENTS_API_URLS:
            events = self._try_api_endpoint(
                api_url, city_name, location, category
            )
            if events:
                return events

        return []

    def _try_api_endpoint(self, api_url, city_name, location, category):
        events = []
        page = 1
        max_pages = 5

        while page <= max_pages:
            params = {
                "city": location.get('city', city_name.capitalize()),
                "category": category,
                "page": page,
            }

            if location.get('lat') and location.get('lng'):
                params["lat"] = location['lat']
                params["lng"] = location['lng']

            headers = {
                "User-Agent": self._get_random_ua(),
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "Referer": self.source.url,
                "Accept-Language": "en-US,en;q=0.9",
                "X-Requested-With": "XMLHttpRequest",
            }

            try:
                if page > 1:
                    time.sleep(random.uniform(1, 3))

                response = requests.get(
                    api_url,
                    params=params,
                    headers=headers,
                    timeout=30
                )

                self.logger.debug(
                    f"AllEvents API: {api_url} status={response.status_code}"
                )

                if response.status_code != 200:
                    self.logger.warning(
                        f"AllEvents API {response.status_code} at {api_url}"
                    )
                    return []

                content_type = response.headers.get('Content-Type', '')
                if 'json' not in content_type and 'javascript' not in content_type:
                    self.logger.debug(
                        f"AllEvents non-JSON: {content_type}"
                    )
                    return []

                data = response.json()

                if isinstance(data, dict):
                    items = (
                        data.get('data', [])
                        or data.get('events', [])
                        or data.get('items', [])
                    )
                elif isinstance(data, list):
                    items = data
                else:
                    items = []

                if not items:
                    break

                events.extend(items)
                self.logger.info(
                    f"AllEvents API page={page}: {len(items)} events"
                )
                page += 1

            except requests.exceptions.RequestException as e:
                self.logger.warning(f"AllEvents API error: {e}")
                return []
            except (ValueError, json.JSONDecodeError) as e:
                self.logger.warning(f"AllEvents JSON error: {e}")
                return []

        return events

    def _fetch_via_html(self):
        """Пробуем загрузить HTML напрямую (без Playwright)"""
        url = self.source.url

        headers = {
            "User-Agent": self._get_random_ua(),
            "Accept": (
                "text/html,application/xhtml+xml,"
                "application/xml;q=0.9,*/*;q=0.8"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
        }

        try:
            response = requests.get(
                url, headers=headers, timeout=30
            )

            if response.status_code != 200:
                self.logger.debug(
                    f"AllEvents HTML: {response.status_code}"
                )
                return []

            html = response.text

            if len(html) < 5000:
                self.logger.debug("AllEvents HTML: too short")
                return []

            events = self._parse_all_formats(html)
            if events:
                self.logger.info(
                    f"AllEvents HTML: {len(events)} events"
                )
            return events

        except requests.exceptions.RequestException as e:
            self.logger.debug(f"AllEvents HTML error: {e}")
            return []

    def _fetch_via_playwright(self):
        url = self.source.url
        events = []

        self.logger.info(f"AllEvents Playwright: loading {url}...")

        result = self._fetch_with_playwright(
            url=url,
            wait_selector=(
                'a[href*="/event/"], a[href*="/e/"], '
                'div[class*="event"], article, '
                'li[class*="event"], div[data-event]'
            ),
            wait_time=10
        )

        if not result['success']:
            self.logger.error(
                f"AllEvents Playwright failed: {result.get('error')}"
            )
            return []

        html = result['html']
        html_len = len(html)
        self.logger.info(
            f"AllEvents Playwright: HTML length = {html_len}"
        )

        if html_len < 5000:
            self.logger.warning("AllEvents: HTML too short — WAF block")
            return []

        events = self._parse_all_formats(html)
        self.logger.info(
            f"AllEvents Playwright: {len(events)} events from HTML"
        )
        return events

    def _parse_all_formats(self, html):
        """Пробуем все способы извлечения событий из HTML"""

        # 1. JSON-LD
        events = self._extract_jsonld(html)
        if events:
            return events

        # 2. __NEXT_DATA__ (если это Next.js)
        events = self._extract_next_data(html)
        if events:
            return events

        # 3. Inline JSON (встроенные данные)
        events = self._extract_inline_json(html)
        if events:
            return events

        # 4. CSS-селекторы
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, 'html.parser')
        events = []
        seen_urls = set()

        selectors = [
            'a[href*="/event/"]',
            'a[href*="/e/"]',
            'a[href*="allevents.in/"][href*="event"]',
        ]

        links = []
        for sel in selectors:
            links.extend(soup.select(sel))

        for link in links:
            try:
                href = link.get('href', '')
                if not href or href in seen_urls:
                    continue
                seen_urls.add(href)

                title_el = link.select_one(
                    'h3, h4, h2, .title, .event-title, span'
                )
                title = (
                    title_el.get_text(strip=True)
                    if title_el
                    else link.get_text(strip=True)
                )

                if len(title) < 5:
                    continue

                full_url = (
                    href if href.startswith('http')
                    else f'https://allevents.in{href}'
                )

                events.append({
                    'event_id': f'ae-{hash(href) & 0xFFFFFFFF}',
                    'eventname': title[:200],
                    'event_url': full_url,
                    '_from_html': True,
                })

            except Exception:
                continue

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
                        'Event', 'MusicEvent', 'SocialEvent'
                    ):
                        loc = item.get('location', {})
                        events.append({
                            'event_id': item.get('identifier', ''),
                            'eventname': item.get('name', ''),
                            'event_url': item.get('url', ''),
                            'start_date': item.get('startDate', ''),
                            'end_date': item.get('endDate', ''),
                            'description': item.get('description', ''),
                            'banner_url': item.get('image', ''),
                            'venue': (
                                loc.get('name', '')
                                if isinstance(loc, dict) else ''
                            ),
                            '_from_jsonld': True,
                        })
            except (json.JSONDecodeError, TypeError):
                continue

        return events

    def _extract_next_data(self, html):
        """Извлечение из Next.js __NEXT_DATA__"""
        match = re.search(
            r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>',
            html, re.DOTALL
        )
        if not match:
            return []

        try:
            data = json.loads(match.group(1))
            events = []
            self._find_events_in_obj(data, events)
            return events
        except (json.JSONDecodeError, TypeError):
            return []

    def _extract_inline_json(self, html):
        """Поиск JSON-массивов с событиями в inline-скриптах"""
        events = []
        # Ищем паттерны типа window.__data = [...] или var events = [...]
        patterns = [
            r'window\.__data\s*=\s*(\[.*?\]);',
            r'var\s+events?\s*=\s*(\[.*?\]);',
            r'"events"\s*:\s*(\[.*?\])',
        ]

        for pattern in patterns:
            matches = re.findall(pattern, html, re.DOTALL)
            for match in matches:
                try:
                    data = json.loads(match)
                    if isinstance(data, list) and data:
                        for item in data:
                            if isinstance(item, dict) and (
                                item.get('name')
                                or item.get('eventname')
                                or item.get('title')
                            ):
                                events.append({
                                    'event_id': (
                                        item.get('event_id', '')
                                        or item.get('id', '')
                                        or f"ae-{hash(str(item)) & 0xFFFFFFFF}"
                                    ),
                                    'eventname': (
                                        item.get('eventname', '')
                                        or item.get('name', '')
                                        or item.get('title', '')
                                    ),
                                    'event_url': (
                                        item.get('event_url', '')
                                        or item.get('url', '')
                                    ),
                                    'start_date': (
                                        item.get('start_date', '')
                                        or item.get('startDate', '')
                                    ),
                                    'venue': (
                                        item.get('venue', '')
                                        or item.get('venue_name', '')
                                    ),
                                    '_from_inline': True,
                                })
                except (json.JSONDecodeError, TypeError):
                    continue

        return events

    def _find_events_in_obj(self, obj, results, depth=0):
        """Рекурсивный поиск объектов-событий"""
        if depth > 8:
            return

        if isinstance(obj, dict):
            if (
                (obj.get('name') or obj.get('eventname'))
                and (obj.get('url') or obj.get('event_url')
                     or obj.get('startDate'))
            ):
                results.append({
                    'event_id': (
                        obj.get('event_id', '')
                        or obj.get('id', '')
                        or f"ae-{hash(str(obj.get('url', ''))) & 0xFFFFFFFF}"
                    ),
                    'eventname': (
                        obj.get('eventname', '')
                        or obj.get('name', '')
                    ),
                    'event_url': (
                        obj.get('event_url', '')
                        or obj.get('url', '')
                    ),
                    'start_date': obj.get('startDate', ''),
                    'venue': obj.get('venue', ''),
                    '_from_next': True,
                })
            else:
                for v in obj.values():
                    self._find_events_in_obj(v, results, depth + 1)

        elif isinstance(obj, list):
            for item in obj:
                self._find_events_in_obj(item, results, depth + 1)

    def parse_event(self, raw_data):
        location = self._get_location()

        event_date = None
        date_str = (
            raw_data.get('start_date', '')
            or raw_data.get('startDate', '')
            or raw_data.get('date', '')
        )
        if date_str:
            try:
                from dateutil import parser as date_parser
                dt = date_parser.parse(date_str)
                event_date = (
                    timezone.make_aware(dt)
                    if dt.tzinfo is None else dt
                )
            except (ValueError, TypeError):
                pass

        event_end = None
        end_str = (
            raw_data.get('end_date', '')
            or raw_data.get('endDate', '')
        )
        if end_str:
            try:
                from dateutil import parser as date_parser
                dt = date_parser.parse(end_str)
                event_end = (
                    timezone.make_aware(dt)
                    if dt.tzinfo is None else dt
                )
            except (ValueError, TypeError):
                pass

        ext_id = (
            raw_data.get('event_id', '')
            or raw_data.get('id', '')
            or f"ae-{hash(raw_data.get('event_url', '')) & 0xFFFFFFFF}"
        )

        source_url = (
            raw_data.get('event_url', '')
            or raw_data.get('url', '')
        )

        return {
            'external_id': str(ext_id),
            'source_type': 'SITE',
            'source_url': source_url,
            'title': (
                raw_data.get('eventname', '')
                or raw_data.get('name', '')
                or raw_data.get('title', '')
            ),
            'description': raw_data.get('description', '') or '',
            'media_files': [],
            'country': self._normalize_country(location.get('country', '')),
            'city': (
                raw_data.get('city', '')
                or location.get('city', '')
            ),
            'venue_name': (
                raw_data.get('venue', '')
                or raw_data.get('venue_name', '')
            ),
            'venue_address': raw_data.get('location', '') or '',
            'location': '',
            'latitude': None,
            'longitude': None,
            'event_date': event_date,
            'event_end': event_end,
            'ticket_price': '',
            'ticket_price_min': None,
            'ticket_price_max': None,
            'ticket_url': '',
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': [],
            'genre': '',
            'image_url': (
                raw_data.get('banner_url', '')
                or raw_data.get('image', '')
                or raw_data.get('imageUrl', '')
                or ''
            ),
            'raw_data': raw_data,
            'is_processed': True,
        }