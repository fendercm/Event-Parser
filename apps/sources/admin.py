from django.contrib import admin
from .models import SourcePreset

@admin.register(SourcePreset)
class SourcePresetAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'is_active', 'updated_at']
    list_filter = ['is_active']
    search_fields = ['name', 'api_endpoint']
    readonly_fields = ['created_at', 'updated_at']