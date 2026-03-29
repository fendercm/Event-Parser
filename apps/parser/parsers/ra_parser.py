import json
import time
import random
import re
from datetime import datetime, timedelta
from django.utils import timezone

from apps.parser.base import BaseParser

# === МАССИВНАЯ БАЗА ЛОКАЦИЙ RA.co ===
AREA_MAPPING = {
    # --- Индонезия (ID) ---
    76: {'country': 'ID', 'city': 'Bali'},
    569: {'country': 'ID', 'city': 'Jakarta'},

    # --- ОАЭ (AE) ---
    136: {'country': 'AE', 'city': 'Dubai'},
    213: {'country': 'AE', 'city': 'Abu Dhabi'},

    # --- Грузия (GE) ---
    188: {'country': 'GE', 'city': 'Tbilisi'},
    377: {'country': 'GE', 'city': 'Batumi'},

    # --- Таиланд (TH) ---
    67: {'country': 'TH', 'city': 'Thailand (All)'},
    453: {'country': 'TH', 'city': 'Bangkok'},

    # --- Индия (IN) ---
    323: {'country': 'IN', 'city': 'Goa'},
    328: {'country': 'IN', 'city': 'Mumbai'},
    324: {'country': 'IN', 'city': 'Delhi'},
    325: {'country': 'IN', 'city': 'Bangalore'},

    # --- Мексика (MX) ---
    399: {'country': 'MX', 'city': 'Mexico City'},
    523: {'country': 'MX', 'city': 'Tulum'},
    651: {'country': 'MX', 'city': 'Quintana Roo'},
    522: {'country': 'MX', 'city': 'Guadalajara'},
    70: {'country': 'MX', 'city': 'Monterrey'},

    # --- США (US) ---
    8: {'country': 'US', 'city': 'New York City'},
    23: {'country': 'US', 'city': 'Los Angeles'},
    38: {'country': 'US', 'city': 'Miami'},
    17: {'country': 'US', 'city': 'Chicago'},
    218: {'country': 'US', 'city': 'San Francisco/Oakland'},
    47: {'country': 'US', 'city': 'Las Vegas'},
    530: {'country': 'US', 'city': 'Boston'},
    321: {'country': 'US', 'city': 'Austin'},
    318: {'country': 'US', 'city': 'Dallas/Fort Worth'},
    46: {'country': 'US', 'city': 'Seattle'},
    22: {'country': 'US', 'city': 'Washington DC'},
    519: {'country': 'US', 'city': 'Denver'},
    532: {'country': 'US', 'city': 'Atlanta'},
    606: {'country': 'US', 'city': 'New Orleans'},
    19: {'country': 'US', 'city': 'Detroit'},

    # --- Европа и другие ---
    96: {'country': 'EG', 'city': 'Egypt (All)'},
    45: {'country': 'AR', 'city': 'Buenos Aires'},
    264: {'country': 'AM', 'city': 'Yerevan'},
    197: {'country': 'CY', 'city': ''},
    44: {'country': 'TR', 'city': 'Istanbul'},  # Оставим как fallback
}

URL_TO_AREA = {
    # Индонезия
    'bali': 76, 'jakarta': 569,

    # ОАЭ
    'dubai': 136, '/ae/': 136, 'uae': 136, 'abudhabi': 213, 'abu-dhabi': 213,

    # Грузия
    'tbilisi': 188, 'georgia': 188, 'batumi': 377,

    # Таиланд
    'bangkok': 453, 'phuket': 67, 'thailand': 67, '/th/': 67,

    # Индия
    'goa': 323, 'mumbai': 328, 'delhi': 324, 'bangalore': 325, 'india': 323, '/in/': 323,

    # Мексика
    'mexicocity': 399, 'mexico-city': 399, 'tulum': 523, 'quintanaroo': 651,
    'guadalajara': 522, 'monterrey': 70, 'mexico': 399, '/mx/': 399,

    # США
    'newyork': 8, 'new-york': 8, 'ny': 8,
    'losangeles': 23, 'los-angeles': 23, 'la': 23,
    'miami': 38,
    'chicago': 17,
    'sanfrancisco': 218, 'san-francisco': 218, 'sf': 218,
    'lasvegas': 47, 'las-vegas': 47,
    'boston': 530,
    'austin': 321,
    'dallas': 318,
    'seattle': 46,
    'washington': 22, 'dc': 22,
    'denver': 519,
    'atlanta': 532,
    'neworleans': 606, 'new-orleans': 606,
    'detroit': 19,
    '/us/': 8, 'usa': 8,  # Fallback для США на NY

    # Остальные
    'cairo': 96, 'egypt': 96, '/eg/': 96,
    'buenosaires': 45, 'buenos-aires': 45, 'argentina': 45, '/ar/': 45,
    'yerevan': 264, 'armenia': 264, '/am/': 264,
    'cyprus': 197, '/cy/': 197,
    'istanbul': 44, 'turkey': 44, '/tr/': 44,
}

# Используем рабочий запрос eventListings
QUERY = """
query GetEventListings($filters: FilterInputDtoInput, $pageSize: Int, $page: Int) {
  eventListings(
    filters: $filters
    pageSize: $pageSize
    page: $page
  ) {
    data {
      event {
        id
        title
        date
        startTime
        endTime
        contentUrl
        flyerFront
        venue {
          id
          name
          address
          area {
            id
            name
            country { id name }
          }
        }
        artists { id name }
      }
    }
    totalResults
  }
}
"""


