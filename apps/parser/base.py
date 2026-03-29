from abc import ABC, abstractmethod
from apps.events.models import Event
from playwright.sync_api import sync_playwright
from concurrent.futures import ThreadPoolExecutor
from django.utils import timezone
import requests
import time
import re
import os
import logging
import random

logger = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) "
    "Gecko/20100101 Firefox/125.0",
]

ALLOWED_COUNTRIES = {
    'ID', 'EG', 'IN', 'TH', 'AR', 'AM', 'GE', 'CY',
    'MX', 'AE', 'US', 'TR',
}

COUNTRY_NAME_TO_CODE = {
    'united states': 'US', 'united states of america': 'US',
    'usa': 'US', 'u.s.a.': 'US', 'u.s.': 'US',
    'indonesia': 'ID', 'egypt': 'EG',
    'india': 'IN', 'thailand': 'TH',
    'argentina': 'AR', 'armenia': 'AM',
    'georgia': 'GE', 'cyprus': 'CY',
    'mexico': 'MX', 'méxico': 'MX',
    'united arab emirates': 'AE', 'uae': 'AE',
    'turkey': 'TR', 'türkiye': 'TR', 'turkiye': 'TR',
    'germany': 'DE', 'uk': 'GB', 'united kingdom': 'GB',
    'france': 'FR', 'spain': 'ES', 'italy': 'IT',
    'brazil': 'BR', 'canada': 'CA', 'australia': 'AU',
    'japan': 'JP', 'netherlands': 'NL', 'south korea': 'KR',
    'china': 'CN', 'russia': 'RU', 'portugal': 'PT',
    'colombia': 'CO', 'chile': 'CL', 'peru': 'PE',
    'south africa': 'ZA', 'nigeria': 'NG',
    'morocco': 'MA', 'saudi arabia': 'SA',
    'qatar': 'QA', 'bahrain': 'BH',
    'kuwait': 'KW', 'oman': 'OM',
    'pakistan': 'PK', 'sri lanka': 'LK',
    'vietnam': 'VN', 'philippines': 'PH',
    'malaysia': 'MY', 'singapore': 'SG',
    'new zealand': 'NZ', 'ireland': 'IE',
    'sweden': 'SE', 'norway': 'NO', 'denmark': 'DK',
    'finland': 'FI', 'poland': 'PL',
    'czech republic': 'CZ', 'czechia': 'CZ',
    'austria': 'AT', 'switzerland': 'CH',
    'belgium': 'BE', 'greece': 'GR',
    'croatia': 'HR', 'serbia': 'RS',
    'romania': 'RO', 'hungary': 'HU', 'ukraine': 'UA',
    'costa rica': 'CR', 'jamaica': 'JM',
    'puerto rico': 'PR', 'cuba': 'CU',
    'uruguay': 'UY', 'ecuador': 'EC',
    'venezuela': 'VE', 'bolivia': 'BO',
    'lebanon': 'LB', 'israel': 'IL', 'jordan': 'JO',
    'hong kong': 'HK', 'taiwan': 'TW',
    'cambodia': 'KH', 'nepal': 'NP',
}

ISO3_TO_ISO2 = {
    'USA': 'US', 'GBR': 'GB', 'DEU': 'DE', 'FRA': 'FR',
    'ESP': 'ES', 'ITA': 'IT', 'BRA': 'BR', 'CAN': 'CA',
    'AUS': 'AU', 'JPN': 'JP', 'CHN': 'CN', 'IND': 'IN',
    'MEX': 'MX', 'ARG': 'AR', 'IDN': 'ID', 'THA': 'TH',
    'TUR': 'TR', 'EGY': 'EG', 'ARE': 'AE', 'GEO': 'GE',
    'ARM': 'AM', 'CYP': 'CY', 'RUS': 'RU', 'NLD': 'NL',
}


