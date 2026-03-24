from django.contrib import admin
from .models import Event

@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = [
        'id',
        'title',
        'event_date',
        'venue_name',
        'city',
        'country',
        'source_type',
        'source',
        'is_processed'
    ]
    list_filter = [
        'source_type',
        'country',
        'is_processed',
        'event_date',
        'source'
    ]
    search_fields = [
        'title',
        'venue_name',
        'city',
        'author_name',
        'description',
        'artists'
    ]
    readonly_fields = [
        'raw_data',
        'parsed_at',
        'created_at',
        'id'
    ]
    fieldsets = (
        ('Основная информация', {
            'fields': (
                'id',
                'source',
                'source_type',
                'source_url',
                'external_id'
            )
        }),
        ('Контент', {
            'fields': (
                'title',
                'description',
                'media_files',
                'image_url'
            )
        }),
        ('География', {
            'fields': (
                'country',
                'city',
                'venue_name',
                'venue_address',
                'location',
                'latitude',
                'longitude'
            )
        }),
        ('Дата и время', {
            'fields': (
                'event_date',
                'event_end'
            )
        }),
        ('Билеты', {
            'fields': (
                'ticket_price',
                'ticket_price_min',
                'ticket_price_max',
                'ticket_url',
                'rsvp_url'
            )
        }),
        ('Автор и исполнители', {
            'fields': (
                'author_name',
                'author_contact',
                'artists',
                'genre'
            )
        }),
        ('Системная информация', {
            'fields': (
                'is_processed',
                'raw_data',
                'parsed_at',
                'created_at'
            ),
            'classes': ('collapse',)
        }),
    )