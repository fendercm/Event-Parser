import requests
import json


def test_ra_variations(area_id, event_type, desc=''):
    """Тестируем разные варианты areaId"""

    query = """
    query GetEvents($areaId: ID, $type: EventQueryType!) {
      events(areaId: $areaId, type: $type) {
        id
        title
        date
        venue {
          name
          address
        }
        lineup
      }
    }
    """

    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'Origin': 'https://ra.co',
        'Referer': 'https://ra.co/events'
    }

    variables = {'type': event_type}

    # areaId может быть null, строкой, или числом
    if area_id is not None:
        variables['areaId'] = area_id

    try:
        response = requests.post(
            'https://ra.co/graphql',
            json={'query': query, 'variables': variables},
            headers=headers,
            timeout=30
        )

        if response.status_code == 200:
            data = response.json()

            if 'errors' not in data:
                events = data.get('data', {}).get('events', [])
                return {'success': True, 'count': len(events), 'sample': events[0] if events else None}
            else:
                err = data['errors'][0].get('message', '')
                return {'success': False, 'error': err[:150]}

        return {'success': False, 'error': f'HTTP {response.status_code}'}

    except Exception as e:
        return {'success': False, 'error': str(e)}


# Все значения enum
all_types = ['PICKS', 'TODAY', 'LATEST', 'POPULAR', 'ARCHIVE', 'PREVIOUS', 'FIRST']

# Разные варианты areaId
area_variants = [
    (None, 'NULL areaId'),
    ('', 'Empty string'),
    ('bali', 'String: bali'),
    ('tbilisi', 'String: tbilisi'),
    ('dubai', 'String: dubai'),
    (1, 'Numeric: 1'),
    (2, 'Numeric: 2'),
    (100, 'Numeric: 100'),
]

print("🚀 Testing RA.co GraphQL API (v16 - NULL and Numeric areaId)...")
print("=" * 70)

working_config = None

# Тестируем все комбинации
for area_id, area_desc in area_variants:
    if working_config:
        break

    print(f"\n📍 Testing: {area_desc}")
    print("-" * 70)

    for event_type in all_types:
        result = test_ra_variations(area_id, event_type)

        if result.get('success'):
            count = result.get('count', 0)
            print(f"  ✅ {event_type}: РАБОТАЕТ! ({count} events)")

            if count > 0:
                working_config = {
                    'areaId': area_id,
                    'areaId_desc': area_desc,
                    'type': event_type,
                    'count': count,
                    'sample_event': result.get('sample')
                }

                with open('ra_working_config.json', 'w', encoding='utf-8') as f:
                    json.dump(working_config, f, indent=2, ensure_ascii=False)

                print(f"\n🎉 НАШЛИ РАБОЧУЮ КОМБИНАЦИЮ!")
                print(f"💾 Сохранено в ra_working_config.json")

                print(f"\n📋 Sample event:")
                print(json.dumps(result.get('sample', {}), indent=2, ensure_ascii=False)[:800])

                break
        else:
            # Тихо пропускаем ошибки
            pass

    if not working_config:
        print(f"  ❌ Ни одно значение не сработало")

# Итог
print(f"\n{'=' * 70}")
print("📊 ИТОГИ:")
print('=' * 70)

if working_config:
    print(f"✅ РАБОЧАЯ КОНФИГУРАЦИЯ:")
    print(f"   areaId: {working_config['areaId']} ({working_config['areaId_desc']})")
    print(f"   type: {working_config['type']}")
    print(f"   events: {working_config['count']}")
    print(f"\n🎉 МОЖЕМ ОБНОВЛЯТЬ ПАРСЕР!")
else:
    print("❌ Ни одна комбинация не сработала")
    print("\n💡 Возможно RA.co изменил API или требует авторизацию...")
    print("\n Альтернатива: Парсить HTML напрямую (без GraphQL)")