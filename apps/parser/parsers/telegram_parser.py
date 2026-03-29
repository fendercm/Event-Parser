import hashlib
import re
import os
from django.utils import timezone
from apps.parser.base import BaseParser


class TelegramParser(BaseParser):
    """
    Парсер Telegram каналов через Telethon (юзер-бот).
    api_id, api_hash, phone — берутся из SourcePreset.
    """

    def __init__(self, source):
        super().__init__(source)
        self.channel_url = source.url.rstrip('/')
        self.channel_username = self._get_username()

        # Данные аккаунта из БД
        self.api_id = int(
            getattr(source, 'tg_api_id', '') or
            os.getenv('TELEGRAM_API_ID', '0')
        )
        self.api_hash = (
            getattr(source, 'tg_api_hash', '') or
            os.getenv('TELEGRAM_API_HASH', '')
        )
        self.phone = (
            getattr(source, 'tg_phone', '') or
            os.getenv('TELEGRAM_PHONE', '')
        )
        self.session_name = (
            getattr(source, 'tg_session_name', '') or
            'telegram_session'
        )

        self.limit = 50  # последних сообщений

    def _get_username(self):
        """Извлекаем username из URL"""
        # https://t.me/bali_for_parties → bali_for_parties
        url = self.channel_url
        if 't.me/' in url:
            return url.split('t.me/')[-1].split('/')[0]
        return url

    # ===== Извлечение данных =====

    def _extract_date(self, text):
        """Ищем дату в тексте сообщения"""
        patterns = [
            # Friday, April 3rd
            r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|'
            r'Saturday|Sunday),?\s+'
            r'((?:January|February|March|April|May|June|'
            r'July|August|September|October|November|'
            r'December)\s+\d{1,2}(?:st|nd|rd|th)?'
            r'(?:\s*,?\s*\d{4})?)',

            # 25 January 2025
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

            # 25.01.2025 / 25/01/2025
            r'(\d{1,2})[./](\d{1,2})[./](\d{4})',
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    from dateutil import parser as dateparser
                    dt = dateparser.parse(
                        match.group(0),
                        dayfirst=True,
                        fuzzy=True
                    )
                    if dt:
                        if dt.tzinfo is None:
                            return timezone.make_aware(dt)
                        return dt
                except Exception:
                    continue
        return None

    def _extract_venue(self, text):
        """Ищем площадку"""
        patterns = [
            r'📍\s*(.+)',
            r'🏠\s*(.+)',
            r'(?:venue|location|place|at)[:\s]+(.+)',
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1).strip()[:200]
        return ''

    def _extract_price(self, text):
        """Ищем цену"""
        patterns = [
            r'(?:price|ticket|entry|вход|билет)'
            r'[:\s]*[\$€£]?\s*(\d+)',
            r'[\$€£]\s*(\d+)',
            r'(\d+)\s*(?:USD|EUR|GBP|TRY|AED|THB|IDR|ARS|GEL|AMD)',
            r'(?:free|бесплатно|free entry)',
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(0).strip()[:100]
        return ''

    def _extract_image_url(self, message):
        """Получаем ссылку на пост (изображения через Telethon отдельно)"""
        return (
            f"https://t.me/{self.channel_username}"
            f"/{message.id}"
        )

    def _is_event_message(self, text):
        """Проверяем что сообщение про событие"""
        keywords = [
            'concert', 'event', 'festival', 'party',
            'show', 'live', 'performance', 'dj', 'gig',
            'tickets', 'doors open', 'lineup',
            'концерт', 'вечеринка', 'фестиваль',
            'мероприятие', 'билеты', 'вход',
            'friday', 'saturday', 'sunday',
            '📅', '🎵', '🎶', '🎤', '🎸', '🎹',
            '🎟', '🎫', '📍',
        ]
        text_lower = text.lower()
        return any(kw in text_lower for kw in keywords)

    # ===== Основные методы =====

    def fetch_events(self) -> list:
        """Получаем сообщения из канала"""
        from telethon.sync import TelegramClient

        if not self.api_id or not self.api_hash:
            self.logger.error(
                "No Telegram API credentials. "
                "Set tg_api_id and tg_api_hash in SourcePreset"
            )
            return []

        messages = []

        try:
            with TelegramClient(
                self.session_name,
                self.api_id,
                self.api_hash
            ) as client:
                self.logger.info(
                    f"TG: reading @{self.channel_username}"
                )

                for message in client.iter_messages(
                    self.channel_username,
                    limit=self.limit
                ):
                    # Берём только текстовые сообщения
                    if message.text and len(message.text) > 20:
                        messages.append(message)

        except Exception as e:
            self.logger.error(
                f"TG fetch error @{self.channel_username}: {e}"
            )
            return []

        # Фильтруем только события
        event_messages = [
            m for m in messages
            if self._is_event_message(m.text)
        ]

        self.logger.info(
            f"TG @{self.channel_username}: "
            f"{len(messages)} messages, "
            f"{len(event_messages)} events"
        )
        return event_messages

    def parse_event(self, raw_data) -> dict:
        message = raw_data
        text = message.text or ''

        # Заголовок — первая строка
        lines = [
            l.strip() for l in text.split('\n')
            if l.strip() and len(l.strip()) > 3
        ]
        title = lines[0][:255] if lines else text[:255]

        # Дата
        event_date = self._extract_date(text)
        if not event_date:
            # Если нет даты в тексте — берём дату публикации
            event_date = message.date
            if event_date and event_date.tzinfo is None:
                event_date = timezone.make_aware(event_date)

        # Площадка и цена
        venue = self._extract_venue(text)
        price = self._extract_price(text)

        # Страна из настроек источника
        countries = self._get_countries()
        country = countries[0] if countries else ''

        # Уникальный ID
        external_id = hashlib.md5(
            f"{self.channel_username}_{message.id}".encode()
        ).hexdigest()[:100]

        return {
            'external_id': f"tg_{external_id}",
            'source_type': 'TG',
            'source_url': (
                f"https://t.me/{self.channel_username}"
                f"/{message.id}"
            ),
            'title': title,
            'description': text[:5000],
            'media_files': [],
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
            'ticket_url': '',
            'rsvp_url': '',
            'author_name': self.channel_username,
            'author_contact': (
                f"https://t.me/{self.channel_username}"
            ),
            'artists': [],
            'genre': '',
            'image_url': self._extract_image_url(message),
            'raw_data': {
                'message_id': message.id,
                'channel': self.channel_username,
                'date': str(message.date),
                'text': text,
            },
            'is_processed': True,
        }