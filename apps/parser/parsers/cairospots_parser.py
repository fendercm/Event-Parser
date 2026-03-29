import json
import re
from datetime import datetime
from bs4 import BeautifulSoup
from django.utils import timezone
from apps.parser.base import BaseParser


class CairoSpotsParser(BaseParser):
    """Парсер cairospots.com — JSON-LD Event array"""

    def fetch_events(self):
        html = self._fetch_html(self.source.url)
        if not html:
            return []

        soup = BeautifulSoup(html, 'html.parser')
        events = []

        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = json.loads(script.string or '{}')
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict) and item.get('@type') == 'Event':
                            events.append(item)
                elif isinstance(data, dict):
                    if data.get('@type') == 'Event':
                        events.append(data)
                    elif '@graph' in data:
                        for item in data['@graph']:
                            if isinstance(item, dict) and item.get('@type') == 'Event':
                                events.append(item)
            except (json.JSONDecodeError, TypeError):
                continue

        self.logger.info(f"CairoSpots: found {len(events)} events")
        return events

    def parse_event(self, raw):
        location = raw.get('location') or {}
        address = location.get('address') or {}

        if isinstance(address, str):
            address = {'streetAddress': address}

        event_date = self._parse_date(raw.get('startDate', ''))
        event_end = self._parse_date(raw.get('endDate', ''))

        source_url = raw.get('url', '') or ''

        eid = ''
        match = re.search(r'/event/(.+?)/?$', source_url)
        if match:
            eid = match.group(1)
        if not eid:
            eid = str(hash(raw.get('name', '') + str(raw.get('startDate', ''))))

        image = raw.get('image', '')
        if isinstance(image, list):
            image = image[0] if image else ''

        # Unescape HTML entities в name и description
        import html
        name = html.unescape(raw.get('name') or '')
        description = html.unescape(raw.get('description') or '')

        organizer = raw.get('organizer') or {}
        author = ''
        if isinstance(organizer, dict):
            author = organizer.get('name', '')

        return {
            'external_id': f"cs_{eid}",
            'source_type': 'SITE',
            'source_url': source_url,
            'title': name[:255],
            'description': description[:5000],
            'media_files': [],
            'country': 'EG',
            'city': (address.get('addressLocality') or 'Cairo')[:200],
            'venue_name': (location.get('name') or '')[:200],
            'venue_address': (address.get('streetAddress') or '')[:500],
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
            'author_name': author[:200],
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
            self.logger.error(f"CairoSpots fetch error: {e}")
        return None

    def _parse_date(self, ds):
        if not ds:
            return None
        try:
            dt = datetime.fromisoformat(ds.replace('Z', '+00:00'))
            return timezone.make_aware(dt) if dt.tzinfo is None else dt
        except (ValueError, TypeError):
            return None