import logging
import importlib

from django.core.management.base import BaseCommand
from apps.events.models import SourcePreset

logger = logging.getLogger(__name__)

# Маппинг доменов → классы парсеров (fallback, если parser_class не задан в БД)
DOMAIN_PARSER_MAP = {
    'ra.co': 'apps.parser.parsers.ra_parser.RAParser',
    'jambase.com': 'apps.parser.parsers.jambase_parser.JamBaseParser',
    'concerts50.com': 'apps.parser.parsers.concerts50_parser.Concerts50Parser',
    'cairospots.com': 'apps.parser.parsers.cairospots_parser.CairoSpotsParser',
    'eventbrite': 'apps.parser.parsers.eventbrite_parser.EventbriteParser',
    'eventix.am': 'apps.parser.parsers.eventix_parser.EventixParser',
    'bugece.co': 'apps.parser.parsers.bugece_parser.BugeceParser',
    'uoblive.asia': 'apps.parser.parsers.uoblive_parser.UOBLiveParser',
    'livenationtero.co.th': 'apps.parser.parsers.livenationtero_parser.LiveNationTeroParser',
    'indiaeve.com': 'apps.parser.parsers.indiaeve_parser.IndiaEveParser',
    'facebook.com': 'apps.parser.parsers.facebook_parser.FacebookParser',
    't.me': 'apps.parser.parsers.telegram_parser.TelegramParser',
}


def get_parser_class_by_path(class_path):
    """Динамический импорт класса парсера по полному пути"""
    try:
        module_path, class_name = class_path.rsplit('.', 1)
        module = importlib.import_module(module_path)
        return getattr(module, class_name)
    except (ImportError, AttributeError, ValueError) as e:
        logger.error(f"Cannot import parser class '{class_path}': {e}")
        return None


def get_parser_for_source(source):
    """
    Определяет класс парсера для источника.
    Приоритет: source.parser_class → маппинг по домену URL
    """
    # 1. Если в БД указан parser_class — используем его
    if source.parser_class:
        parser_cls = get_parser_class_by_path(source.parser_class)
        if parser_cls:
            return parser_cls

    # 2. Fallback: определяем по домену URL
    url = source.url.lower()
    for domain, class_path in DOMAIN_PARSER_MAP.items():
        if domain in url:
            return get_parser_class_by_path(class_path)

    return None


class Command(BaseCommand):
    help = "Запуск парсеров событий для всех активных источников"

    def add_arguments(self, parser):
        parser.add_argument(
            '--source',
            type=str,
            default=None,
            help='Фильтр по домену (ra.co, allevents.in, jambase.com)'
        )
        parser.add_argument(
            '--source-id',
            type=int,
            default=None,
            help='ID конкретного источника'
        )
        parser.add_argument(
            '--source-type',
            type=str,
            default=None,
            help='Фильтр по source_type (SITE, TELEGRAM, FACEBOOK)'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Только показать какие источники будут обработаны'
        )

    def handle(self, *args, **options):
        # Получаем активные источники
        sources = SourcePreset.objects.filter(is_active=True)

        # Фильтр по source_type (если указан)
        if options['source_type']:
            sources = sources.filter(source_type=options['source_type'])
        else:
            # По умолчанию берём только SITE (для парсеров сайтов)
            sources = sources.filter(source_type='SITE')

        # Фильтр по домену в URL
        if options['source']:
            sources = sources.filter(url__contains=options['source'])

        # Фильтр по ID
        if options['source_id']:
            sources = sources.filter(id=options['source_id'])

        self.stdout.write(
            f"\nFound {sources.count()} active sources\n"
        )

        if options['dry_run']:
            for source in sources:
                parser_cls = get_parser_for_source(source)
                parser_name = parser_cls.__name__ if parser_cls else 'NO PARSER'
                status = "✓" if parser_cls else "✗"
                self.stdout.write(
                    f"  {status} [{source.id}] {source.name}\n"
                    f"    URL: {source.url}\n"
                    f"    Type: {source.source_type}\n"
                    f"    Parser: {parser_name}\n"
                    f"    Countries: {source.countries}\n"
                )
            return

        total_results = {
            'sources': 0,
            'new': 0,
            'updated': 0,
            'errors': 0,
        }

        for source in sources:
            parser_cls = get_parser_for_source(source)

            if not parser_cls:
                self.stdout.write(
                    self.style.WARNING(
                        f"⚠ No parser for: {source.name} ({source.url})"
                    )
                )
                continue

            self.stdout.write(
                f"\n▶ {parser_cls.__name__}: {source.name}"
            )
            self.stdout.write(
                f"  URL: {source.url}"
            )

            try:
                parser = parser_cls(source=source)
                result = parser.parse_and_save()

                total_results['sources'] += 1
                total_results['new'] += result.get('new', 0)
                total_results['updated'] += result.get('updated', 0)
                total_results['errors'] += result.get('errors', 0)

                self.stdout.write(
                    self.style.SUCCESS(
                        f"  ✓ {result['new']} new, "
                        f"{result['updated']} updated, "
                        f"{result['errors']} errors"
                    )
                )

            except Exception as e:
                total_results['errors'] += 1
                self.stdout.write(
                    self.style.ERROR(f"  ✗ FAILED: {e}")
                )
                logger.exception(
                    f"Parser failed for source {source.name}"
                )

        # Итоги
        self.stdout.write("\n" + "=" * 50)
        self.stdout.write(
            self.style.SUCCESS(
                f"DONE: {total_results['sources']} sources, "
                f"{total_results['new']} new events, "
                f"{total_results['updated']} updated, "
                f"{total_results['errors']} errors"
            )
        )