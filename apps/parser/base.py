from abc import ABC, abstractmethod
from apps.events.models import Event
from playwright.sync_api import sync_playwright
from concurrent.futures import ThreadPoolExecutor
import time
import re
import os
import logging
import random

logger = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
]
COUNTRY_NAME_TO_CODE = {
    'united states': 'US', 'united states of america': 'US', 'usa': 'US',
    'indonesia': 'ID', 'mexico': 'MX', 'egypt': 'EG',
    'india': 'IN', 'thailand': 'TH', 'argentina': 'AR',
    'armenia': 'AM', 'georgia': 'GE', 'cyprus': 'CY',
    'united arab emirates': 'AE', 'turkey': 'TR', 'türkiye': 'TR',
    'germany': 'DE', 'united kingdom': 'GB', 'great britain': 'GB',
    'france': 'FR', 'spain': 'ES', 'italy': 'IT',
    'brazil': 'BR', 'canada': 'CA', 'australia': 'AU',
    'japan': 'JP', 'south korea': 'KR', 'china': 'CN',
    'russia': 'RU', 'netherlands': 'NL', 'portugal': 'PT',
    'colombia': 'CO', 'chile': 'CL', 'peru': 'PE',
    'south africa': 'ZA', 'nigeria': 'NG', 'kenya': 'KE',
    'morocco': 'MA', 'tunisia': 'TN', 'lebanon': 'LB',
    'israel': 'IL', 'jordan': 'JO', 'saudi arabia': 'SA',
    'qatar': 'QA', 'bahrain': 'BH', 'kuwait': 'KW',
    'oman': 'OM', 'pakistan': 'PK', 'bangladesh': 'BD',
    'sri lanka': 'LK', 'nepal': 'NP', 'vietnam': 'VN',
    'philippines': 'PH', 'malaysia': 'MY', 'singapore': 'SG',
    'new zealand': 'NZ', 'ireland': 'IE', 'scotland': 'GB',
    'wales': 'GB', 'sweden': 'SE', 'norway': 'NO',
    'denmark': 'DK', 'finland': 'FI', 'poland': 'PL',
    'czech republic': 'CZ', 'czechia': 'CZ', 'austria': 'AT',
    'switzerland': 'CH', 'belgium': 'BE', 'greece': 'GR',
    'croatia': 'HR', 'serbia': 'RS', 'romania': 'RO',
    'bulgaria': 'BG', 'hungary': 'HU', 'ukraine': 'UA',
    'costa rica': 'CR', 'panama': 'PA', 'jamaica': 'JM',
    'puerto rico': 'PR', 'dominican republic': 'DO', 'cuba': 'CU',
    'uruguay': 'UY', 'paraguay': 'PY', 'bolivia': 'BO',
    'ecuador': 'EC', 'venezuela': 'VE', 'guatemala': 'GT',
    'honduras': 'HN', 'el salvador': 'SV', 'nicaragua': 'NI',
    'taiwan': 'TW', 'hong kong': 'HK', 'cambodia': 'KH',
    'myanmar': 'MM', 'laos': 'LA',
}


