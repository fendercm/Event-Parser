import re
import hashlib
from datetime import datetime
from bs4 import BeautifulSoup
from django.utils import timezone
from apps.parser.base import BaseParser


class BugeceParser(BaseParser):
    def fetch_events(self):
        html = self._fetch_html(self.source.url)
        if not html:
            return []

        soup = BeautifulSoup(html, 'html.parser')
        events = []
        seen = set()

        for a in soup.find_all('a', href=True):
            href = (a.get('href') or '').strip()
            if '/event/' not in href:
                continue

            if not href.startswith('http'):
                href = f"https://bugece.co{href}"

            href = href.split('?')[0].rstrip('/')

            if href in seen:
                continue
            seen.add(href)

            # Сырой текст карточки
            raw_text = a.get_text(" ", strip=True)
            raw_text = re.sub(r'\s+', ' ', raw_text).strip()

            # Извлекаем название
            title = self._extract_title(a, href, raw_text)

            # Дата из URL: формат MM-DD-YY
            event_date = None
            date_match = re.search(r'(\d{2})-(\d{2})-(\d{2})--', href)
            if date_match:
                try:
                    mm, dd, yy = date_match.groups()
                    dt = datetime(2000 + int(yy), int(mm), int(dd))
                    event_date = timezone.make_aware(dt)
                except (ValueError, TypeError):
                    pass

            # Картинка
            image = self._extract_image(a)

            # Venue
            venue_name = self._extract_venue(raw_text)

            # City
            city = self._extract_city(raw_text, title, venue_name)

            # External ID
            eid = self._extract_external_id(href)

            events.append({
                'external_id': f"bg_{eid}",
                'url': href,
                'title': title,
                'event_date': event_date,
                'image': image,
                'venue_name': venue_name,
                'city': city,
                'raw_text': raw_text,
            })

        self.logger.info(f"Bugece: found {len(events)} events from main page")
        return events

    def parse_event(self, raw):
        source_url = raw.get('url', '')
        event_date = raw.get('event_date')

        safe_raw = {
            'url': raw.get('url', ''),
            'title': raw.get('title', ''),
            'external_id': raw.get('external_id', ''),
            'image': raw.get('image', ''),
            'venue_name': raw.get('venue_name', ''),
            'city': raw.get('city', ''),
            'raw_text': raw.get('raw_text', ''),
            'event_date_str': event_date.isoformat() if event_date else '',
        }

        return {
            'external_id': raw.get('external_id') or f"bg_{self._extract_external_id(source_url)}",
            'source_type': 'SITE',
            'source_url': source_url or '',
            'title': (raw.get('title') or '')[:255],
            'description': '',
            'media_files': [],
            'country': 'TR',
            'city': raw.get('city') or 'Istanbul',
            'venue_name': (raw.get('venue_name') or '')[:200],
            'venue_address': '',
            'location': '',
            'latitude': None,
            'longitude': None,
            'event_date': event_date,
            'event_end': None,
            'ticket_price': '',
            'ticket_price_min': None,
            'ticket_price_max': None,
            'ticket_url': source_url,
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': [],
            'genre': '',
            'image_url': (raw.get('image') or '')[:500],
            'raw_data': safe_raw,
            'is_processed': True,
        }

    def _fetch_html(self, url):
        # 1. Быстрый curl_cffi
        try:
            from curl_cffi import requests as cffi
            resp = cffi.get(
                url,
                impersonate='chrome120',
                timeout=10,
                headers={
                    'User-Agent': self._get_random_ua(),
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Connection': 'close',
                }
            )
            if resp.status_code == 200 and resp.text:
                return resp.text
            self.logger.warning(
                f"Bugece curl_cffi bad status {resp.status_code}: {url}"
            )
        except Exception as e:
            self.logger.warning(f"Bugece curl_cffi error: {e}")

        # 2. Fallback на обычный requests
        try:
            resp = self._request_with_retry(
                'GET',
                url,
                max_retries=1,
                timeout=10,
                headers={
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Referer': 'https://www.google.com/',
                    'Connection': 'close',
                }
            )
            if resp and resp.status_code == 200 and resp.text:
                return resp.text
            self.logger.warning(
                f"Bugece requests bad status {getattr(resp, 'status_code', None)}: {url}"
            )
        except Exception as e:
            self.logger.warning(f"Bugece requests error: {e}")

        return None

    def _extract_external_id(self, href):
        match = re.search(r'--([a-f0-9]+)(?:$|\?)', href)
        if match:
            return match.group(1)
        return hashlib.md5(href.encode('utf-8')).hexdigest()

    def _extract_image(self, a):
        img_tag = a.find('img')
        if not img_tag:
            return ''

        image = (
            img_tag.get('src')
            or img_tag.get('data-src')
            or img_tag.get('data-lazy-src')
            or ''
        )

        if image.startswith('//'):
            image = 'https:' + image
        elif image.startswith('/'):
            image = 'https://bugece.co' + image

        return image

    def _extract_title(self, a, href, raw_text):
        title = a.get_text(" ", strip=True)
        title = re.sub(r'\s+', ' ', title).strip()

        if not title or len(title) < 3:
            img = a.find('img')
            title = img.get('alt', '') if img else ''
            title = re.sub(r'\s+', ' ', title).strip()

        if not title or len(title) < 3:
            match = re.search(r'/event/(.+?)--', href)
            if match:
                title = match.group(1).replace('-', ' ').title()

        title = self._clean_title(title or raw_text)

        return title[:255]

    def _clean_title(self, text):
        if not text:
            return ''

        text = re.sub(r'\s+', ' ', text).strip()

        # Убираем CTA
        text = re.sub(r'\bSATIN AL\b', ' ', text, flags=re.IGNORECASE)
        text = re.sub(r'\bBİLET AL\b', ' ', text, flags=re.IGNORECASE)
        text = re.sub(r'\bBILET AL\b', ' ', text, flags=re.IGNORECASE)

        # Обрезаем после дня недели / месяца / timezone
        text = re.split(
            r'\b(?:Pzt|Sal|Çar|Per|Cum|Cmt|Paz)\b|'
            r'\b(?:Ocak|Şub|Sub|Mart|Nis|May|Haz|Tem|Ağu|Agu|Eyl|Eki|Kas|Ara)\b|'
            r'\bGMT[+-]\d+\b',
            text,
            maxsplit=1,
            flags=re.IGNORECASE
        )[0]

        text = re.sub(r'\s+', ' ', text).strip(' -|,')
        return text

    def _extract_venue(self, raw_text):
        if not raw_text:
            return ''

        text = re.sub(r'\s+', ' ', raw_text).strip()

        # Убираем CTA
        text = re.sub(r'\bSATIN AL\b', ' ', text, flags=re.IGNORECASE)
        text = re.sub(r'\bBİLET AL\b', ' ', text, flags=re.IGNORECASE)
        text = re.sub(r'\bBILET AL\b', ' ', text, flags=re.IGNORECASE)

        # Отрезаем title до дня недели
        parts = re.split(
            r'\b(?:Pzt|Sal|Çar|Per|Cum|Cmt|Paz)\b',
            text,
            maxsplit=1,
            flags=re.IGNORECASE
        )

        tail = parts[1].strip() if len(parts) > 1 else text

        # Убираем месяц/дату и timezone
        tail = re.sub(
            r'\b(?:Ocak|Şub|Sub|Mart|Nis|May|Haz|Tem|Ağu|Agu|Eyl|Eki|Kas|Ara)\s+\d{1,2}\b',
            ' ',
            tail,
            flags=re.IGNORECASE
        )
        tail = re.sub(r'\bGMT[+-]\d+\b', ' ', tail, flags=re.IGNORECASE)

        tail = re.sub(r'\s+', ' ', tail).strip(' -|,')

        # Часто venue идёт после последнего дефиса
        candidates = [c.strip() for c in re.split(r'[-|•]', tail) if c.strip()]
        if candidates:
            venue = candidates[-1]
            if 2 < len(venue) < 200:
                return venue

        return tail[:200]

    def _extract_city(self, raw_text, title='', venue_name=''):
        text = " ".join([raw_text or '', title or '', venue_name or ''])

        city_patterns = [
            ('İstanbul', 'Istanbul'),
            ('Istanbul', 'Istanbul'),
            ('Ankara', 'Ankara'),
            ('İzmir', 'Izmir'),
            ('Izmir', 'Izmir'),
            ('Antalya', 'Antalya'),
            ('Bursa', 'Bursa'),
            ('Eskişehir', 'Eskisehir'),
            ('Eskisehir', 'Eskisehir'),
        ]

        for needle, normalized in city_patterns:
            if needle.lower() in text.lower():
                return normalized

        return 'Istanbul'