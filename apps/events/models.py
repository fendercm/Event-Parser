from django.db import models
from apps.sources.models import SourcePreset
# Выбор типа источника
SOURCE_TYPE_CHOICES = [
    ('TG', 'ТГ (Telegram)'),
    ('FB', 'ФБ (Facebook)'),
    ('SITE', 'Сайт'),
]

# Список стран
COUNTRY_CHOICES = [
    ('ID', 'Индонезия'),
    ('EG', 'Египет'),
    ('IN', 'Индия'),
    ('TH', 'Таиланд'),
    ('AR', 'Аргентина'),
    ('AM', 'Армения'),
    ('GE', 'Грузия'),
    ('CY', 'Кипр'),
    ('MX', 'Мексика'),
    ('AE', 'ОАЭ'),
    ('US', 'США'),
    ('TR', 'Турция'),
]


class Event(models.Model):
    """Модель события (мероприятия)"""

    # === Основная информация ===
    id = models.BigAutoField(primary_key=True)
    source = models.ForeignKey(
        SourcePreset,
        on_delete=models.CASCADE,
        related_name='events',
        verbose_name='Источник'
    )
    source_type = models.CharField(
        max_length=10,
        choices=SOURCE_TYPE_CHOICES,
        default='SITE',
        verbose_name='Тип источника'
    )
    source_url = models.URLField(
        max_length=500,
        verbose_name='URL поста'
    )

    # === Контент поста ===
    title = models.CharField(
        max_length=255,
        verbose_name='Заголовок поста'
    )
    description = models.TextField(
        blank=True,
        verbose_name='Текстовое описание'
    )

    # === Медиа (фото/видео) ===
    # Храним как JSON: [{"url": "...", "type": "image/video"}]
    media_files = models.JSONField(
        default=list,
        blank=True,
        verbose_name='Фото/Видео (альбом)'
    )

    # === География ===
    country = models.CharField(
        max_length=100,  # <-- Сделали с запасом
        blank=True,
        null=True,  # <-- Позволяем БД хранить пустоту, чтобы не было ошибок
        verbose_name='Страна'
    )
    city = models.CharField(
        max_length=100,
        blank=True,
        verbose_name='Город'
    )
    venue_name = models.CharField(
        max_length=200,
        blank=True,
        verbose_name='Название площадки (клуба)'
    )
    venue_address = models.TextField(
        blank=True,
        verbose_name='Адрес площадки'
    )
    location = models.CharField(
        max_length=255,
        blank=True,
        verbose_name='Локация (гео-метка)'
    )
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        verbose_name='Широта'
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        verbose_name='Долгота'
    )

    # === Дата и время ===
    event_date = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Дата-время начала'
    )
    event_end = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Дата-время завершения'
    )

    # === Билеты ===
    ticket_price = models.CharField(
        max_length=100,
        blank=True,
        verbose_name='Цена билета'
    )
    ticket_price_min = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name='Мин. цена билета'
    )
    ticket_price_max = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name='Макс. цена билета'
    )
    ticket_url = models.URLField(
        max_length=500,
        blank=True,
        verbose_name='Ссылка на билеты'
    )
    rsvp_url = models.URLField(
        max_length=500,
        blank=True,
        verbose_name='Ссылка на внесение в список'
    )

    # === Автор ===
    author_name = models.CharField(
        max_length=200,
        blank=True,
        verbose_name='Автор поста'
    )
    author_contact = models.CharField(
        max_length=255,
        blank=True,
        verbose_name='Контакт автора'
    )

    # === Дополнительно ===
    artists = models.JSONField(
        default=list,
        blank=True,
        verbose_name='Исполнители'
    )
    genre = models.CharField(
        max_length=100,
        blank=True,
        verbose_name='Жанр'
    )
    image_url = models.URLField(
        max_length=500,
        blank=True,
        verbose_name='Основное фото'
    )

    # === Системные поля ===
    external_id = models.CharField(
        max_length=100,
        db_index=True,
        verbose_name='Внешний ID'
    )
    raw_data = models.JSONField(
        default=dict,
        blank=True,
        verbose_name='Исходные данные'
    )
    parsed_at = models.DateTimeField(
        auto_now=True,
        verbose_name='Дата-время парсинга'
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Дата создания'
    )
    is_processed = models.BooleanField(
        default=False,
        verbose_name='Обработано'
    )

    class Meta:
        verbose_name = 'Событие'
        verbose_name_plural = 'События'
        unique_together = ['source', 'external_id']
        ordering = ['-event_date']
        indexes = [
            models.Index(fields=['country', 'city']),
            models.Index(fields=['event_date']),
            models.Index(fields=['source_type']),
        ]

    def __str__(self):
        return f"{self.title} ({self.event_date})"