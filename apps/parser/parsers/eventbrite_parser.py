import json
import re
from datetime import datetime
from bs4 import BeautifulSoup
from django.utils import timezone
from apps.parser.base import BaseParser


class EventbriteParser(BaseParser):
    """Парсер Eventbrite — JSON-LD ItemList"""

    def fetch_events(self):
        html = self._fetch_html(self.source.url)
        if not html:
            return []

        soup = BeautifulSoup(html, 'html.parser')
        events = []

        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = json.loads(script.string or '{}')
                if isinstance(data, dict) and data.get('@type') == 'ItemList':
                    for item in data.get('itemListElement', []):
                        inner = item.get('item', item)
                        if isinstance(inner, dict) and inner.get('@type') == 'Event':
                            events.append(inner)
                elif isinstance(data, list):
                    for d in data:
                        if isinstance(d, dict) and d.get('@type') == 'ItemList':
                            for item in d.get('itemListElement', []):
                                inner = item.get('item', item)
                                if isinstance(inner, dict) and inner.get('@type') == 'Event':
                                    events.append(inner)
            except (json.JSONDecodeError, TypeError):
                continue

        self.logger.info(f"Eventbrite: found {len(events)} events")
        return events

    def parse_event(self, raw):
        location = raw.get('location') or {}
        address = location.get('address') or {}
        geo = location.get('geo') or {}

        if isinstance(address, str):
            address = {'streetAddress': address}

        event_date = self._parse_date(raw.get('startDate', ''))
        event_end = self._parse_date(raw.get('endDate', ''))

        source_url = raw.get('url', '') or ''

        # External ID из URL
        eid = ''
        match = re.search(r'tickets-(\d+)', source_url)
        if match:
            eid = match.group(1)
        if not eid:
            match = re.search(r'/e/[^/]+-(\d+)', source_url)
            if match:
                eid = match.group(1)
        if not eid:
            eid = str(hash(raw.get('name', '') + str(raw.get('startDate', ''))))

        image = raw.get('image', '')
        if isinstance(image, list):
            image = image[0] if image else ''

        country = (address.get('addressCountry') or '')[:2]

        return {
            'external_id': f"eb_{eid}",
            'source_type': 'SITE',
            'source_url': source_url,
            'title': (raw.get('name') or '')[:255],
            'description': (raw.get('description') or '')[:5000],
            'media_files': [],
            'country': country,
            'city': (address.get('addressLocality') or '')[:200],
            'venue_name': (location.get('name') or '')[:200],
            'venue_address': (address.get('streetAddress') or '')[:500],
            'location': '',
            'latitude': self._safe_float(geo.get('latitude')),
            'longitude': self._safe_float(geo.get('longitude')),
            'event_date': event_date,
            'event_end': event_end,
            'ticket_price': '',
            'ticket_price_min': None,
            'ticket_price_max': None,
            'ticket_url': source_url,
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': [],
            'genre': '',
            'image_url': (image or '')[:500],
            'raw_data': raw,
            'is_processed': True,
        }

    def _fetch_html(self, url):
        try:
            from curl_cffi import requests as cffi
            resp = cffi.get(url, impersonate='chrome120', timeout=30, headers={
                'User-Agent': self._get_random_ua(),
                'Accept-Language': 'en-US,en;q=0.9',
                'Referer': 'https://www.google.com/',
            })
            if resp.status_code == 200:
                return resp.text
        except Exception as e:
            self.logger.error(f"Eventbrite fetch error: {e}")
        return None

    def _parse_date(self, ds):
        if not ds:
            return None
        try:
            dt = datetime.fromisoformat(ds.replace('Z', '+00:00'))
            return timezone.make_aware(dt) if dt.tzinfo is None else dt
        except (ValueError, TypeError):
            return None

    def _safe_float(self, val):
        if val is None:
            return None
        try:
            return float(val)
        except (ValueError, TypeError):
            return None