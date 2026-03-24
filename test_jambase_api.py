import requests
import json
import time


def test_jambase_api(api_key, country='US'):
    """Тестируем JamBase API с правильными заголовками"""

    url = "https://www.jambase.com/api/events"
    params = {
        'apikey': api_key,
        'country': country,
        'fromDate': '2026-03-24',
        'toDate': '2026-06-24',
        'perPage': 3
    }

    # Заголовки как у реального браузера
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
        'Accept': 'application/json, text/plain, */*',
        'Accept-Language': 'en-US,en;q=0.9',
        'Accept-Encoding': 'gzip, deflate, br',
        'Connection': 'keep-alive',
        'Referer': 'https://www.jambase.com/',
        'Origin': 'https://www.jambase.com',
        'Sec-Fetch-Dest': 'empty',
        'Sec-Fetch-Mode': 'cors',
        'Sec-Fetch-Site': 'same-origin',
    }

    print(f"\n{'=' * 60}")
    print(f"🔍 Testing JamBase API for {country}")
    print('=' * 60)

    session = requests.Session()

    # Сначала заходим на главную для получения cookies
    try:
        print("🍪 Getting cookies from homepage...")
        session.get('https://www.jambase.com/', headers=headers, timeout=15)
        time.sleep(1)  # Пауза чтобы не спамить
    except:
        pass

    try:
        print(f"📡 Requesting API...")
        response = session.get(url, params=params, headers=headers, timeout=30)

        print(f"Status: {response.status_code}")
        print(f"Response length: {len(response.text)} bytes")

        # Проверяем, не вернули ли нам защиту
        if 'BigScoots' in response.text or 'Safeguarding' in response.text:
            print("✗ BLOCKED by BigScoots WAF")
            return False

        if response.status_code == 200:
            data = response.json()
            events = data.get('Events', [])
            print(f"✓ Found {len(events)} events")

            if events:
                print(f"\n📅 First event:")
                event = events[0]
                print(f"  Title: {event.get('Title')}")
                print(f"  Date: {event.get('Date')}")
                venue = event.get('Venue', {})
                print(f"  Venue: {venue.get('Name')} ({venue.get('City')})")

            return True
        else:
            print(f"✗ HTTP {response.status_code}: {response.text[:200]}")
            return False

    except requests.exceptions.Timeout:
        print("✗ Timeout - API might be slow or blocked")
        return False
    except requests.exceptions.ConnectionError:
        print("✗ Connection error - API might be down")
        return False
    except Exception as e:
        print(f"✗ Exception: {type(e).__name__}: {e}")
        return False


# Замените на ВАШ ключ!
API_KEY = 'b9c381a0-d441-4922-ac75-ccf712126f48'

# Тестируем ТОЛЬКО США (самая вероятная рабочая страна)
test_jambase_api(API_KEY, 'US')

print(f"\n✅ Тест завершён")