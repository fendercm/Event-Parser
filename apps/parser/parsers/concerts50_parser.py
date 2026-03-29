import json
import re
import hashlib
from datetime import datetime
from bs4 import BeautifulSoup
from django.utils import timezone
from apps.parser.base import BaseParser


class Concerts50Parser(BaseParser):
    """Парсер concerts50.com — JSON-LD MusicEvent"""

    def fetch_events(self):
        html = self._fetch_html()
        if not html:
            return []

        soup = BeautifulSoup(html, 'html.parser')
        events = []

        for script in soup.find_all('script', type='application/ld+json'):
            try:
                raw_json = script.string or script.get_text() or '{}'
                data = json.loads(raw_json)

                if isinstance(data, dict):
                    if data.get('@type') in ('MusicEvent', 'Event'):
                        events.append(data)

                    graph = data.get('@graph')
                    if isinstance(graph, list):
                        for item in graph:
                            if isinstance(item, dict) and item.get('@type') in ('MusicEvent', 'Event'):
                                events.append(item)

                elif isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict) and item.get('@type') in ('MusicEvent', 'Event'):
                            events.append(item)

            except (json.JSONDecodeError, TypeError):
                continue

        self.logger.info(f"Concerts50: found {len(events)} events")
        return events

    def parse_event(self, raw):
        location = raw.get('location') or {}
        address = location.get('address') or {}
        geo = location.get('geo') or {}
        offers = raw.get('offers') or {}
        performers = raw.get('performer') or []

        if isinstance(address, str):
            address = {'streetAddress': address}

        if isinstance(offers, list):
            offers = offers[0] if offers else {}

        artist_names = []

        if isinstance(performers, list):
            for p in performers:
                if isinstance(p, dict) and p.get('name'):
                    artist_names.append(p['name'])
                elif isinstance(p, str):
                    artist_names.append(p)
        elif isinstance(performers, dict) and performers.get('name'):
            artist_names.append(performers['name'])
        elif isinstance(performers, str):
            artist_names.append(performers)

        event_date = self._parse_date(raw.get('startDate'))
        event_end = self._parse_date(raw.get('endDate'))

        source_url = raw.get('url') or self.source.url or ''

        match = re.search(r'/show/([^/?#]+)', source_url)
        if match:
            eid = match.group(1)
        else:
            base = f"{raw.get('name', '')}|{raw.get('startDate', '')}|{source_url}"
            eid = hashlib.md5(base.encode('utf-8')).hexdigest()

        image = raw.get('image', '')
        if isinstance(image, list):
            image = image[0] if image else ''

        price_str = ''
        price_min = None
        if isinstance(offers, dict):
            if offers.get('price') is not None:
                price_str = f"{offers.get('price', '')} {offers.get('priceCurrency', '')}".strip()
            price_min = self._safe_price(offers.get('price'))

        return {
            'external_id': f"c50_{eid}",
            'source_type': 'SITE',
            'source_url': source_url,
            'title': raw.get('name') or '',
            'description': raw.get('description') or '',
            'media_files': [],
            'country': address.get('addressCountry') or '',
            'city': address.get('addressLocality') or '',
            'venue_name': location.get('name') or '',
            'venue_address': address.get('streetAddress') or '',
            'location': '',
            'latitude': self._safe_decimal(geo.get('latitude')),
            'longitude': self._safe_decimal(geo.get('longitude')),
            'event_date': event_date,
            'event_end': event_end,
            'ticket_price': price_str,
            'ticket_price_min': price_min,
            'ticket_price_max': None,
            'ticket_url': offers.get('url') or '',
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': artist_names,
            'genre': '',
            'image_url': image or '',
            'raw_data': raw,
            'is_processed': True,
        }

    def _fetch_html(self):
        try:
            from curl_cffi import requests as cffi
            resp = cffi.get(
                self.source.url,
                impersonate='chrome120',
                timeout=30,
                headers={
                    'User-Agent': self._get_random_ua(),
                    'Accept-Language': 'en-US,en;q=0.9',
                }
            )
            if resp.status_code == 200:
                return resp.text
            self.logger.warning(
                f"Concerts50 bad status {resp.status_code}: {self.source.url}"
            )
        except Exception as e:
            self.logger.error(f"Concerts50 fetch error: {e}")
        return None

    def _parse_date(self, ds):
        if not ds:
            return None
        try:
            dt = datetime.fromisoformat(ds.replace('Z', '+00:00'))
            return timezone.make_aware(dt) if dt.tzinfo is None else dt
        except (ValueError, TypeError, AttributeError):
            return None

    def _safe_decimal(self, val):
        if val is None:
            return None
        try:
            return float(val)
        except (ValueError, TypeError):
            return None

    def _safe_price(self, val):
        if val in (None, ''):
            return None
        try:
            num = float(val)
            if num < 0:
                return None
            if num >= 100000000:
                self.logger.warning(f"Concerts50 suspicious price overflow: {val}")
                return None
            return num
        except (ValueError, TypeError):
            return None