import json
import re
from datetime import datetime
from bs4 import BeautifulSoup
from django.utils import timezone
from apps.parser.base import BaseParser


class EventixParser(BaseParser):
    """Парсер eventix.am — JSON-LD CollectionPage → ItemList → Event"""

    def fetch_events(self):
        html = self._fetch_html(self.source.url)
        if not html:
            return []

        soup = BeautifulSoup(html, 'html.parser')
        events = []

        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = json.loads(script.string or '{}')
                events.extend(self._extract_events(data))
            except (json.JSONDecodeError, TypeError):
                continue

        self.logger.info(f"Eventix: found {len(events)} events")
        return events

    def _extract_events(self, data):
        events = []
        if isinstance(data, list):
            for item in data:
                events.extend(self._extract_events(item))
        elif isinstance(data, dict):
            if data.get('@type') == 'Event':
                events.append(data)
            # CollectionPage → mainEntity → ItemList
            main = data.get('mainEntity')
            if isinstance(main, dict):
                events.extend(self._extract_events(main))
            # ItemList → itemListElement
            for item in data.get('itemListElement', []):
                if isinstance(item, dict):
                    inner = item.get('item', item)
                    events.extend(self._extract_events(inner))
        return events

    def parse_event(self, raw):
        location = raw.get('location', '')
        venue_name = ''
        if isinstance(location, dict):
            venue_name = location.get('name', '')
        elif isinstance(location, str):
            venue_name = location

        event_date = self._parse_date(raw.get('startDate', ''))
        event_end = self._parse_date(raw.get('endDate', ''))

        source_url = raw.get('url', '') or ''
        if source_url and not source_url.startswith('http'):
            source_url = f"https://eventix.am{source_url}"

        # External ID
        eid = ''
        match = re.search(r'([a-f0-9\-]{36})', source_url)
        if match:
            eid = match.group(1)
        if not eid:
            eid = str(hash(raw.get('name', '') + str(raw.get('startDate', ''))))

        image = raw.get('image', '')
        if isinstance(image, list):
            image = image[0] if image else ''

        return {
            'external_id': f"ex_{eid}",
            'source_type': 'SITE',
            'source_url': source_url,
            'title': (raw.get('name') or '')[:255],
            'description': (raw.get('description') or '')[:5000],
            'media_files': [],
            'country': 'AM',
            'city': 'Yerevan',
            'venue_name': (venue_name or '')[:200],
            'venue_address': '',
            'location': '',
            'latitude': None,
            'longitude': None,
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
            })
            if resp.status_code == 200:
                return resp.text
        except Exception as e:
            self.logger.error(f"Eventix fetch error: {e}")
        return None

    def _parse_date(self, ds):
        if not ds:
            return None
        try:
            dt = datetime.fromisoformat(ds.replace('Z', '+00:00'))
            return timezone.make_aware(dt) if dt.tzinfo is None else dt
        except (ValueError, TypeError):
            return None