class BaseParser(ABC):
    """Базовый класс для парсеров"""

    def __init__(self, source):
        """
        Args:
            source: SourcePreset instance с полями:
                - url, name, source_type
                - api_endpoint, api_key
                - countries
                - parser_class
                - is_active
        """
        self.source = source
        self.logger = logging.getLogger(self.__class__.__name__)

    # --- Утилиты из модели SourcePreset ---

    def _get_api_key(self):
        """API-ключ из модели источника"""
        return getattr(self.source, 'api_key', '') or ''

    def _get_api_endpoint(self):
        """API-эндпоинт из модели источника"""
        return getattr(self.source, 'api_endpoint', '') or ''

    def _get_countries(self):
        """Страны из модели источника"""
        countries = getattr(self.source, 'countries', '') or ''
        if isinstance(countries, str):
            return [c.strip() for c in countries.split(',') if c.strip()]
        return countries if isinstance(countries, list) else []

    def _get_random_ua(self):
        return random.choice(USER_AGENTS)

    # --- Playwright ---

    def _run_in_thread(self, func, *args, **kwargs):
        """Запускает функцию в отдельном потоке"""
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(func, *args, **kwargs)
            return future.result(timeout=120)

    def _get_stealth_browser(self):
        """Создаёт браузер с обходом детекции"""
        playwright = sync_playwright().start()

        browser = playwright.chromium.launch(
            headless=True,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-gpu',
                '--disable-blink-features=AutomationControlled',
                '--window-size=1920,1080',
            ]
        )

        ua = self._get_random_ua()

        context = browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent=ua,
            locale='en-US',
            timezone_id='America/New_York',
            java_script_enabled=True,
            bypass_csp=True,
        )

        page = context.new_page()

        page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5]
            });
            Object.defineProperty(navigator, 'languages', {
                get: () => ['en-US', 'en']
            });
            window.chrome = {
                runtime: {},
                loadTimes: function() {},
                csi: function() {},
                app: {}
            };
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) => (
                parameters.name === 'notifications' ?
                Promise.resolve({ state: Notification.permission }) :
                originalQuery(parameters)
            );
        """)

        return browser, context, page, playwright

    def _fetch_with_playwright(self, url, wait_selector=None, wait_time=5):
        """
        Загрузка страницы через Playwright (thread-safe).

        Returns:
            dict: {'success': bool, 'html': str, 'url': str, 'error': str}
        """

        def _do_fetch():
            browser, context, page, playwright = None, None, None, None
            try:
                browser, context, page, playwright = self._get_stealth_browser()

                page.set_default_timeout(30000)

                # Блокируем тяжёлые ресурсы
                page.route(
                    "**/*.{png,jpg,jpeg,gif,svg,ico,woff,woff2,mp4,webm}",
                    lambda route: route.abort()
                )

                page.goto(url, wait_until='domcontentloaded', timeout=40000)

                if wait_selector:
                    try:
                        page.wait_for_selector(wait_selector, timeout=15000)
                    except Exception:
                        self.logger.warning(
                            f"Selector '{wait_selector}' not found on {url}"
                        )

                # Эмуляция поведения
                page.evaluate("window.scrollBy(0, 300)")
                time.sleep(1)
                page.evaluate("window.scrollBy(0, 500)")
                time.sleep(wait_time)

                html = page.content()
                current_url = page.url

                self.logger.info(
                    f"Playwright OK: {url} ({len(html)} bytes)"
                )

                return {
                    'success': True,
                    'html': html,
                    'url': current_url,
                    'error': ''
                }

            except Exception as e:
                self.logger.error(f"Playwright error: {url} → {e}")
                return {
                    'success': False,
                    'html': '',
                    'url': url,
                    'error': str(e)
                }
            finally:
                try:
                    if page:
                        page.close()
                    if context:
                        context.close()
                    if browser:
                        browser.close()
                    if playwright:
                        playwright.stop()
                except Exception:
                    pass

        return self._run_in_thread(_do_fetch)

    # --- Абстрактные методы ---

    @abstractmethod
    def fetch_events(self) -> list:
        pass

    @abstractmethod
    def parse_event(self, raw_data) -> dict:
        pass

    # --- Сохранение ---

    def save_event(self, event_data):
        """Сохранить/обновить событие"""
        event, created = Event.objects.update_or_create(
            source=self.source,
            external_id=event_data['external_id'],
            defaults=event_data
        )
        return event, created

    def parse_and_save(self):
        """Основной цикл: fetch → parse → save"""
        self.logger.info(
            f"Starting: {self.source.name} ({self.source.url})"
        )

        raw_events = self.fetch_events()
        saved_count = 0
        new_count = 0
        error_count = 0

        for raw_event in raw_events:
            try:
                event_data = self.parse_event(raw_event)
                if event_data and event_data.get('external_id'):
                    event, created = self.save_event(event_data)
                    saved_count += 1
                    if created:
                        new_count += 1
            except Exception as e:
                error_count += 1
                self.logger.error(
                    f"Error parsing event: {e}", exc_info=True
                )
                continue

        result = {
            'total': saved_count,
            'new': new_count,
            'updated': saved_count - new_count,
            'errors': error_count,
        }

        self.logger.info(
            f"Done: {self.source.name} → "
            f"{result['new']} new, {result['updated']} updated, "
            f"{result['errors']} errors"
        )

        return result

    def _normalize_country(self, country_value):
        """
        Нормализует страну в 2-буквенный ISO-код.
        Принимает: 'US', 'United States', 'usa', 'Indonesia' и т.д.
        Возвращает: 'US', 'ID' и т.д.
        """
        if not country_value:
            return ''

        val = str(country_value).strip()

        # Уже 2-буквенный код
        if len(val) == 2:
            return val.upper()

        # 3-буквенный код — пробуем маппинг (основные)
        if len(val) == 3:
            iso3_map = {
                'USA': 'US', 'GBR': 'GB', 'DEU': 'DE', 'FRA': 'FR',
                'ESP': 'ES', 'ITA': 'IT', 'BRA': 'BR', 'CAN': 'CA',
                'AUS': 'AU', 'JPN': 'JP', 'CHN': 'CN', 'IND': 'IN',
                'MEX': 'MX', 'ARG': 'AR', 'IDN': 'ID', 'THA': 'TH',
                'TUR': 'TR', 'EGY': 'EG', 'ARE': 'AE', 'GEO': 'GE',
                'ARM': 'AM', 'CYP': 'CY',
            }
            upper = val.upper()
            if upper in iso3_map:
                return iso3_map[upper]

        # Полное название
        lower = val.lower()
        if lower in COUNTRY_NAME_TO_CODE:
            return COUNTRY_NAME_TO_CODE[lower]

        # Если ничего не нашли — обрезаем до 2 символов
        # (лучше чем падать)
        self.logger.warning(
            f"Unknown country '{val}', truncating to '{val[:2].upper()}'"
        )
        return val[:2].upper()
    