class RAParser(BaseParser):
    GRAPHQL_URL = "https://ra.co/graphql"

    def _get_area_id(self):
        s = f"{self.source.url} {self.source.name}".lower()
        for key, area_id in URL_TO_AREA.items():
            if key in s:
                return area_id
        self.logger.warning(f"RA.co: area not found for {s}")
        return None

    def fetch_events(self):
        area_id = self._get_area_id()
        if not area_id:
            return []

        try:
            from curl_cffi import requests as cffi
        except ImportError:
            self.logger.error("curl_cffi is required for RA.co")
            return []

        all_events = []
        page = 1
        max_pages = 5

        now = datetime.utcnow()
        date_gte = now.strftime('%Y-%m-%dT00:00:00.000Z')
        date_lte = (now + timedelta(days=30)).strftime('%Y-%m-%dT00:00:00.000Z')

        while page <= max_pages:
            payload = {
                "query": QUERY,
                "variables": {
                    "pageSize": 50,
                    "page": page,
                    "filters": {
                        "areas": {"eq": area_id},
                        "listingDate": {
                            "gte": date_gte,
                            "lte": date_lte
                        }
                    }
                }
            }

            # Защита от TLS connect error (делаем паузу перед запросом)
            time.sleep(random.uniform(3, 6))

            success = False
            for attempt in range(3):
                try:
                    resp = cffi.post(
                        self.GRAPHQL_URL,
                        json=payload,
                        impersonate="chrome120",  # chrome120 стабильнее работает с TLS RA.co
                        timeout=30,
                        headers={
                            "Accept": "application/json",
                            "User-Agent": self._get_random_ua()
                        }
                    )

                    if resp.status_code == 200:
                        data = resp.json()
                        listings = data.get('data', {}).get('eventListings', {})
                        items = listings.get('data', [])
                        total = listings.get('totalResults', 0)

                        for item in items:
                            ev = item.get('event')
                            if ev and ev.get('id'):
                                all_events.append(ev)

                        self.logger.info(f"RA.co area={area_id} page={page}: +{len(items)} events")
                        success = True
                        break  # Успешно, выходим из цикла попыток

                    elif resp.status_code == 403:
                        self.logger.warning("RA.co: 403 Cloudflare block")
                        break  # Нет смысла ретраить 403

                except Exception as e:
                    self.logger.warning(f"RA.co request error (attempt {attempt + 1}): {e}")
                    time.sleep(3)

            if not success or not items:
                break

            if len(all_events) >= total:
                break

            page += 1

        self.logger.info(f"RA.co: Fetched {len(all_events)} events total for area={area_id}")
        return all_events
    def _clean_city(self, area_name, fallback_city):
        """Убираем 'All' и другие невалидные названия городов"""
        skip = {'all', 'other regions', 'other', ''}
        if area_name and area_name.lower().strip() not in skip:
            return area_name[:200]
        if fallback_city:
            return fallback_city[:200]
        return ''

    def parse_event(self, raw):
        area_id = self._get_area_id()
        loc = AREA_MAPPING.get(area_id, {})

        venue = raw.get('venue') or {}
        venue_area = venue.get('area') or {}
        venue_country = venue_area.get('country') or {}

        artists_list = raw.get('artists') or []
        artist_names = [
            a.get('name', '')
            for a in artists_list
            if isinstance(a, dict) and a.get('name')
        ]

        # Парсинг даты
        event_date = None
        ds = raw.get('date', '')
        if ds:
            try:
                dt = datetime.fromisoformat(ds.replace('Z', '+00:00'))
                event_date = timezone.make_aware(dt) if dt.tzinfo is None else dt
            except (ValueError, TypeError):
                pass

        # Формирование URL
        cu = raw.get('contentUrl', '')
        source_url = f"https://ra.co{cu}" if cu and not cu.startswith('http') else cu or ''

        # Страна
        raw_country = venue_country.get('name', '') or loc.get('country', '')
        country = self._normalize_country(raw_country)

        raw_city = (venue_area.get('name') or '').strip()

        # Плохие "города", которые на самом деле регион/заглушка
        bad_city_values = {
            'all',
            'cyprus',
            'cyprus (all)',
        }

        if raw_city.lower() in bad_city_values:
            raw_city = ''

        venue_address = venue.get('address') or ''

        # Fallback: пробуем вытащить город из адреса
        if not raw_city and venue_address:
            addr_lower = venue_address.lower()

            if 'limassol' in addr_lower or 'lemesos' in addr_lower:
                raw_city = 'Limassol'
            elif 'nicosia' in addr_lower or 'lefkosia' in addr_lower:
                raw_city = 'Nicosia'
            elif 'larnaca' in addr_lower:
                raw_city = 'Larnaca'
            elif 'paphos' in addr_lower or 'pafos' in addr_lower:
                raw_city = 'Paphos'
            elif 'ayia napa' in addr_lower or 'agia napa' in addr_lower:
                raw_city = 'Ayia Napa'
            elif 'protaras' in addr_lower:
                raw_city = 'Protaras'

        return {
            'external_id': f"ra_{raw.get('id', '')}",
            'source_type': 'SITE',
            'source_url': source_url or '',
            'title': raw.get('title') or '',
            'description': '',
            'media_files': [],
            'country': country or '',
            'city': raw_city or '',
            'venue_name': venue.get('name') or '',
            'venue_address': venue_address,
            'location': '',
            'latitude': None,
            'longitude': None,
            'event_date': event_date,
            'event_end': None,
            'ticket_price': '',
            'ticket_price_min': None,
            'ticket_price_max': None,
            'ticket_url': '',
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': artist_names,
            'genre': '',
            'image_url': raw.get('flyerFront') or '',
            'raw_data': raw,
            'is_processed': True,
        }