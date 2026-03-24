import requests
import json
import time
import random
import re
from datetime import datetime, timedelta

from apps.parser.base import BaseParser
from django.utils import timezone

AREA_MAPPING = {
    343: {'country': 'ID', 'city': 'Bali'},
    265: {'country': 'EG', 'city': 'Cairo'},
    118: {'country': 'IN', 'city': 'Goa'},
    116: {'country': 'TH', 'city': 'Phuket'},
    39:  {'country': 'AR', 'city': 'Buenos Aires'},
    432: {'country': 'AM', 'city': 'Yerevan'},
    398: {'country': 'GE', 'city': 'Tbilisi'},
    196: {'country': 'CY', 'city': 'Nicosia'},
    38:  {'country': 'MX', 'city': 'Mexico City'},
    220: {'country': 'AE', 'city': 'Dubai'},
    8:   {'country': 'US', 'city': 'New York'},
    43:  {'country': 'TR', 'city': 'Istanbul'},
}

# Определение area_id по ключевым словам в URL
URL_TO_AREA = {
    'bali': 343, 'egypt': 265, '/eg': 265,
    'india': 118, 'goa': 118, '/in/': 118,
    'thailand': 116, 'phuket': 116,
    'argentina': 39, 'buenosaires': 39,
    'armenia': 432, 'yerevan': 432,
    'georgia': 398, 'tbilisi': 398,
    'cyprus': 196, '/cy': 196,
    'mexico': 38, 'mexicocity': 38,
    'dubai': 220, '/ae/': 220, 'uae': 220,
    'newyork': 8, 'new-york': 8,
    'istanbul': 43, 'turkey': 43, '/tr/': 43,
}

# GraphQL-запрос, который использует фронтенд RA.co
EVENTS_QUERY = """
query GET_DEFAULT_EVENTS_LISTING(
    $indices: [IndexType!]
    $pageSize: Int
    $page: Int
    $aggregations: [ListingAggregationType!]
    $filters: [FilterInput]
) {
    listing(
        indices: $indices
        pageSize: $pageSize
        page: $page
        aggregations: $aggregations
        filters: $filters
    ) {
        data {
            ... on Event {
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
                        country {
                            id
                            name
                        }
                    }
                }
                artists {
                    id
                    name
                }
            }
        }
        totalResults
    }
}
"""


