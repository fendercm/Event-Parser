from django.contrib import admin
from .models import SourcePreset


@admin.register(SourcePreset)
class SourcePresetAdmin(admin.ModelAdmin):
    list_display = [
        'name', 'source_type', 'url',
        'is_active', 'updated_at'
    ]
    list_filter = ['source_type', 'is_active']
    search_fields = ['name', 'url']

    fieldsets = (
        ('Основное', {
            'fields': (
                'name', 'source_type', 'url',
                'is_active', 'parser_class',
                'countries', 'update_schedule',
            )
        }),
        ('API', {
            'fields': ('api_endpoint', 'api_key'),
            'classes': ('collapse',),
        }),
        ('Telegram аккаунт', {
            'fields': (
                'tg_api_id', 'tg_api_hash',
                'tg_phone', 'tg_session_name',
            ),
            'classes': ('collapse',),
        }),
        ('Facebook аккаунт', {
            'fields': (
                'fb_email', 'fb_password', 'fb_cookies',
            ),
            'classes': ('collapse',),
        }),
    )