class BaseParser(ABC):
    def __init__(self, source):
        self.source = source
        self.logger = logging.getLogger(self.__class__.__name__)

    def _get_api_key(self):
        return getattr(self.source, 'api_key', '') or ''

    def _get_api_endpoint(self):
        return getattr(self.source, 'api_endpoint', '') or ''

    def _get_countries(self):
        countries = getattr(self.source, 'countries', '') or ''
        if isinstance(countries, str):
            return [c.strip() for c in countries.split(',') if c.strip()]
        return countries if isinstance(countries, list) else []

    def _get_random_ua(self):
        return random.choice(USER_AGENTS)

    # ===== НОРМАЛИЗАЦИЯ СТРАН =====

    def _normalize_country(self, value):
        if not value:
            return ''
        val = str(value).strip()
        if len(val) == 2 and val.isalpha():
            return val.upper()
        if len(val) == 3 and val.isalpha():
            code = ISO3_TO_ISO2.get(val.upper())
            if code:
                return code
        lower = val.lower()
        if lower in COUNTRY_NAME_TO_CODE:
            return COUNTRY_NAME_TO_CODE[lower]
        for name, c in COUNTRY_NAME_TO_CODE.items():
            if name in lower:
                return c
        self.logger.warning(f"Unknown country: '{val}'")
        return ''

    def _is_allowed_country(self, country_code):
        return country_code in ALLOWED_COUNTRIES

    # ===== HTTP С RETRY =====

    def _request_with_retry(self, method, url, max_retries=3,
                             timeout=60, **kwargs):
        """
        HTTP-запрос с retry и exponential backoff.
        Возвращает Response или None.
        """
        kwargs.setdefault('timeout', timeout)
        kwargs.setdefault('headers', {})
        if 'User-Agent' not in kwargs['headers']:
            kwargs['headers']['User-Agent'] = self._get_random_ua()

        last_error = None
        for attempt in range(1, max_retries + 1):
            try:
                if attempt > 1:
                    delay = 2 ** attempt + random.uniform(0, 2)
                    self.logger.debug(
                        f"Retry {attempt}/{max_retries} "
                        f"after {delay:.1f}s..."
                    )
                    time.sleep(delay)

                if method.upper() == 'GET':
                    resp = requests.get(url, **kwargs)
                else:
                    resp = requests.post(url, **kwargs)

                return resp

            except requests.exceptions.Timeout as e:
                last_error = e
                self.logger.warning(
                    f"Timeout ({attempt}/{max_retries}): {url}"
                )
            except requests.exceptions.ConnectionError as e:
                last_error = e
                self.logger.warning(
                    f"Connection error ({attempt}/{max_retries}): "
                    f"{url} → {e}"
                )
            except requests.exceptions.RequestException as e:
                last_error = e
                self.logger.warning(
                    f"Request error ({attempt}/{max_retries}): "
                    f"{url} → {e}"
                )
                break  # Не retry для других ошибок

        self.logger.error(
            f"All {max_retries} attempts failed: {url} → {last_error}"
        )
        return None

    # ===== PLAYWRIGHT =====

    def _run_in_thread(self, func, *args, **kwargs):
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(func, *args, **kwargs)
            return future.result(timeout=180)

    def _get_stealth_browser(self):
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
            window.chrome = { runtime: {} };
        """)
        return browser, context, page, playwright

    def _fetch_with_playwright(self, url, wait_selector=None,
                                wait_time=5):
        def _do_fetch():
            browser = context = page = playwright = None
            try:
                browser, context, page, playwright = (
                    self._get_stealth_browser()
                )
                page.set_default_timeout(60000)

                page.route(
                    "**/*.{png,jpg,jpeg,gif,svg,ico,"
                    "woff,woff2,mp4,webm}",
                    lambda route: route.abort()
                )

                page.goto(
                    url, wait_until='domcontentloaded',
                    timeout=60000
                )

                if wait_selector:
                    try:
                        page.wait_for_selector(
                            wait_selector, timeout=20000
                        )
                    except Exception:
                        self.logger.warning(
                            f"Selector '{wait_selector}' "
                            f"not found on {url}"
                        )

                page.evaluate("window.scrollBy(0, 300)")
                time.sleep(1)
                page.evaluate("window.scrollBy(0, 500)")
                time.sleep(wait_time)

                html = page.content()
                self.logger.info(
                    f"Playwright OK: {url} ({len(html)} bytes)"
                )

                return {
                    'success': True,
                    'html': html,
                    'url': page.url,
                    'error': ''
                }
            except Exception as e:
                self.logger.error(
                    f"Playwright error: {url} → {e}"
                )
                return {
                    'success': False,
                    'html': '',
                    'url': url,
                    'error': str(e)
                }
            finally:
                try:
                    if page: page.close()
                    if context: context.close()
                    if browser: browser.close()
                    if playwright: playwright.stop()
                except Exception:
                    pass

        return self._run_in_thread(_do_fetch)

    # ===== Абстрактные методы =====

    @abstractmethod
    def fetch_events(self) -> list:
        pass

    @abstractmethod
    def parse_event(self, raw_data) -> dict:
        pass

    # ===== Сохранение =====

    def save_event(self, event_data):
        """Сохранить с автообрезкой по лимитам модели"""
        # Нормализуем country
        raw_country = event_data.get('country', '')
        if raw_country:
            event_data['country'] = self._normalize_country(
                raw_country
            )

        # Лимиты из модели Event
        LIMITS = {
            'source_type': 10,
            'source_url': 500,
            'title': 255,
            'country': 2,
            'city': 100,
            'venue_name': 200,
            'venue_address': 500,
            'location': 255,
            'ticket_price': 100,
            'ticket_url': 500,
            'rsvp_url': 500,
            'author_name': 200,
            'author_contact': 255,
            'genre': 100,
            'image_url': 500,
            'external_id': 100,
        }

        for field, limit in LIMITS.items():
            val = event_data.get(field)
            if isinstance(val, str) and len(val) > limit:
                self.logger.debug(
                    f"Truncating {field}: "
                    f"{len(val)} → {limit}"
                )
                event_data[field] = val[:limit]

        # Убираем поля, которых нет в модели
        model_fields = {
            f.name for f in Event._meta.get_fields()
        }
        keys_to_remove = [
            k for k in event_data
            if k not in model_fields and k != 'raw_data'
        ]
        for k in keys_to_remove:
            del event_data[k]

        event, created = Event.objects.update_or_create(
            source=self.source,
            external_id=event_data['external_id'],
            defaults=event_data
        )
        return event, created

    def parse_and_save(self):
        self.logger.info(
            f"Starting: {self.source.name} ({self.source.url})"
        )

        raw_events = self.fetch_events()
        saved = new = errors = skipped = 0

        for raw_event in raw_events:
            try:

                event_data = self.parse_event(raw_event)
                if not event_data or not event_data.get('external_id'):
                    continue
                event_date = event_data.get('event_date')
                if event_date and event_date < timezone.now():
                    self.logger.info(
                        f"Skip past event: {event_data.get('title', '')} ({event_date})"
                    )
                    continue
                country = self._normalize_country(event_data.get('country', ''))
                event_data['country'] = country

                if not country or not self._is_allowed_country(country):
                    skipped += 1
                    continue

                event, created = self.save_event(event_data)
                saved += 1
                if created:
                    new += 1

            except Exception as e:
                errors += 1
                self.logger.error(
                    f"Error parsing event: {e}", exc_info=True
                )

        if skipped:
            self.logger.info(f"Skipped {skipped} (wrong country)")

        result = {
            'total': saved, 'new': new,
            'updated': saved - new, 'errors': errors,
        }
        self.logger.info(
            f"Done: {self.source.name} → "
            f"{new} new, {saved - new} updated, {errors} errors"
        )
        return result