class RAParser(BaseParser):
    """
    Парсер RA.co через GraphQL API.

    RA.co защищает HTML-страницы Cloudflare WAF, но GraphQL-эндпоинт
    доступен с обычными requests, так как фронтенд сам его использует.
    """

    GRAPHQL_URL = "https://ra.co/graphql"

    def _get_area_id(self):
        """Определяем area_id из URL источника"""
        search_string = (self.source.url + ' ' + self.source.name).lower()

        for key, area_id in URL_TO_AREA.items():
            if key in search_string:
                return area_id

        self.logger.warning(
            f"RA.co: area_id не найден для '{self.source.name}' "
            f"({self.source.url})"
        )
        return None

    def _make_graphql_request(self, area_id, page=1, page_size=20):
        """Выполнить GraphQL-запрос к RA.co"""
        now = datetime.utcnow()

        variables = {
            "indices": ["EVENT"],
            "pageSize": page_size,
            "page": page,
            "aggregations": [],
            "filters": [
                {
                    "type": "AREA",
                    "value": str(area_id)
                },
                {
                    "type": "DATERANGE",
                    "value": json.dumps({
                        "gte": now.strftime("%Y-%m-%dT00:00:00.000Z"),
                        "lte": (now + timedelta(days=30)).strftime(
                            "%Y-%m-%dT00:00:00.000Z"
                        )
                    })
                }
            ]
        }

        payload = {
            "query": EVENTS_QUERY,
            "variables": variables
        }

        headers = {
            "Content-Type": "application/json",
            "User-Agent": self._get_random_ua(),
            "Referer": "https://ra.co/events",
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9",
            "Origin": "https://ra.co",
            "ra-content-language": "en",
        }

        response = requests.post(
            self.GRAPHQL_URL,
            json=payload,
            headers=headers,
            timeout=30
        )

        if response.status_code == 403:
            self.logger.warning(
                f"RA.co GraphQL 403 (area={area_id}, page={page}). "
                f"Cloudflare заблокировал."
            )
            return None

        response.raise_for_status()
        return response.json()

    def fetch_events(self):
        """Загрузка событий через GraphQL API"""
        area_id = self._get_area_id()
        if not area_id:
            return []

        all_events = []
        page = 1
        max_pages = 10  # защита от бесконечного цикла

        while page <= max_pages:
            try:
                # Рандомная задержка между запросами
                if page > 1:
                    delay = random.uniform(2, 5)
                    self.logger.debug(f"RA.co: waiting {delay:.1f}s...")
                    time.sleep(delay)

                data = self._make_graphql_request(area_id, page=page)

                if data is None:
                    # 403 — пробуем Playwright fallback
                    self.logger.info(
                        "RA.co: GraphQL заблокирован, "
                        "пробуем Playwright fallback..."
                    )
                    return self._fetch_events_playwright(area_id)

                listing = data.get("data", {}).get("listing", {})
                events = listing.get("data", [])
                total = listing.get("totalResults", 0)

                if not events:
                    break

                for event in events:
                    if event and event.get("id"):
                        all_events.append(event)

                self.logger.info(
                    f"RA.co area={area_id} page={page}: "
                    f"{len(events)} events "
                    f"(total: {len(all_events)}/{total})"
                )

                if len(all_events) >= total:
                    break

                page += 1

            except requests.exceptions.RequestException as e:
                self.logger.error(
                    f"RA.co GraphQL request failed (page {page}): {e}"
                )
                break
            except (KeyError, ValueError) as e:
                self.logger.error(f"RA.co: unexpected response format: {e}")
                break

        self.logger.info(
            f"RA.co: всего получено {len(all_events)} событий "
            f"для area_id={area_id}"
        )
        return all_events

    def _fetch_events_playwright(self, area_id):
        """
        Fallback: если GraphQL заблокирован,
        пробуем через Playwright + HTML scraping.
        """
        from bs4 import BeautifulSoup

        # Берём URL из маппинга
        url_map = {
            343: 'https://ra.co/events/id/bali',
            265: 'https://ra.co/events/eg',
            118: 'https://ra.co/events/in/goa',
            116: 'https://ra.co/events/th/phuket',
            39:  'https://ra.co/events/ar/buenosaires',
            432: 'https://ra.co/events/am/yerevan',
            398: 'https://ra.co/events/ge/tbilisi',
            196: 'https://ra.co/events/cy',
            38:  'https://ra.co/events/mx/mexicocity',
            220: 'https://ra.co/events/ae/dubai',
            8:   'https://ra.co/events/us/newyork',
            43:  'https://ra.co/events/tr/istanbul',
        }

        url = url_map.get(area_id)
        if not url:
            return []

        # Используем правильное имя метода из base.py
        result = self._fetch_with_playwright(
            url=url,
            wait_selector='a[href*="/events/"]',
            wait_time=8
        )

        if not result['success']:
            self.logger.error(
                f"RA.co Playwright fallback failed: {result.get('error')}"
            )
            return []

        soup = BeautifulSoup(result['html'], 'html.parser')
        events = []

        links = soup.select('a[href*="/events/"]')

        for link in links:
            href = link.get('href', '')
            match = re.search(r'/events/(\d+)', href)
            if match:
                event_id = match.group(1)
                title = link.get_text(strip=True)

                if len(title) > 5:
                    events.append({
                        'id': event_id,
                        'title': title,
                        'contentUrl': href,
                        'venue': {},
                        'artists': [],
                        '_from_playwright': True,
                    })

        # Убираем дубликаты
        unique = {e['id']: e for e in events}
        self.logger.info(
            f"RA.co Playwright fallback: {len(unique)} events"
        )
        return list(unique.values())

    def parse_event(self, raw_data):
        """Преобразование данных GraphQL/Playwright → dict для Event"""
        area_id = self._get_area_id()
        location = AREA_MAPPING.get(area_id, {})

        # GraphQL-данные
        venue = raw_data.get('venue') or {}
        venue_area = venue.get('area') or {}
        venue_country = venue_area.get('country') or {}
        artists_list = raw_data.get('artists') or []

        # Парсим дату
        event_date = None
        date_str = raw_data.get('date', '')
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
                pass

        # URL события
        content_url = raw_data.get('contentUrl', '')
        if content_url and not content_url.startswith('http'):
            source_url = f"https://ra.co{content_url}"
        else:
            source_url = content_url or ''

        # Имена артистов
        artist_names = [
            a.get('name', '')
            for a in artists_list
            if isinstance(a, dict) and a.get('name')
        ]

        return {
            'external_id': f"ra_{raw_data.get('id', '')}",
            'source_type': 'SITE',
            'source_url': source_url,
            'title': raw_data.get('title', ''),
            'description': '',
            'media_files': [],
            'country': (
                venue_country.get('name', '')
                or location.get('country', '')
            ),
            'city': (
                venue_area.get('name', '')
                or location.get('city', '')
            ),
            'venue_name': venue.get('name', ''),
            'venue_address': venue.get('address', ''),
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
            'image_url': raw_data.get('flyerFront', '') or '',
            'raw_data': raw_data,
            'is_processed': True,
        }