import requests
import os
import json
import time
import random
import re
from datetime import datetime, timedelta

from apps.parser.base import BaseParser
from django.utils import timezone
from bs4 import BeautifulSoup

JAMBASE_SLUG_TO_CODE = {
    '/id': 'ID', 'indonesia': 'ID',
    '/eg': 'EG', 'egypt': 'EG',
    '/in': 'IN', 'india': 'IN',
    '/th': 'TH', 'thailand': 'TH',
    '/ar': 'AR', 'argentina': 'AR',
    '/am': 'AM', 'armenia': 'AM',
    '/ge': 'GE', 'georgia': 'GE',
    '/cy': 'CY', 'cyprus': 'CY',
    '/mx': 'MX', 'mexico': 'MX',
    '/ae': 'AE', 'dubai': 'AE', 'uae': 'AE',
    '/us': 'US', 'usa': 'US',
    '/tr': 'TR', 'turkey': 'TR',
}


class JamBaseParser(BaseParser):
    """
    JamBase API (schema.org формат).

    КЛЮЧЕВОЕ:
    - Фильтр по стране: geoCountryIso2 (НЕ country!)
    - addressCountry — DICT: {'identifier': 'US', 'name': '...'}
    - addressRegion — DICT: {'identifier': 'US-FL', 'name': '...'}
    - performer[].name → артисты
    - performer[].genre → жанры
    - offers[].url → билеты
    """

    API_URL = "https://www.jambase.com/jb-api/v1/events"

    def _get_target_country(self):
        countries = self._get_countries()
        if countries:
            c = countries[0].upper().strip()
            if len(c) == 2:
                return c
        combined = f"{self.source.name} {self.source.url}".lower()
        for key, code in JAMBASE_SLUG_TO_CODE.items():
            if key in combined:
                return code
        return ''

    # ===== ИЗВЛЕЧЕНИЕ ИЗ SCHEMA.ORG =====

    def _get_country_from_addr(self, addr):
        """
        addressCountry может быть:
        - dict: {'identifier': 'US', 'name': 'United States'}
        - string: 'US' или 'United States'
        """
        if not addr:
            return ''
        ac = addr.get('addressCountry', '')
        if isinstance(ac, dict):
            # Используем identifier (ISO-2 код)
            return ac.get('identifier', '') or ''
        return str(ac) if ac else ''

    def _get_region_name(self, addr):
        """addressRegion может быть dict или string"""
        if not addr:
            return ''
        ar = addr.get('addressRegion', '')
        if isinstance(ar, dict):
            return ar.get('name', '') or ''
        return str(ar) if ar else ''

    def _extract_venue(self, raw):
        """location → venue info"""
        r = {
            'venue_name': '', 'venue_address': '',
            'city': '', 'region': '',
            'country_code': '',
            'latitude': None, 'longitude': None,
        }

        loc = raw.get('location')
        if isinstance(loc, dict):
            r['venue_name'] = loc.get('name', '') or ''

            addr = loc.get('address')
            if isinstance(addr, dict):
                street = addr.get('streetAddress', '') or ''
                city = addr.get('addressLocality', '') or ''
                region = self._get_region_name(addr)
                postal = addr.get('postalCode', '') or ''
                country_code = self._get_country_from_addr(addr)

                r['city'] = city
                r['region'] = region
                r['country_code'] = country_code

                parts = [
                    p for p in [street, city, region, postal]
                    if p
                ]
                r['venue_address'] = ', '.join(parts)

            geo = loc.get('geo')
            if isinstance(geo, dict):
                try:
                    lat = geo.get('latitude')
                    lng = geo.get('longitude')
                    if lat:
                        r['latitude'] = float(lat)
                    if lng:
                        r['longitude'] = float(lng)
                except (ValueError, TypeError):
                    pass

        elif isinstance(loc, str):
            r['venue_name'] = loc

        return r

    def _extract_artists(self, raw):
        """performer → list of names"""
        performers = raw.get('performer') or []
        if not isinstance(performers, list):
            performers = [performers]
        return [
            p.get('name', '')
            for p in performers
            if isinstance(p, dict) and p.get('name')
        ]

    def _extract_genres(self, raw):
        """performer[].genre → unique genres"""
        performers = raw.get('performer') or []
        if not isinstance(performers, list):
            performers = [performers]
        genres = set()
        for p in performers:
            if isinstance(p, dict):
                g = p.get('genre', [])
                if isinstance(g, list):
                    genres.update(g)
                elif isinstance(g, str) and g:
                    genres.add(g)
        return ', '.join(sorted(genres))

    def _extract_ticket_url(self, raw):
        offers = raw.get('offers')
        if isinstance(offers, list) and offers:
            for o in offers:
                if isinstance(o, dict):
                    url = o.get('url', '')
                    if url:
                        return url
        elif isinstance(offers, dict):
            return offers.get('url', '') or ''
        return ''

    def _extract_image(self, raw):
        img = raw.get('image', '') or ''
        if isinstance(img, list) and img:
            img = img[0]
        if isinstance(img, dict):
            img = img.get('url', '') or ''
        return str(img) if img else ''

    # ===== ЗАГРУЗКА =====

    def fetch_events(self):
        target = self._get_target_country()
        if not target:
            self.logger.warning(
                f"JamBase: no target country for "
                f"{self.source.name}"
            )
            return []

        raw = self._fetch_via_api(target)
        if not raw:
            return []

        # Фильтр по стране
        filtered = []
        for ev in raw:
            venue = self._extract_venue(ev)
            ev_country = self._normalize_country(
                venue.get('country_code', '')
            )
            if ev_country == target:
                filtered.append(ev)
            elif not ev_country:
                filtered.append(ev)

        self.logger.info(
            f"JamBase [{target}]: {len(raw)} → "
            f"{len(filtered)} match"
        )
        return filtered

    def _fetch_via_api(self, country_code):
        api_key = (
            self._get_api_key()
            or os.getenv('JAMBASE_API_KEY', '')
        )
        if not api_key:
            self.logger.warning("JamBase: no API key")
            return []

        today = datetime.now().strftime('%Y-%m-%d')
        end = (datetime.now() + timedelta(days=30)).strftime(
            '%Y-%m-%d'
        )

        # ===== ИСПРАВЛЕНО: geoCountryIso2 =====
        params = {
            'apikey': api_key,
            'geoCountryIso2': country_code,
            'eventDateFrom': today,
            'eventDateTo': end,
            'perPage': 50,
        }

        headers = {
            'User-Agent': self._get_random_ua(),
            'Accept': 'application/json',
            'Referer': 'https://www.jambase.com/',
        }

        resp = self._request_with_retry(
            'GET', self.API_URL,
            max_retries=3, timeout=90,
            params=params, headers=headers
        )

        if resp is None:
            return []

        if resp.status_code != 200:
            self.logger.warning(
                f"JamBase API: {resp.status_code}"
            )
            return []

        ct = resp.headers.get('Content-Type', '')
        if 'json' not in ct:
            self.logger.warning(f"JamBase non-JSON: {ct}")
            return []

        try:
            data = resp.json()
        except (ValueError, json.JSONDecodeError) as e:
            self.logger.warning(f"JamBase JSON: {e}")
            return []

        events = data.get('events', [])

        if events:
            v = self._extract_venue(events[0])
            self.logger.info(
                f"JamBase API: {len(events)} events, "
                f"first venue='{v['venue_name']}', "
                f"country='{v['country_code']}'"
            )

        return events

    # ===== ПАРСИНГ =====

    def parse_event(self, raw):
        target = self._get_target_country()
        venue = self._extract_venue(raw)
        artists = self._extract_artists(raw)
        genre = self._extract_genres(raw)
        ticket_url = self._extract_ticket_url(raw)
        image = self._extract_image(raw)

        # Страна: из venue → нормализация
        country_raw = venue.get('country_code', '')
        country = self._normalize_country(country_raw) or target

        # Даты
        event_date = self._parse_date(
            raw.get('startDate', '')
        )
        event_end = self._parse_date(
            raw.get('endDate', '')
        )

        # ID
        ext_id = (
            raw.get('identifier', '')
            or raw.get('id', '')
            or f"jb-{hash(raw.get('url', '')) & 0xFFFFFFFF}"
        )
        # "jambase:14276108" → "jb-14276108"
        ext_id = str(ext_id).replace('jambase:', 'jb-')[:100]

        return {
            'external_id': ext_id,
            'source_type': 'SITE',
            'source_url': raw.get('url', '') or '',
            'title': raw.get('name', '') or '',
            'description': raw.get('description', '') or '',
            'media_files': [],
            'country': country,
            'city': venue.get('city', ''),
            'venue_name': venue.get('venue_name', ''),
            'venue_address': venue.get('venue_address', ''),
            'location': '',
            'latitude': venue.get('latitude'),
            'longitude': venue.get('longitude'),
            'event_date': event_date,
            'event_end': event_end,
            'ticket_price': '',
            'ticket_price_min': None,
            'ticket_price_max': None,
            'ticket_url': ticket_url,
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': artists,
            'genre': genre,
            'image_url': image,
            'raw_data': raw,
            'is_processed': True,
        }

    def _parse_date(self, s):
        if not s:
            return None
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
    def _extract_genres(self, raw):
        """performer[].genre → max 3 уникальных жанра"""
        performers = raw.get('performer') or []
        if not isinstance(performers, list):
            performers = [performers]
        genres = set()
        for p in performers:
            if isinstance(p, dict):
                g = p.get('genre', [])
                if isinstance(g, list):
                    genres.update(g)
                elif isinstance(g, str) and g:
                    genres.add(g)
        # Берём макс 3 жанра, обрезаем до 95 символов
        result = ', '.join(sorted(genres)[:3])
        return result[:95]