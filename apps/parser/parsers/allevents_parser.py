import time
import random
import re
import json

from apps.parser.base import BaseParser
from django.utils import timezone
from datetime import datetime

CITY_MAP = {
    'cairo':   {'country': 'EG', 'city': 'Cairo'},
    'goa':     {'country': 'IN', 'city': 'Goa'},
    'yerevan': {'country': 'AM', 'city': 'Yerevan'},
    'dubai':   {'country': 'AE', 'city': 'Dubai'},
}


class AllEventsParser(BaseParser):
    """
    AllEvents.in — данные в window.events_data = [...]
    Использует curl_cffi для обхода TLS-fingerprinting.
    """

    def _get_location(self):
        url = self.source.url.lower()
        for key, loc in CITY_MAP.items():
            if key in url:
                return loc
        return {'country': '', 'city': ''}

    def fetch_events(self):
        # Шаг 1: curl_cffi (обход TLS fingerprint)
        events = self._fetch_with_curl_cffi()
        if events:
            return events

        # Шаг 2: обычный requests (вдруг разбанили)
        events = self._fetch_with_requests()
        if events:
            return events

        # Шаг 3: Playwright
        self.logger.info("AllEvents: trying Playwright")
        events = self._fetch_with_pw()
        if events:
            return events

        self.logger.warning(
            f"AllEvents: all methods failed for "
            f"{self.source.url}"
        )
        return []

    def _fetch_with_curl_cffi(self):
        """curl_cffi имитирует TLS-отпечаток Chrome"""
        try:
            from curl_cffi import requests as cffi_requests
        except ImportError:
            self.logger.debug(
                "curl_cffi not installed, skipping"
            )
            return []

        url = self.source.url

        try:
            # Задержка чтобы не попасть в rate limit
            time.sleep(random.uniform(3, 6))

            resp = cffi_requests.get(
                url,
                impersonate="chrome124",
                timeout=30,
                headers={
                    'Accept': 'text/html',
                    'Accept-Language': 'en-US,en;q=0.9',
                },
            )

            self.logger.info(
                f"AllEvents curl_cffi: "
                f"{resp.status_code}, "
                f"{len(resp.text)} bytes"
            )

            if resp.status_code != 200:
                return []

            html = resp.text
            if len(html) < 5000:
                self.logger.warning(
                    "AllEvents: HTML too short "
                    "(likely block page)"
                )
                return []

            events = self._extract_events_data(html)
            if events:
                self.logger.info(
                    f"AllEvents curl_cffi: "
                    f"{len(events)} events"
                )
            return events

        except Exception as e:
            self.logger.warning(
                f"AllEvents curl_cffi error: {e}"
            )
            return []

    def _fetch_with_requests(self):
        """Обычный requests как fallback"""
        resp = self._request_with_retry(
            'GET', self.source.url,
            max_retries=1, timeout=30,
            headers={
                'User-Agent': self._get_random_ua(),
                'Accept': 'text/html',
                'Accept-Language': 'en-US,en;q=0.9',
            }
        )

        if not resp or resp.status_code != 200:
            return []

        html = resp.text
        if len(html) < 5000:
            return []

        return self._extract_events_data(html)

    def _fetch_with_pw(self):
        """Playwright fallback"""
        result = self._fetch_with_playwright(
            url=self.source.url,
            wait_selector='[data-eid], div[class*="event"]',
            wait_time=12
        )

        if not result['success']:
            return []

        html = result['html']
        if len(html) < 5000:
            return []

        return self._extract_events_data(html)

    def _extract_events_data(self, html):
        """
        Извлечение из window.events_data = [...]
        """
        patterns = [
            r'window\.events_data\s*=\s*(\[.*?\])\s*;',
            r'window\.events_data\s*=\s*(\[.*?\])(?:\s*$|\s*<)',
            r'events_data\s*=\s*(\[.*?\])\s*;',
        ]

        for pattern in patterns:
            match = re.search(pattern, html, re.DOTALL)
            if match:
                raw_json = match.group(1)
                try:
                    data = json.loads(raw_json)
                    if isinstance(data, list) and data:
                        self.logger.info(
                            f"AllEvents: {len(data)} events "
                            f"from events_data"
                        )
                        return data
                except json.JSONDecodeError:
                    # Попытка починить обрезанный JSON
                    events = self._fix_json(raw_json)
                    if events:
                        return events

        # Fallback: ищем элементы с data-eid
        return self._extract_from_html(html)

    def _fix_json(self, raw):
        """Починка обрезанного JSON"""
        for end_pos in [
            raw.rfind('}]'),
            raw.rfind('}'),
        ]:
            if end_pos > 0:
                try:
                    candidate = raw[:end_pos + 1]
                    if not candidate.endswith(']'):
                        candidate += ']'
                    data = json.loads(candidate)
                    if isinstance(data, list):
                        return data
                except json.JSONDecodeError:
                    continue
        return []

    def _extract_from_html(self, html):
        """Fallback: data-eid элементы + city-slug ссылки"""
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, 'html.parser')
        events = []
        seen = set()

        # data-eid
        for el in soup.find_all(attrs={'data-eid': True}):
            eid = el.get('data-eid', '')
            if not eid or eid in seen:
                continue
            seen.add(eid)

            link = el.find('a', href=True)
            href = (
                link.get('href', '') if link
                else el.get('data-href', '')
                or el.get('data-link', '')
            )

            title_el = el.find(['h3', 'h4', 'h2', 'span'])
            title = (
                title_el.get_text(strip=True)
                if title_el
                else el.get('data-name', '')
            )

            if not title or len(title) < 3:
                continue

            full_url = (
                href if href and href.startswith('http')
                else f'https://allevents.in{href}'
                if href else ''
            )

            events.append({
                'event_id': eid,
                'eventname': title[:200],
                'event_url': full_url,
            })

        # city/slug ссылки
        if not events:
            loc = self._get_location()
            city = loc.get('city', '').lower()
            if city:
                skip = {
                    'concerts', 'parties', 'music',
                    'all', 'performances', 'festivals',
                    'workshops', 'sports',
                }
                for link in soup.find_all(
                    'a', href=re.compile(rf'/{city}/\w')
                ):
                    href = link.get('href', '')
                    slug = href.rstrip('/').split('/')[-1]
                    if slug in skip or href in seen:
                        continue
                    seen.add(href)

                    title = link.get_text(strip=True)
                    if len(title) < 5 or len(title) > 200:
                        continue

                    full = (
                        href if href.startswith('http')
                        else f'https://allevents.in{href}'
                    )

                    events.append({
                        'event_id': f'ae-{hash(href) & 0xFFFFFFFF}',
                        'eventname': title,
                        'event_url': full,
                    })

        return events

    def parse_event(self, raw):
        loc = self._get_location()
        country = self._normalize_country(
            loc.get('country', '')
        )

        # Даты (AllEvents использует unix timestamps)
        event_date = None
        for key in [
            'start_time', 'startDate', 'start_date',
            'stime', 'date',
        ]:
            ds = raw.get(key, '')
            if ds:
                event_date = self._parse_date(ds)
                if event_date:
                    break

        event_end = None
        for key in ['end_time', 'endDate', 'end_date', 'etime']:
            es = raw.get(key, '')
            if es:
                event_end = self._parse_date(es)
                if event_end:
                    break

        ext_id = (
            raw.get('event_id', '')
            or raw.get('eid', '')
            or f"ae-{hash(raw.get('event_url', '')) & 0xFFFFFFFF}"
        )

        source_url = (
            raw.get('event_url', '')
            or raw.get('share_url', '')
            or raw.get('url', '')
            or ''
        )

        venue_name = (
            raw.get('venue_name', '')
            or raw.get('venue', '')
            or raw.get('location', '')
            or ''
        )

        city = (
            raw.get('city', '')
            or raw.get('venue_city', '')
            or loc.get('city', '')
        )

        image = (
            raw.get('thumb_url', '')
            or raw.get('thumb_url_large', '')
            or raw.get('banner_url', '')
            or raw.get('image', '')
            or ''
        )

        return {
            'external_id': str(ext_id)[:100],
            'source_type': 'SITE',
            'source_url': str(source_url)[:500],
            'title': (
                raw.get('eventname', '')
                or raw.get('name', '')
                or raw.get('title', '')
                or ''
            )[:255],
            'description': (
                raw.get('description', '')
                or raw.get('about', '')
                or ''
            ),
            'media_files': [],
            'country': country,
            'city': str(city)[:100],
            'venue_name': str(venue_name)[:200],
            'venue_address': (
                raw.get('venue_address', '') or ''
            )[:500],
            'location': '',
            'latitude': self._safe_float(raw.get('lat')),
            'longitude': self._safe_float(raw.get('lng')),
            'event_date': event_date,
            'event_end': event_end,
            'ticket_price': '',
            'ticket_price_min': None,
            'ticket_price_max': None,
            'ticket_url': (
                raw.get('ticket_url', '') or ''
            )[:500],
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': [],
            'genre': (
                raw.get('category', '') or ''
            )[:100],
            'image_url': str(image)[:500],
            'raw_data': raw,
            'is_processed': True,
        }

    def _safe_float(self, val):
        if not val:
            return None
        try:
            f = float(val)
            return f if f != 0 else None
        except (ValueError, TypeError):
            return None

    def _parse_date(self, s):
        if not s:
            return None

        # Unix timestamp
        if isinstance(s, (int, float)):
            try:
                dt = datetime.fromtimestamp(s)
                return timezone.make_aware(dt)
            except (ValueError, OSError):
                pass

        if isinstance(s, str) and s.isdigit():
            try:
                ts = int(s)
                if ts > 1e12:
                    ts = ts // 1000
                dt = datetime.fromtimestamp(ts)
                return timezone.make_aware(dt)
            except (ValueError, OSError):
                pass

        # ISO
        if isinstance(s, str):
            try:
                dt = datetime.fromisoformat(
                    s.replace('Z', '+00:00')
                )
                return (
                    timezone.make_aware(dt)
                    if dt.tzinfo is None else dt
                )
            except (ValueError, TypeError):
                pass

            try:
                from dateutil import parser as dp
                dt = dp.parse(s)
                return (
                    timezone.make_aware(dt)
                    if dt.tzinfo is None else dt
                )
            except (ValueError, TypeError):
                pass

        return None