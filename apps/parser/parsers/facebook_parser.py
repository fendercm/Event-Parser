import json
import re
import hashlib
import time
import os
from datetime import datetime
from bs4 import BeautifulSoup
from django.utils import timezone
from apps.parser.base import BaseParser


class FacebookParser(BaseParser):
    """
    Парсер Facebook страниц и групп.
    Использует Playwright + cookies для авторизации.
    """

    def __init__(self, source):
        super().__init__(source)
        self.fb_url = source.url.rstrip('/')
        self.cookies = self._load_cookies()
        self.max_posts = 20
        self.scroll_count = 5

    # ===== Cookies =====

    def _load_cookies(self):
        """Загружаем cookies из БД (поле fb_cookies в SourcePreset)"""
        raw = getattr(self.source, 'fb_cookies', '') or ''
        if not raw.strip():
            # Fallback — файл fb_cookies.json
            cookie_file = os.path.join(
                os.path.dirname(__file__), '..', '..', '..',
                'fb_cookies.json'
            )
            if os.path.exists(cookie_file):
                with open(cookie_file, 'r') as f:
                    raw = f.read()
            else:
                self.logger.warning("No FB cookies found")
                return []
        try:
            cookies = json.loads(raw)
            if isinstance(cookies, list):
                return cookies
            return []
        except (json.JSONDecodeError, TypeError):
            self.logger.error("Invalid FB cookies JSON")
            return []

    def _prepare_cookies(self):
        """Приводим cookies к формату Playwright"""
        prepared = []
        for c in self.cookies:
            cookie = {
                'name': c.get('name', ''),
                'value': c.get('value', ''),
                'domain': c.get('domain', '.facebook.com'),
                'path': c.get('path', '/'),
            }
            if not cookie['name'] or not cookie['value']:
                continue

            # Playwright требует точный формат
            if 'expirationDate' in c:
                cookie['expires'] = float(c['expirationDate'])
            elif 'expires' in c:
                try:
                    cookie['expires'] = float(c['expires'])
                except (ValueError, TypeError):
                    pass

            cookie['httpOnly'] = c.get('httpOnly', False)
            cookie['secure'] = c.get('secure', True)
            cookie['sameSite'] = c.get('sameSite', 'None')

            # sameSite должен быть один из допустимых
            if cookie['sameSite'] not in ('Strict', 'Lax', 'None'):
                cookie['sameSite'] = 'None'

            prepared.append(cookie)

        return prepared

    # ===== Получение HTML =====

    def _fetch_facebook_html(self):
        """Загружаем страницу FB через Playwright с cookies"""
        from playwright.sync_api import sync_playwright

        def _do():
            playwright_inst = None
            browser = None
            context = None
            page = None

            try:
                playwright_inst = sync_playwright().start()
                browser = playwright_inst.chromium.launch(
                    headless=True,
                    args=[
                        '--no-sandbox',
                        '--disable-setuid-sandbox',
                        '--disable-dev-shm-usage',
                        '--disable-gpu',
                        '--disable-blink-features='
                        'AutomationControlled',
                    ]
                )

                context = browser.new_context(
                    user_agent=self._get_random_ua(),
                    viewport={'width': 1920, 'height': 1080},
                    locale='en-US',
                    timezone_id='America/New_York',
                )

                # Добавляем cookies
                cookies = self._prepare_cookies()
                if cookies:
                    context.add_cookies(cookies)
                    self.logger.info(
                        f"Loaded {len(cookies)} FB cookies"
                    )
                else:
                    self.logger.warning(
                        "No cookies — FB will show limited content"
                    )

                page = context.new_page()

                # Блокируем тяжёлые ресурсы
                page.route(
                    "**/*.{mp4,webm,mp3,woff,woff2}",
                    lambda route: route.abort()
                )

                # Определяем URL
                url = self._build_url()
                self.logger.info(f"FB: loading {url}")

                page.goto(
                    url,
                    wait_until='domcontentloaded',
                    timeout=60000
                )
                time.sleep(3)

                # Закрываем попап логина если есть
                self._close_login_popup(page)

                # Скроллим для загрузки постов
                for i in range(self.scroll_count):
                    page.evaluate("window.scrollBy(0, 1000)")
                    time.sleep(2)
                    self.logger.debug(
                        f"Scroll {i+1}/{self.scroll_count}"
                    )

                html = page.content()
                self.logger.info(
                    f"FB: got {len(html)} bytes from {url}"
                )
                return html

            except Exception as e:
                self.logger.error(f"FB fetch error: {e}")
                return ''

            finally:
                try:
                    if page:
                        page.close()
                    if context:
                        context.close()
                    if browser:
                        browser.close()
                    if playwright_inst:
                        playwright_inst.stop()
                except Exception:
                    pass

        return self._run_in_thread(_do)

    def _build_url(self):
        """Строим URL в зависимости от типа (группа/страница)"""
        url = self.fb_url

        # Для групп — показываем хронологически
        if '/groups/' in url:
            if '?' not in url:
                url += '?sorting_setting=CHRONOLOGICAL'

        return url

    def _close_login_popup(self, page):
        """Закрываем попап 'Войдите в Facebook'"""
        try:
            close_btn = page.query_selector(
                '[aria-label="Close"], '
                '[data-testid="royal_login_bar_close"]'
            )
            if close_btn:
                close_btn.click()
                time.sleep(1)
                self.logger.debug("Closed login popup")
        except Exception:
            pass

    # ===== Извлечение постов =====

    def _extract_posts(self, html):
        """Извлекаем посты из HTML"""
        soup = BeautifulSoup(html, 'html.parser')
        posts = []

        # Способ 1: ищем по role="article"
        articles = soup.find_all(attrs={'role': 'article'})
        for article in articles[:self.max_posts]:
            post = self._extract_post_data(article)
            if post and len(post.get('text', '')) > 30:
                posts.append(post)

        # Способ 2: если article не нашли — ищем div
        # с data-ad-preview
        if not posts:
            for div in soup.find_all(
                'div', attrs={'data-ad-preview': 'message'}
            )[:self.max_posts]:
                text = div.get_text('\n').strip()
                if len(text) > 30:
                    posts.append({
                        'text': text,
                        'links': self._extract_links(div),
                        'images': [],
                        'timestamp': '',
                    })

        # Способ 3: ищем по структуре FB
        if not posts:
            for div in soup.find_all('div', class_=True):
                text = div.get_text('\n').strip()
                if (len(text) > 100 and len(text) < 5000
                        and self._looks_like_event(text)):
                    # Проверяем что это не вложенный элемент
                    parent_text = ''
                    if div.parent:
                        parent_text = div.parent.get_text()
                    if len(parent_text) < len(text) * 3:
                        posts.append({
                            'text': text,
                            'links': self._extract_links(div),
                            'images': [],
                            'timestamp': '',
                        })
                    if len(posts) >= self.max_posts:
                        break

        self.logger.info(
            f"FB: extracted {len(posts)} posts"
        )
        return posts

    def _extract_post_data(self, article):
        """Извлекаем данные из одного article"""
        text = article.get_text('\n').strip()
        if not text:
            return None

        links = self._extract_links(article)

        # Ищем изображения
        images = []
        for img in article.find_all('img'):
            src = img.get('src', '')
            if ('scontent' in src or 'fbcdn' in src):
                images.append(src)

        # Ищем timestamp
        timestamp = ''
        time_el = article.find('abbr')
        if time_el:
            timestamp = time_el.get('data-utime', '')
            if not timestamp:
                timestamp = time_el.get_text()

        return {
            'text': text,
            'links': links,
            'images': images,
            'timestamp': timestamp,
        }

    def _extract_links(self, element):
        """Извлекаем ссылки"""
        links = []
        for a in element.find_all('a', href=True):
            href = a['href']
            if href and not href.startswith('#'):
                links.append(href)
        return links

    # ===== Фильтрация =====

    def _looks_like_event(self, text):
        """Проверяем что текст похож на событие"""
        keywords = [
            # English
            'concert', 'event', 'festival', 'party',
            'show', 'live', 'performance', 'dj',
            'gig', 'tour', 'tickets', 'doors open',
            'lineup', 'entry', 'admission',
            # Русский
            'концерт', 'вечеринка', 'фестиваль',
            'мероприятие', 'билеты', 'вход',
            # Даты
            'friday', 'saturday', 'sunday', 'monday',
            'tuesday', 'wednesday', 'thursday',
            'pm', 'am',
        ]
        text_lower = text.lower()
        return any(kw in text_lower for kw in keywords)

    # ===== Парсинг дат =====

    def _extract_date(self, text):
        """Ищем дату в тексте"""
        patterns = [
            # Friday, April 3rd
            r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|'
            r'Saturday|Sunday),?\s+'
            r'((?:January|February|March|April|May|June|'
            r'July|August|September|October|November|'
            r'December)\s+\d{1,2}(?:st|nd|rd|th)?'
            r'(?:\s*,?\s*\d{4})?)',

            # 25 January 2025 / 25 Jan 2025
            r'(\d{1,2})\s+'
            r'(January|February|March|April|May|June|'
            r'July|August|September|October|November|'
            r'December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|'
            r'Sep|Oct|Nov|Dec)\s+(\d{4})',

            # January 25, 2025
            r'(January|February|March|April|May|June|'
            r'July|August|September|October|November|'
            r'December)\s+(\d{1,2}),?\s+(\d{4})',

            # 2025-01-25
            r'(\d{4})-(\d{2})-(\d{2})',

            # 25/01/2025 или 25.01.2025
            r'(\d{1,2})[./](\d{1,2})[./](\d{4})',
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    from dateutil import parser as dateparser
                    return timezone.make_aware(
                        dateparser.parse(
                            match.group(0),
                            dayfirst=True,
                            fuzzy=True
                        )
                    )
                except Exception:
                    continue
        return None

    def _extract_time(self, text):
        """Ищем время в тексте"""
        patterns = [
            r'(\d{1,2}:\d{2}\s*(?:AM|PM|am|pm))',
            r'(\d{1,2}\s*(?:AM|PM|am|pm))',
            r'doors?\s*(?:open)?\s*(?:at)?\s*(\d{1,2}[:.]\d{2})',
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1)
        return ''

    def _extract_venue(self, text):
        """Ищем название площадки"""
        patterns = [
            r'(?:at|@|venue[:\s]+|location[:\s]+)\s*'
            r'([A-Z][A-Za-z\s&\'\"]+(?:Club|Bar|Hall|'
            r'Arena|Theater|Theatre|Lounge|Pub|Stage|'
            r'Space|Room|Garden|Terrace|Rooftop))',
            r'📍\s*(.+)',
            r'🏠\s*(.+)',
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(1).strip()[:200]
        return ''

    def _extract_price(self, text):
        """Ищем цену"""
        patterns = [
            r'(?:price|ticket|entry|admission|cover)'
            r'[:\s]*[\$€£]?\s*(\d+(?:[.,]\d+)?)',
            r'[\$€£]\s*(\d+(?:[.,]\d+)?)',
            r'(\d+(?:[.,]\d+)?)\s*(?:USD|EUR|GBP|EGP|'
            r'TRY|AED|THB|IDR|ARS|GEL|AMD)',
            r'(?:free|бесплатно|free entry)',
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(0).strip()[:100]
        return ''

    # ===== Основные методы =====

    def fetch_events(self) -> list:
        html = self._fetch_facebook_html()
        if not html:
            self.logger.error("FB: empty HTML")
            return []

        posts = self._extract_posts(html)

        # Фильтруем только посты про события
        event_posts = [
            p for p in posts
            if self._looks_like_event(p['text'])
        ]

        self.logger.info(
            f"FB: {len(posts)} total posts, "
            f"{len(event_posts)} event posts"
        )
        return event_posts

    def parse_event(self, raw_data) -> dict:
        text = raw_data.get('text', '')
        links = raw_data.get('links', [])
        images = raw_data.get('images', [])

        # Заголовок — первая значимая строка
        lines = [
            l.strip() for l in text.split('\n')
            if l.strip() and len(l.strip()) > 5
        ]
        title = lines[0][:255] if lines else 'Facebook Event'

        # Дата
        event_date = self._extract_date(text)

        # Площадка
        venue = self._extract_venue(text)

        # Цена
        price = self._extract_price(text)

        # Время
        time_str = self._extract_time(text)

        # Изображение
        image_url = images[0] if images else ''

        # Ссылка на билеты
        ticket_url = ''
        for link in links:
            if any(kw in link.lower() for kw in [
                'ticket', 'buy', 'book', 'rsvp',
                'eventbrite', 'ra.co'
            ]):
                ticket_url = link
                break

        # Уникальный ID
        external_id = hashlib.md5(
            f"{self.fb_url}_{title}_{text[:100]}".encode()
        ).hexdigest()[:100]

        # Страна из настроек источника
        countries = self._get_countries()
        country = countries[0] if countries else ''

        return {
            'external_id': f"fb_{external_id}",
            'source_type': 'FB',
            'source_url': self.fb_url,
            'title': title,
            'description': text[:5000],
            'media_files': [
                {'url': img, 'type': 'image'}
                for img in images[:5]
            ],
            'country': country,
            'city': '',
            'venue_name': venue,
            'venue_address': '',
            'location': '',
            'latitude': None,
            'longitude': None,
            'event_date': event_date,
            'event_end': None,
            'ticket_price': price,
            'ticket_price_min': None,
            'ticket_price_max': None,
            'ticket_url': ticket_url,
            'rsvp_url': '',
            'author_name': '',
            'author_contact': '',
            'artists': [],
            'genre': '',
            'image_url': (image_url or '')[:500],
            'raw_data': raw_data,
            'is_processed': True,
        }