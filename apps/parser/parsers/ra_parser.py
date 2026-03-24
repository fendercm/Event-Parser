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

# ===== Два варианта GraphQL-запросов (RA.co периодически меняет схему) =====

EVENTS_QUERY_V1 = """
query GET_DEFAULT_EVENTS_LISTING(
    $indices: [IndexType!]
    $pageSize: Int
    $page: Int
    $aggregations: [ListingAggregationType!]
    $filters: [FilterInput]
    $sortOrder: SortOrderType
    $sortField: SortFieldType
) {
    listing(
        indices: $indices
        pageSize: $pageSize
        page: $page
        aggregations: $aggregations
        filters: $filters
        sortOrder: $sortOrder
        sortField: $sortField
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

# Вариант 2: упрощённый запрос (без aggregations/sort)
EVENTS_QUERY_V2 = """
query GET_DEFAULT_EVENTS_LISTING(
    $indices: [IndexType!]
    $pageSize: Int
    $page: Int
    $filters: [FilterInput]
) {
    listing(
        indices: $indices
        pageSize: $pageSize
        page: $page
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

# Вариант 3: eventListings (альтернативный query name)
EVENTS_QUERY_V3 = """
query GET_EVENT_LISTINGS(
    $filters: [FilterInput]
    $pageSize: Int
    $page: Int
) {
    eventListings(
        filters: $filters
        pageSize: $pageSize
        page: $page
    ) {
        data {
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
        totalResults
    }
}
"""


class RAParser(BaseParser):
    """
    Парсер RA.co через GraphQL API с автоматическим
    переключением между вариантами запросов.
    """

    GRAPHQL_URL = "https://ra.co/graphql"

    def _get_area_id(self):
        search_string = (self.source.url + ' ' + self.source.name).lower()
        for key, area_id in URL_TO_AREA.items():
            if key in search_string:
                return area_id

        self.logger.warning(
            f"RA.co: area_id не найден для '{self.source.name}' "
            f"({self.source.url})"
        )
        return None

    def _build_headers(self):
        """Заголовки, максимально похожие на браузер"""
        return {
            "Content-Type": "application/json",
            "User-Agent": self._get_random_ua(),
            "Referer": "https://ra.co/events",
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9",
            "Origin": "https://ra.co",
            "ra-content-language": "en",
            # Дополнительные заголовки, которые шлёт фронтенд RA.co
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
        }

    def _make_graphql_request(self, area_id, page=1, page_size=20,
                               query=None, use_sort=True,
                               date_filter_type="DATERANGE"):
        """
        Выполнить GraphQL-запрос к RA.co.
        Параметры позволяют пробовать разные варианты.
        """
        now = datetime.utcnow()

        if query is None:
            query = EVENTS_QUERY_V1

        filters = [
            {
                "type": "AREA",
                "value": str(area_id)
            },
            {
                "type": date_filter_type,
                "value": json.dumps({
                    "gte": now.strftime("%Y-%m-%dT00:00:00.000Z"),
                    "lte": (now + timedelta(days=30)).strftime(
                        "%Y-%m-%dT00:00:00.000Z"
                    )
                })
            }
        ]

        variables = {
            "indices": ["EVENT"],
            "pageSize": page_size,
            "page": page,
            "filters": filters,
        }

        if use_sort:
            variables["aggregations"] = []
            variables["sortOrder"] = "ASCENDING"
            variables["sortField"] = "DATE"

        payload = {
            "operationName": "GET_DEFAULT_EVENTS_LISTING",
            "query": query,
            "variables": variables
        }

        headers = self._build_headers()

        response = requests.post(
            self.GRAPHQL_URL,
            json=payload,
            headers=headers,
            timeout=30
        )

        if response.status_code == 403:
            self.logger.warning(
                f"RA.co GraphQL 403 (area={area_id}, page={page})"
            )
            return None

        response.raise_for_status()
        result = response.json()

        # ===== DEBUG: логируем структуру ответа =====
        if 'errors' in result:
            self.logger.warning(
                f"RA.co GraphQL errors: {json.dumps(result['errors'][:2])}"
            )

        data_keys = list(result.get('data', {}).keys()) if result.get('data') else []
        self.logger.debug(
            f"RA.co response data keys: {data_keys}"
        )
        # ==============================================

        return result

    def _try_graphql_variants(self, area_id, page=1):
        """
        Пробуем несколько вариантов GraphQL-запросов,
        т.к. RA.co периодически меняет схему.
        """
        variants = [
            # Вариант 1: полный запрос с сортировкой
            {
                'query': EVENTS_QUERY_V1,
                'use_sort': True,
                'date_filter': 'DATERANGE',
                'listing_key': 'listing',
            },
            # Вариант 2: без aggregations/sort
            {
                'query': EVENTS_QUERY_V2,
                'use_sort': False,
                'date_filter': 'DATERANGE',
                'listing_key': 'listing',
            },
            # Вариант 3: LISTING_DATE вместо DATERANGE
            {
                'query': EVENTS_QUERY_V2,
                'use_sort': False,
                'date_filter': 'LISTING_DATE',
                'listing_key': 'listing',
            },
            # Вариант 4: без фильтра дат вообще
            {
                'query': EVENTS_QUERY_V2,
                'use_sort': False,
                'date_filter': None,
                'listing_key': 'listing',
            },
            # Вариант 5: eventListings query name
            {
                'query': EVENTS_QUERY_V3,
                'use_sort': False,
                'date_filter': 'DATERANGE',
                'listing_key': 'eventListings',
            },
        ]

        for i, variant in enumerate(variants):
            try:
                self.logger.debug(
                    f"RA.co: trying variant {i+1}/{len(variants)} "
                    f"(date_filter={variant['date_filter']}, "
                    f"listing_key={variant['listing_key']})"
                )

                data = self._make_graphql_variant(
                    area_id, page,
                    query=variant['query'],
                    use_sort=variant['use_sort'],
                    date_filter_type=variant['date_filter'],
                )

                if data is None:  # 403
                    return None, None

                # Проверяем ответ
                data_section = data.get('data', {})
                listing = data_section.get(variant['listing_key'])

                if listing is not None:
                    events = (
                        listing if isinstance(listing, list)
                        else listing.get('data', [])
                    )
                    total = (
                        listing.get('totalResults', len(events))
                        if isinstance(listing, dict) else len(events)
                    )

                    if events:
                        self.logger.info(
                            f"RA.co: variant {i+1} worked! "
                            f"{len(events)} events"
                        )
                        return events, total

                    self.logger.debug(
                        f"RA.co: variant {i+1} returned empty listing"
                    )
                else:
                    self.logger.debug(
                        f"RA.co: variant {i+1} returned "
                        f"listing=None, keys={list(data_section.keys())}"
                    )

            except Exception as e:
                self.logger.debug(
                    f"RA.co: variant {i+1} failed: {e}"
                )
                continue

        return [], 0

    def _make_graphql_variant(self, area_id, page,
                               query, use_sort, date_filter_type):
        """Делает GraphQL-запрос с конкретным набором параметров"""
        now = datetime.utcnow()

        filters = [
            {"type": "AREA", "value": str(area_id)}
        ]

        if date_filter_type:
            filters.append({
                "type": date_filter_type,
                "value": json.dumps({
                    "gte": now.strftime("%Y-%m-%dT00:00:00.000Z"),
                    "lte": (now + timedelta(days=30)).strftime(
                        "%Y-%m-%dT00:00:00.000Z"
                    )
                })
            })

        variables = {
            "indices": ["EVENT"],
            "pageSize": 20,
            "page": page,
            "filters": filters,
        }

        if use_sort:
            variables["aggregations"] = []
            variables["sortOrder"] = "ASCENDING"
            variables["sortField"] = "DATE"

        payload = {
            "operationName": query.split('(')[0].replace('query ', '').strip(),
            "query": query,
            "variables": variables
        }

        headers = self._build_headers()

        response = requests.post(
            self.GRAPHQL_URL,
            json=payload,
            headers=headers,
            timeout=30
        )

        if response.status_code == 403:
            return None

        response.raise_for_status()
        return response.json()

    def fetch_events(self):
        area_id = self._get_area_id()
        if not area_id:
            return []

        all_events = []
        page = 1
        max_pages = 10
        working_variant_found = False

        while page <= max_pages:
            try:
                if page > 1:
                    delay = random.uniform(2, 5)
                    self.logger.debug(f"RA.co: waiting {delay:.1f}s...")
                    time.sleep(delay)

                if page == 1:
                    # На первой странице пробуем все варианты
                    events, total = self._try_graphql_variants(
                        area_id, page=page
                    )

                    if events is None:
                        # 403 — пробуем Playwright
                        self.logger.info(
                            "RA.co: GraphQL заблокирован, "
                            "пробуем Playwright..."
                        )
                        return self._fetch_events_playwright(area_id)

                    if not events:
                        self.logger.warning(
                            f"RA.co: все варианты GraphQL вернули пустой "
                            f"результат для area_id={area_id}. "
                            f"Пробуем Playwright..."
                        )
                        return self._fetch_events_playwright(area_id)

                    for event in events:
                        if event and event.get('id'):
                            all_events.append(event)

                    self.logger.info(
                        f"RA.co area={area_id} page={page}: "
                        f"{len(events)} events "
                        f"(total: {len(all_events)}/{total})"
                    )

                    if total and len(all_events) >= total:
                        break

                    working_variant_found = True
                    page += 1
                else:
                    # Последующие страницы — используем первый вариант
                    # (который сработал)
                    data = self._make_graphql_request(
                        area_id, page=page
                    )
                    if data is None:
                        break

                    listing = data.get("data", {}).get("listing", {})
                    if listing is None:
                        break

                    events = (
                        listing if isinstance(listing, list)
                        else listing.get("data", [])
                    )
                    total = listing.get("totalResults", 0)

                    if not events:
                        break

                    for event in events:
                        if event and event.get('id'):
                            all_events.append(event)

                    if total and len(all_events) >= total:
                        break

                    page += 1

            except requests.exceptions.RequestException as e:
                self.logger.error(
                    f"RA.co GraphQL request failed (page {page}): {e}"
                )
                break
            except (KeyError, ValueError) as e:
                self.logger.error(
                    f"RA.co: unexpected response format: {e}"
                )
                break

        self.logger.info(
            f"RA.co: всего получено {len(all_events)} событий "
            f"для area_id={area_id}"
        )

        # Если GraphQL ничего не дал — fallback на Playwright
        if not all_events:
            self.logger.info(
                "RA.co: GraphQL вернул 0 событий, "
                "пробуем Playwright..."
            )
            return self._fetch_events_playwright(area_id)

        return all_events

    def _fetch_events_playwright(self, area_id):
        from bs4 import BeautifulSoup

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

        result = self._fetch_with_playwright(
            url=url,
            wait_selector='a[href*="/events/"]',
            wait_time=8
        )

        if not result['success']:
            self.logger.error(
                f"RA.co Playwright failed: {result.get('error')}"
            )
            return []

        html = result['html']
        soup = BeautifulSoup(html, 'html.parser')
        events = []

        # Пробуем извлечь __NEXT_DATA__ (RA.co — Next.js приложение)
        next_data = self._extract_next_data(html)
        if next_data:
            self.logger.info(
                f"RA.co: extracted {len(next_data)} events "
                f"from __NEXT_DATA__"
            )
            return next_data

        # Fallback на ссылки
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

        unique = {e['id']: e for e in events}
        self.logger.info(
            f"RA.co Playwright: {len(unique)} events"
        )
        return list(unique.values())

    def _extract_next_data(self, html):
        """RA.co — Next.js: извлекаем данные из __NEXT_DATA__"""
        events = []

        match = re.search(
            r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>',
            html, re.DOTALL
        )
        if not match:
            return []

        try:
            data = json.loads(match.group(1))
            # Рекурсивно ищем события в структуре
            self._find_events_recursive(data, events)
        except (json.JSONDecodeError, TypeError):
            pass

        return events

    def _find_events_recursive(self, obj, results, depth=0):
        """Рекурсивный поиск событий в __NEXT_DATA__"""
        if depth > 10:
            return

        if isinstance(obj, dict):
            # Если это объект, похожий на событие
            if (obj.get('id') and
                    (obj.get('title') or obj.get('name')) and
                    (obj.get('date') or obj.get('contentUrl'))):
                results.append(obj)
                return

            for value in obj.values():
                self._find_events_recursive(value, results, depth + 1)

        elif isinstance(obj, list):
            for item in obj:
                self._find_events_recursive(item, results, depth + 1)

    def parse_event(self, raw_data):
        area_id = self._get_area_id()
        location = AREA_MAPPING.get(area_id, {})

        venue = raw_data.get('venue') or {}
        venue_area = venue.get('area') or {}
        venue_country = venue_area.get('country') or {}
        artists_list = raw_data.get('artists') or []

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

        content_url = raw_data.get('contentUrl', '')
        if content_url and not content_url.startswith('http'):
            source_url = f"https://ra.co{content_url}"
        else:
            source_url = content_url or ''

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
            'country': self._normalize_country(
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