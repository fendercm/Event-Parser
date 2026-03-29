import re
from datetime import datetime
from bs4 import BeautifulSoup
from django.utils import timezone
from apps.parser.base import BaseParser


class UOBLiveParser(BaseParser):
    """Парсер uoblive.asia — Elementor loop items"""

    MONTHS = {
        'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4,
        'may': 5, 'jun': 6, 'jul': 7, 'aug': 8,
        'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
    }

    def fetch_events(self):
        html = self._fetch_html(self.source.url)
        if not html:
            return []

        soup = BeautifulSoup(html, 'html.parser')
        events = []
        seen = set()

        # Находим карточки предстоящих событий
        all_divs = soup.find_all('div')
        cards = []
        for div in all_divs:
            classes_str = ' '.join(div.get('class', []))
            if 'e-loop-item' in classes_str and 'category-whats-on' in classes_str:
                cards.append(div)

        self.logger.info(f"UOBLive: found {len(cards)} upcoming event cards")

        for card in cards:
            try:
                text = card.get_text(' ', strip=True)

                # URL
                a_tag = card.find('a', href=True)
                source_url = ''
                if a_tag:
                    href = a_tag['href']
                    source_url = href if href.startswith('http') else f"https://www.uoblive.asia{href}"

                if source_url in seen:
                    continue
                seen.add(source_url)

                # Заголовок
                title = ''

                # 1. Ищем h-теги внутри карточки
                for htag in card.find_all(['h1', 'h2', 'h3', 'h4', 'h5']):
                    t = htag.get_text(strip=True)
                    if t and len(t) > 3:
                        title = t
                        break

                # 2. img alt — только если выглядит как название (не filename)
                if not title:
                    img = card.find('img')
                    if img:
                        alt = img.get('alt', '').strip()
                        # Filename признаки: подчёркивания, размеры, px, расширения
                        is_filename = any(x in alt for x in [
                            '_', 'px', '.jpg', '.png', 'x1080', 'x1350',
                            'Vertical', 'Horizontal', 'Main_', 'AW_'
                        ])
                        if alt and len(alt) > 3 and not is_filename:
                            title = alt

                # 3. Slug из URL
                if not title and source_url:
                    slug = source_url.rstrip('/').split('/')[-1]
                    # Убираем технические суффиксы
                    slug = re.sub(r'-(23rd|the|re|an?|in|of|at|by)$', '', slug)
                    title = ' '.join(w.capitalize() for w in slug.split('-'))

                # Картинка
                image = ''
                img = card.find('img')
                if img:
                    image = img.get('src') or img.get('data-src', '') or ''
                    if image.startswith('data:'):
                        image = img.get('data-src', '') or img.get('data-lazy-src', '') or ''

                # Дата
                event_date = self._parse_date_from_text(text)

                # Post ID
                classes_str = ' '.join(card.get('class', []))
                id_match = re.search(r'post-(\d+)', classes_str)
                post_id = id_match.group(1) if id_match else ''
                eid = post_id or re.sub(r'[^a-z0-9]', '_', title.lower())[:50]

                events.append({
                    'eid': eid,
                    'title': title,
                    'event_date': event_date,
                    'source_url': source_url,
                    'image': image,
                })

            except Exception as e:
                self.logger.debug(f"UOBLive card error: {e}")
                continue

        self.logger.info(f"UOBLive: returning {len(events)} events")
        return events
    def _parse_date_from_text(self, text):
        """Парсим дату: 'Mar 29, 2026', 'Apr 10 - 13, 2026', 'May 16-17, 2026'"""
        if not text:
            return None

        patterns = [
            # "Mar 29, 2026" / "Apr 10 - 13, 2026" / "May 16-17, 2026"
            r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})(?:\s*[-–]\s*\d{1,2})?,?\s+(\d{4})',
            # "June 6-7, 2026"
            r'(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:\s*[-–]\s*\d{1,2})?,?\s+(\d{4})',
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    month_str, day_str, year_str = match.groups()
                    month = self.MONTHS.get(month_str[:3].lower())
                    if not month:
                        continue
                    day = int(day_str)
                    year = int(year_str)
                    dt = datetime(year, month, day, 20, 0)
                    return timezone.make_aware(dt)
                except (ValueError, KeyError):
                    continue
        return None

    def parse_event(self, raw):
        source_url = raw.get('source_url', '') or ''
        title = raw.get('title', '') or ''
        eid = raw.get('eid', '') or str(hash(title + source_url))

        return {
            'external_id': f"uob_{eid}",
            'source_type': 'SITE',
            'source_url': source_url[:500],
            'title': title[:255],
            'description': '',
            'media_files': [],
            'country': 'TH',
            'city': 'Bangkok',
            'venue_name': 'UOB Live',
            'venue_address': 'Emsphere, Sukhumvit, Bangkok, Thailand',
            'location': '',
            'latitude': None,
            'longitude': None,
            'event_date': raw.get('event_date'),
            'event_end': None,
            'ticket_price': '',
            'ticket_price_min': None,
            'ticket_price_max': None,
            'ticket_url': source_url[:500],
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': [],
            'genre': 'Music',
            'image_url': (raw.get('image', '') or '')[:500],
            'raw_data': {
                'eid': eid,
                'title': title,
                'url': source_url,
            },
            'is_processed': True,
        }

    def _fetch_html(self, url):
        try:
            from curl_cffi import requests as cffi
            resp = cffi.get(
                url,
                impersonate='chrome120',
                timeout=30,
                headers={
                    'User-Agent': self._get_random_ua(),
                    'Accept-Language': 'en-US,en;q=0.9',
                }
            )
            if resp.status_code == 200:
                return resp.text
            self.logger.error(f"UOBLive HTTP {resp.status_code}")
        except Exception as e:
            self.logger.error(f"UOBLive fetch error: {e}")
        return None