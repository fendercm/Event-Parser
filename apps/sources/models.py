from django.db import models

SOURCE_TYPE_CHOICES = [
    ('TG', 'ТГ (Telegram)'),
    ('FB', 'ФБ (Facebook)'),
    ('SITE', 'Сайт'),
]


class SourcePreset(models.Model):
    """Пресет настроек для каждого источника"""

    name = models.CharField(
        max_length=100,
        unique=True,
        verbose_name='Название'
    )
    source_type = models.CharField(
        max_length=10,
        choices=SOURCE_TYPE_CHOICES,
        default='SITE',
        verbose_name='Тип источника'
    )
    url = models.URLField(
        max_length=500,
        verbose_name='URL источника'
    )
    api_endpoint = models.URLField(
        max_length=500,
        blank=True,
        verbose_name='API Endpoint'
    )
    api_key = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name='API ключ'
    )
    countries = models.JSONField(
        default=list,
        blank=True,
        verbose_name='Страны для парсинга'
    )
    update_schedule = models.CharField(
        max_length=50,
        default='0 */6 * * *',
        verbose_name='Расписание (cron)'
    )
    parser_class = models.CharField(
        max_length=100,
        blank=True,
        verbose_name='Класс парсера'
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name='Активен'
    )

    # === Telegram (юзер-бот) ===
    tg_api_id = models.CharField(
        max_length=50,
        blank=True,
        verbose_name='Telegram API ID'
    )
    tg_api_hash = models.CharField(
        max_length=100,
        blank=True,
        verbose_name='Telegram API Hash'
    )
    tg_session_name = models.CharField(
        max_length=100,
        blank=True,
        verbose_name='Telegram сессия (имя файла)'
    )
    tg_phone = models.CharField(
        max_length=20,
        blank=True,
        verbose_name='Telegram номер телефона'
    )

    # === Facebook ===
    fb_email = models.CharField(
        max_length=255,
        blank=True,
        verbose_name='Facebook Email'
    )
    fb_password = models.CharField(
        max_length=255,
        blank=True,
        verbose_name='Facebook пароль'
    )
    fb_cookies = models.TextField(
        blank=True,
        verbose_name='Facebook cookies (JSON)'
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Дата создания'
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name='Дата обновления'
    )

    class Meta:
        verbose_name = 'Источник'
        verbose_name_plural = 'Источники'

    def __str__(self):
        return f"{self.name} ({self.get_source_type_display()})"