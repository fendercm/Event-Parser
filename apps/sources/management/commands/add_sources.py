from django.core.management.base import BaseCommand
from apps.sources.models import SourcePreset


class Command(BaseCommand):
    help = 'Добавляет источники из таблицы'

    def handle(self, *args, **options):
        sources = [
            # ==================== ИНДОНЕЗИЯ ====================
            {'name': 'TG - Bali For Parties', 'source_type': 'TG', 'url': 'https://t.me/bali_for_parties',
             'countries': ['ID']},
            {'name': 'TG - Bali Event N1', 'source_type': 'TG', 'url': 'https://t.me/bali_event_N1',
             'countries': ['ID']},
            {'name': 'FB - Bali Events', 'source_type': 'FB', 'url': 'https://www.facebook.com/groups/balievents/',
             'countries': ['ID']},
            {'name': 'FB - Bali Events 2', 'source_type': 'FB',
             'url': 'https://www.facebook.com/groups/515875978477688/', 'countries': ['ID']},
            {'name': 'FB - Bali Events 3', 'source_type': 'FB',
             'url': 'https://www.facebook.com/groups/1643237199279267/', 'countries': ['ID']},
            {'name': 'SITE - Concerts50 Indonesia', 'source_type': 'SITE', 'url': 'https://concerts50.com/indonesia',
             'countries': ['ID']},
            {'name': 'SITE - RA.co Bali', 'source_type': 'SITE', 'url': 'https://ra.co/events/id/bali',
             'api_endpoint': 'https://ra.co/graphql', 'countries': ['ID'], 'parser_class': 'RAParser'},
            {'name': 'SITE - JamBase Indonesia', 'source_type': 'SITE', 'url': 'https://www.jambase.com/concerts/id',
             'countries': ['ID'], 'parser_class': 'JamBaseParser'},

            # ==================== ЕГИПЕТ ====================
            {'name': 'FB - Cairo Nights Out', 'source_type': 'FB', 'url': 'https://www.facebook.com/cairo_nightsout/',
             'countries': ['EG']},
            {'name': 'FB - Cairo Jazz Club', 'source_type': 'FB', 'url': 'https://www.facebook.com/cairojazzclub610/',
             'countries': ['EG']},
            {'name': 'FB - El Sawy Culture Wheel', 'source_type': 'FB',
             'url': 'https://www.facebook.com/ElsawyCulturewheel/', 'countries': ['EG']},
            {'name': 'FB - Room Art Space', 'source_type': 'FB', 'url': 'https://www.facebook.com/roomomartspace/',
             'countries': ['EG']},
            {'name': 'SITE - Me-Ticket Egypt', 'source_type': 'SITE', 'url': 'https://me-ticket.com/catalog/egypt',
             'countries': ['EG']},
            {'name': 'SITE - Cairo Spots', 'source_type': 'SITE', 'url': 'https://www.cairospots.com',
             'countries': ['EG']},
            {'name': 'SITE - AllEvents Cairo', 'source_type': 'SITE', 'url': 'https://allevents.in/cairo/parties',
             'countries': ['EG'], 'parser_class': 'AllEventsParser'},

            # ==================== ИНДИЯ ====================
            {'name': 'TG - Afisha Goa', 'source_type': 'TG', 'url': 'https://t.me/afishagoa', 'countries': ['IN']},
            {'name': 'FB - Alive In Dialn Concert', 'source_type': 'FB',
             'url': 'https://www.facebook.com/AliveInDialnConcert/', 'countries': ['IN']},
            {'name': 'SITE - BookMyShow', 'source_type': 'SITE', 'url': 'https://in.bookmyshow.com/explore/music-shows',
             'countries': ['IN']},
            {'name': 'SITE - AllEvents Goa', 'source_type': 'SITE', 'url': 'https://allevents.in/goa/all',
             'countries': ['IN'], 'parser_class': 'AllEventsParser'},
            {'name': 'SITE - India Eve', 'source_type': 'SITE', 'url': 'https://www.indiaeve.com/events/Music',
             'countries': ['IN']},

            # ==================== ТАИЛАНД ====================
            {'name': 'TG - Phuket Events', 'source_type': 'TG', 'url': 'https://t.me/phuket_events',
             'countries': ['TH']},
            {'name': 'TG - Phangan Party', 'source_type': 'TG', 'url': 'https://t.me/phanganparty',
             'countries': ['TH']},
            {'name': 'FB - Thailand Events', 'source_type': 'FB',
             'url': 'https://www.facebook.com/groups/1521156738139359', 'countries': ['TH']},
            {'name': 'FB - Republic Pattaya', 'source_type': 'FB', 'url': 'https://www.facebook.com/RepublicPattaya/',
             'countries': ['TH']},
            {'name': 'SITE - Live Nation Thailand', 'source_type': 'SITE',
             'url': 'https://www.livenationtero.co.th/en/event/allevents', 'countries': ['TH']},
            {'name': 'SITE - UOB Live Asia', 'source_type': 'SITE', 'url': 'https://www.uoblive.asia/whats-on',
             'countries': ['TH']},

            # ==================== АРГЕНТИНА ====================
            {'name': 'TG - Tickekar', 'source_type': 'TG', 'url': 'https://t.me/tickekar', 'countries': ['AR']},
            {'name': 'TG - Fiestas Electronicas', 'source_type': 'TG', 'url': 'https://t.me/fiestaselectronicas',
             'countries': ['AR']},
            {'name': 'FB - Argentina Events', 'source_type': 'FB',
             'url': 'https://www.facebook.com/groups/1643541269249159/', 'countries': ['AR']},
            {'name': 'SITE - Eventbrite Argentina', 'source_type': 'SITE',
             'url': 'https://www.eventbrite.es/d/argentina/music/', 'countries': ['AR']},

            # ==================== АРМЕНИЯ ====================
            {'name': 'TG - Erevan Us', 'source_type': 'TG', 'url': 'https://t.me/erevanus', 'countries': ['AM']},
            {'name': 'TG - Events Yerevan', 'source_type': 'TG', 'url': 'https://t.me/eventsyerevan',
             'countries': ['AM']},
            {'name': 'TG - Yerevan Nevents', 'source_type': 'TG', 'url': 'https://t.me/yerevannevents',
             'countries': ['AM']},
            {'name': 'TG - Fun Evn', 'source_type': 'TG', 'url': 'https://t.me/funevn', 'countries': ['AM']},
            {'name': 'FB - Club 12 Erevan', 'source_type': 'FB', 'url': 'https://www.facebook.com/Club12.Erevan/',
             'countries': ['AM']},
            {'name': 'FB - Yerevan Events', 'source_type': 'FB', 'url': 'https://www.facebook.com/groups/yerevanevents',
             'countries': ['AM']},
            {'name': 'SITE - AllEvents Yerevan', 'source_type': 'SITE', 'url': 'https://allevents.in/yerevan/music',
             'countries': ['AM'], 'parser_class': 'AllEventsParser'},
            {'name': 'SITE - Eventix', 'source_type': 'SITE', 'url': 'https://eventix.am/', 'countries': ['AM']},

            # ==================== ГРУЗИЯ ====================
            {'name': 'TG - Georgia Afisha', 'source_type': 'TG', 'url': 'https://t.me/georgiaafisha',
             'countries': ['GE']},
            {'name': 'TG - Tbilisi Dance', 'source_type': 'TG', 'url': 'https://t.me/TbilisiDance',
             'countries': ['GE']},
            {'name': 'TG - Batumi Events', 'source_type': 'TG', 'url': 'https://t.me/batumi_events',
             'countries': ['GE']},
            {'name': 'FB - Khidi Club', 'source_type': 'FB', 'url': 'https://www.facebook.com/khidiclub',
             'countries': ['GE']},
            {'name': 'FB - Junkyard Tbilisi', 'source_type': 'FB', 'url': 'https://www.facebook.com/junkyardtbilisi',
             'countries': ['GE']},
            {'name': 'FB - Deda Enabar', 'source_type': 'FB', 'url': 'https://www.facebook.com/dedaenabar',
             'countries': ['GE']},
            {'name': 'SITE - RA.co Tbilisi', 'source_type': 'SITE', 'url': 'https://ra.co/events/ge/tbilisi',
             'countries': ['GE'], 'parser_class': 'RAParser'},
            {'name': 'SITE - TKT.ge', 'source_type': 'SITE', 'url': 'https://tkt.ge/', 'countries': ['GE']},

            # ==================== КИПР ====================
            {'name': 'TG - Cyprus Journal Music', 'source_type': 'TG', 'url': 'https://t.me/cyprusjournalmusic',
             'countries': ['CY']},
            {'name': 'TG - Live Music Hall', 'source_type': 'TG', 'url': 'https://t.me/livemusichall',
             'countries': ['CY']},
            {'name': 'FB - Guaba Beach Bar', 'source_type': 'FB', 'url': 'https://www.facebook.com/guababeachbar',
             'countries': ['CY']},
            {'name': 'SITE - RA.co Cyprus', 'source_type': 'SITE', 'url': 'https://ra.co/events/cy/all',
             'countries': ['CY'], 'parser_class': 'RAParser'},

            # ==================== МЕКСИКА ====================
            {'name': 'FB - Mexico Events', 'source_type': 'FB',
             'url': 'https://www.facebook.com/groups/559090341249388', 'countries': ['MX']},
            {'name': 'SITE - RA.co Mexico', 'source_type': 'SITE', 'url': 'https://ra.co/events/mx/mexicocity',
             'countries': ['MX'], 'parser_class': 'RAParser'},
            {'name': 'SITE - JamBase Mexico', 'source_type': 'SITE', 'url': 'https://www.jambase.com/festivals/mx',
             'countries': ['MX'], 'parser_class': 'JamBaseParser'},

            # ==================== ОАЭ ====================
            {'name': 'TG - Dubai Afisha', 'source_type': 'TG', 'url': 'https://t.me/dubai_afisha', 'countries': ['AE']},
            {'name': 'TG - Dubai Actions', 'source_type': 'TG', 'url': 'https://t.me/dubaiactions',
             'countries': ['AE']},
            {'name': 'TG - Afisha Dubai', 'source_type': 'TG', 'url': 'https://t.me/AfisaDubai', 'countries': ['AE']},
            {'name': 'FB - Istanbul Events', 'source_type': 'FB',
             'url': 'https://www.facebook.com/groups/503886346472545/', 'countries': ['AE']},
            {'name': 'SITE - AllEvents Dubai', 'source_type': 'SITE', 'url': 'https://allevents.in/dubai/music',
             'countries': ['AE'], 'parser_class': 'AllEventsParser'},
            {'name': 'SITE - RA.co Dubai', 'source_type': 'SITE', 'url': 'https://ra.co/events/ae/dubai',
             'countries': ['AE'], 'parser_class': 'RAParser'},
            {'name': 'SITE - Time Out Dubai', 'source_type': 'SITE',
             'url': 'https://www.timeoutdubai.com/music-nightlife', 'countries': ['AE']},

            # ==================== США ====================
            {'name': 'TG - Afisha Los Angeles', 'source_type': 'TG', 'url': 'https://t.me/afisha_in_losangeles',
             'countries': ['US']},
            {'name': 'FB - USA Events 1', 'source_type': 'FB',
             'url': 'https://www.facebook.com/groups/503886346472545/', 'countries': ['US']},
            {'name': 'FB - USA Events 2', 'source_type': 'FB',
             'url': 'https://www.facebook.com/groups/2765217320161321/', 'countries': ['US']},
            {'name': 'SITE - JamBase USA', 'source_type': 'SITE', 'url': 'https://www.jambase.com/concerts/',
             'countries': ['US'], 'parser_class': 'JamBaseParser'},

            # ==================== ТУРЦИЯ ====================
            {'name': 'TG - Afisha Fethiye', 'source_type': 'TG', 'url': 'https://t.me/afisha_fethiye',
             'countries': ['TR']},
            {'name': 'FB - Salon IKSV', 'source_type': 'FB', 'url': 'https://www.facebook.com/SalonIKSV',
             'countries': ['TR']},
            {'name': 'SITE - RA.co Istanbul', 'source_type': 'SITE', 'url': 'https://ra.co/events/tr/istanbul',
             'countries': ['TR'], 'parser_class': 'RAParser'},
            {'name': 'SITE - Bugece', 'source_type': 'SITE', 'url': 'https://bugece.co/', 'countries': ['TR']},
        ]

        created = 0
        updated = 0

        for data in sources:
            obj, is_created = SourcePreset.objects.update_or_create(
                name=data['name'],
                defaults=data
            )
            if is_created:
                created += 1
            else:
                updated += 1

        self.stdout.write(self.style.SUCCESS(f'✓ Создано: {created}'))
        self.stdout.write(self.style.SUCCESS(f'✓ Обновлено: {updated}'))
        self.stdout.write(self.style.SUCCESS(f'✓ Всего: {SourcePreset.objects.count()}'))