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

# AllEvents.in имеет внутренний API, используемый их фронтендом
ALLEVENTS_API_URL = "https://allevents.in/api/index.php/events/web"


class AllEventsParser(BaseParser):
    """
    Парсер AllEvents.in

    Стратегия:
    1. Сначала пробуем API (быстро, без блокировок)
    2. Если API не работает — Playwright с эмуляцией поведения
    """

    def _get_location(self):
        """Определяем город из URL источника"""
        url = self.source.url.lower()
        for key, location in COUNTRY_MAP.items():
            if key in url:
                return location
        return {'country': '', 'city': '', 'lat': 0, 'lng': 0}

    def _extract_city_from_url(self):
        """Извлекаем название города из URL"""
        url = self.source.url.lower()
        for key in COUNTRY_MAP:
            if key in url:
                return key
        return None

    def _extract_category_from_url(self):
        """Извлекаем категорию из URL (parties, concerts и т.д.)"""
        url = self.source.url.lower()
        # URL вида: https://allevents.in/cairo/parties
        parts = url.rstrip('/').split('/')
        if len(parts) >= 2:
            last = parts[-1]
            # Проверяем, что это не город, а категория
            if last not in COUNTRY_MAP:
                return last
        return "all"

    def fetch_events(self):
        """Загрузка событий: API → Playwright fallback"""

        # Шаг 1: пробуем API
        events = self._fetch_via_api()
        if events:
            return events

        # Шаг 2: Playwright fallback
        self.logger.info("AllEvents: API не вернул данных, пробуем Playwright")
        return self._fetch_via_playwright()

    def _fetch_via_api(self):
        """Загрузка через внутренний API AllEvents.in"""
        city_name = self._extract_city_from_url()
        location = self._get_location()
        category = self._extract_category_from_url()

        if not city_name:
            self.logger.warning(
                f"AllEvents: не удалось определить город из {self.source.url}"
            )
            return []

        events = []
        page = 1
        max_pages = 5

        while page <= max_pages:
            params = {
                "city": location.get('city', city_name.capitalize()),
                "category": category,
                "page": page,
            }

            # Если есть координаты — добавляем
            if location.get('lat') and location.get('lng'):
                params["lat"] = location['lat']
                params["lng"] = location['lng']

            headers = {
                "User-Agent": self._get_random_ua(),
                "Accept": "application/json",
                "Referer": self.source.url,
                "Accept-Language": "en-US,en;q=0.9",
            }

            try:
                if page > 1:
                    time.sleep(random.uniform(1, 3))

                response = requests.get(
                    ALLEVENTS_API_URL,
                    params=params,
                    headers=headers,
                    timeout=30
                )

                self.logger.debug(
                    f"AllEvents API: status={response.status_code}, "
                    f"url={response.url}"
                )

                if response.status_code != 200:
                    self.logger.warning(
                        f"AllEvents API returned {response.status_code}"
                    )
                    return []

                # Проверяем, что это JSON
                content_type = response.headers.get('Content-Type', '')
                if 'json' not in content_type and 'javascript' not in content_type:
                    self.logger.warning(
                        f"AllEvents API returned non-JSON: {content_type}"
                    )
                    return []

                data = response.json()

                # Формат ответа может отличаться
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
                    f"AllEvents API page={page}: {len(items)} events "
                    f"(total: {len(events)})"
                )

                page += 1

            except requests.exceptions.RequestException as e:
                self.logger.warning(f"AllEvents API request failed: {e}")
                return []
            except (ValueError, json.JSONDecodeError) as e:
                self.logger.warning(f"AllEvents API JSON error: {e}")
                return []

        return events

    def _fetch_via_playwright(self):
        """Fallback: Playwright с эмуляцией поведения"""
        url = self.source.url
        events = []

        self.logger.info(f"AllEvents Playwright: loading {url}...")

        result = self._fetch_with_playwright(
            url=url,
            wait_selector='a[href*="/event/"], div.event-card, article',
            wait_time=8
        )

        if not result['success']:
            self.logger.error(
                f"AllEvents Playwright failed: {result.get('error')}"
            )
            return []

        html = result['html']
        html_len = len(html)
        self.logger.info(f"AllEvents Playwright: HTML length = {html_len}")

        # Если HTML слишком короткий — WAF заглушка
        if html_len < 5000:
            self.logger.warning(
                "AllEvents: HTML too short — likely WAF block page"
            )
            return []

        # Пробуем извлечь JSON-LD данные из HTML
        events_from_jsonld = self._extract_jsonld(html)
        if events_from_jsonld:
            self.logger.info(
                f"AllEvents: extracted {len(events_from_jsonld)} events "
                f"from JSON-LD"
            )
            return events_from_jsonld

        # Fallback на CSS-селекторы
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, 'html.parser')

        # Ищем ссылки на события
        links = soup.select('a[href*="/event/"], a[href*="/e/"]')
        seen_urls = set()

        for link in links:
            try:
                href = link.get('href', '')
                if not href or href in seen_urls:
                    continue
                seen_urls.add(href)

                # Ищем текст заголовка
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
                    href
                    if href.startswith('http')
                    else f'https://allevents.in{href}'
                )

                events.append({
                    'event_id': f'ae-{hash(href) & 0xFFFFFFFF}',
                    'eventname': title[:200],
                    'event_url': full_url,
                    '_from_playwright': True,
                })

            except Exception as e:
                self.logger.debug(f"AllEvents: error parsing link: {e}")
                continue

        self.logger.info(
            f"AllEvents Playwright: found {len(events)} events from HTML"
        )
        return events

    def _extract_jsonld(self, html):
        """Извлечение событий из JSON-LD (schema.org)"""
        import re
        events = []

        pattern = r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>'
        matches = re.findall(pattern, html, re.DOTALL)

        for match in matches:
            try:
                data = json.loads(match)
                items = data if isinstance(data, list) else [data]
                for item in items:
                    if item.get('@type') in ('Event', 'MusicEvent', 'SocialEvent'):
                        events.append({
                            'event_id': item.get('identifier', ''),
                            'eventname': item.get('name', ''),
                            'event_url': item.get('url', ''),
                            'start_date': item.get('startDate', ''),
                            'end_date': item.get('endDate', ''),
                            'description': item.get('description', ''),
                            'banner_url': item.get('image', ''),
                            'venue': (
                                item.get('location', {}).get('name', '')
                                if isinstance(item.get('location'), dict)
                                else ''
                            ),
                            '_from_jsonld': True,
                        })
            except (json.JSONDecodeError, TypeError):
                continue

        return events

    def parse_event(self, raw_data):
        """Преобразование сырых данных → dict для Event модели"""
        location = self._get_location()

        # Парсим дату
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

        # Event end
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

        # external_id
        ext_id = (
            raw_data.get('event_id', '')
            or raw_data.get('id', '')
            or f"ae-{hash(raw_data.get('event_url', '')) & 0xFFFFFFFF}"
        )

        # source_url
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
            'country': location.get('country', ''),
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