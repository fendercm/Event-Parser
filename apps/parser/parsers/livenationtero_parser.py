import json
import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from django.utils import timezone

from apps.parser.base import BaseParser


class LiveNationTeroParser(BaseParser):
    BASE_URL = "https://www.livenationtero.co.th"

    def fetch_events(self):
        result = self._fetch_with_playwright(
            self.source.url,
            wait_selector='a[href*="/en/event/"]',
            wait_time=5
        )

        if not result.get("success"):
            self.logger.warning(
                f"LiveNation Playwright failed: {result.get('error')}"
            )
            return []

        html = result.get("html", "")
        self.logger.info(f"LiveNation listing HTML len: {len(html)}")

        soup = BeautifulSoup(html, "html.parser")

        links = []
        seen = set()

        for a in soup.find_all("a", href=True):
            href = (a.get("href") or "").strip()
            if not href:
                continue

            if "/en/event/" not in href:
                continue
            if href.endswith("/allevents") or "allevents" in href:
                continue

            full_url = urljoin(self.BASE_URL, href)

            # на listing page бывают ссылки вида ".../event/slug"
            # и иногда обрезанные / повторяющиеся, поэтому фильтр простой
            if full_url not in seen:
                seen.add(full_url)
                links.append(full_url)

        self.logger.info(f"LiveNation: found {len(links)} event links")
        return links

    def parse_event(self, raw_data):
        detail_url = raw_data if isinstance(raw_data, str) else raw_data.get("url", "")
        if not detail_url:
            return {}

        resp = self._request_with_retry(
            "GET",
            detail_url,
            timeout=60,
            headers={
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": self.source.url,
            }
        )
        if not resp or resp.status_code != 200:
            self.logger.warning(
                f"LiveNation detail fetch failed: {detail_url} "
                f"status={getattr(resp, 'status_code', None)}"
            )
            return {}

        html = resp.text
        soup = BeautifulSoup(html, "html.parser")

        # 1) Пытаемся сначала вытащить JSON-LD
        ld_event = self._extract_jsonld_event(soup)

        if ld_event:
            event_data = self._parse_from_jsonld(ld_event, detail_url)
            if event_data.get("title") and event_data.get("event_date"):
                return event_data

        # 2) Fallback на HTML
        return self._parse_from_html(soup, html, detail_url)

    # =========================================================
    # JSON-LD
    # =========================================================

    def _extract_jsonld_event(self, soup):
        for script in soup.find_all("script", type="application/ld+json"):
            raw = (script.string or script.get_text() or "").strip()
            if not raw:
                continue

            try:
                data = json.loads(raw)
            except Exception:
                continue

            found = self._find_event_in_jsonld(data)
            if found:
                return found

        return None

    def _find_event_in_jsonld(self, data):
        if isinstance(data, dict):
            if data.get("@type") in ("Event", "MusicEvent"):
                return data

            graph = data.get("@graph")
            if isinstance(graph, list):
                for item in graph:
                    if isinstance(item, dict) and item.get("@type") in ("Event", "MusicEvent"):
                        return item

        elif isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and item.get("@type") in ("Event", "MusicEvent"):
                    return item

        return None

    def _parse_from_jsonld(self, raw, detail_url):
        location = raw.get("location") or {}
        address = location.get("address") or {}
        offers = raw.get("offers") or {}
        performers = raw.get("performer") or []

        if isinstance(address, str):
            address = {"streetAddress": address}
        if isinstance(offers, list):
            offers = offers[0] if offers else {}

        artists = self._extract_artists(performers)

        image = raw.get("image") or ""
        if isinstance(image, list):
            image = image[0] if image else ""

        country = (
            address.get("addressCountry")
            or "TH"
        )

        city = (
            address.get("addressLocality")
            or self._guess_city_from_text(raw.get("name", ""))
            or ""
        )

        venue_name = location.get("name") or ""
        venue_address = address.get("streetAddress") or ""

        genre = ""
        if isinstance(raw.get("genre"), list):
            genre = ", ".join([g for g in raw.get("genre") if isinstance(g, str)])
        elif isinstance(raw.get("genre"), str):
            genre = raw.get("genre")

        ticket_url = ""
        if isinstance(offers, dict):
            ticket_url = offers.get("url") or ""

        return {
            "external_id": f"lnt_{self._slug_from_url(detail_url)}",
            "source_type": "SITE",
            "source_url": detail_url,
            "title": raw.get("name") or "",
            "description": raw.get("description") or "",
            "media_files": [],
            "country": country,
            "city": city,
            "venue_name": venue_name,
            "venue_address": venue_address,
            "location": "",
            "latitude": self._safe_decimal(self._nested_get(location, "geo", "latitude")),
            "longitude": self._safe_decimal(self._nested_get(location, "geo", "longitude")),
            "event_date": self._parse_date(raw.get("startDate")),
            "event_end": self._parse_date(raw.get("endDate")),
            "ticket_price": "",
            "ticket_price_min": self._safe_price(
                offers.get("price") if isinstance(offers, dict) else None
            ),
            "ticket_price_max": None,
            "ticket_url": ticket_url,
            "rsvp_url": "",
            "author_name": "",
            "author_contact": "",
            "artists": artists,
            "genre": genre[:100],
            "image_url": image or "",
            "raw_data": raw,
            "is_processed": True,
        }

    # =========================================================
    # HTML fallback
    # =========================================================

    def _parse_from_html(self, soup, html, detail_url):
        title = self._extract_title(soup)
        event_date, event_end = self._extract_dates(soup, html)
        venue_name = self._extract_venue_name(soup, html)
        city = self._extract_city(soup, html)
        ticket_url = self._extract_ticket_url(soup, detail_url)
        image_url = self._extract_image(soup)
        description = self._extract_description(soup)
        artists = self._extract_artists_from_title(title)

        return {
            "external_id": f"lnt_{self._slug_from_url(detail_url)}",
            "source_type": "SITE",
            "source_url": detail_url,
            "title": title,
            "description": description,
            "media_files": [],
            "country": "TH",
            "city": city,
            "venue_name": venue_name,
            "venue_address": "",
            "location": "",
            "latitude": None,
            "longitude": None,
            "event_date": event_date,
            "event_end": event_end,
            "ticket_price": "",
            "ticket_price_min": None,
            "ticket_price_max": None,
            "ticket_url": ticket_url,
            "rsvp_url": "",
            "author_name": "",
            "author_contact": "",
            "artists": artists,
            "genre": "",
            "image_url": image_url,
            "raw_data": {
                "detail_url": detail_url,
            },
            "is_processed": True,
        }

    # =========================================================
    # Extract helpers
    # =========================================================

    def _extract_title(self, soup):
        for sel in [
            "h1",
            'meta[property="og:title"]',
            "title",
        ]:
            el = soup.select_one(sel)
            if not el:
                continue

            if el.name == "meta":
                text = (el.get("content") or "").strip()
            else:
                text = el.get_text(" ", strip=True)

            if text:
                if sel == "title":
                    text = text.split("|")[0].strip()
                return text

        return ""

    def _extract_venue_name(self, soup, html):
        # Попытка по тексту рядом с city
        text = soup.get_text(" ", strip=True)

        patterns = [
            r'At\s+([A-Z][A-Za-z0-9&\-\.\' ]{3,120})',
            r'Venue[:\s]+([A-Z][A-Za-z0-9&\-\.\' ]{3,120})',
        ]
        for pat in patterns:
            m = re.search(pat, text)
            if m:
                return m.group(1).strip()

        # fallback — возможно на странице есть aria/data-testid/class с venue
        for sel in [
            '[class*="venue"]',
            '[data-testid*="venue"]',
            '[aria-label*="venue"]',
        ]:
            for el in soup.select(sel):
                val = el.get_text(" ", strip=True)
                if val and len(val) < 200:
                    return val

        return ""

    def _extract_city(self, soup, html):
        text = soup.get_text(" ", strip=True)

        for city in ["Bangkok", "Phuket", "Pattaya", "Chiang Mai"]:
            if city.lower() in text.lower():
                return city

        return self._guess_city_from_text(text)

    def _guess_city_from_text(self, text):
        if not text:
            return ""
        for city in ["Bangkok", "Phuket", "Pattaya", "Chiang Mai"]:
            if city.lower() in text.lower():
                return city
        return ""

    def _extract_ticket_url(self, soup, detail_url):
        for a in soup.find_all("a", href=True):
            href = (a.get("href") or "").strip()
            text = a.get_text(" ", strip=True).lower()

            if not href:
                continue

            if "find tickets" in text:
                return href
            if "ticket" in href.lower():
                return href
            if "ticketmaster" in href.lower():
                return href

        return detail_url

    def _extract_image(self, soup):
        for sel in [
            'meta[property="og:image"]',
            'meta[name="twitter:image"]',
        ]:
            el = soup.select_one(sel)
            if el and el.get("content"):
                return el.get("content")

        for img in soup.find_all("img"):
            src = img.get("src") or img.get("data-src")
            if src and src.startswith("http"):
                return src

        return ""

    def _extract_description(self, soup):
        for sel in [
            'meta[name="description"]',
            'meta[property="og:description"]',
        ]:
            el = soup.select_one(sel)
            if el and el.get("content"):
                return el.get("content")

        return ""

    def _extract_dates(self, soup, html):
        # 1) <time datetime=...>
        dt_values = []
        for t in soup.find_all("time"):
            dt = t.get("datetime")
            if dt:
                parsed = self._parse_date(dt)
                if parsed:
                    dt_values.append(parsed)

        if dt_values:
            start = min(dt_values)
            end = max(dt_values) if len(dt_values) > 1 else None
            return start, end

        # 2) ISO даты в html
        matches = re.findall(
            r'20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z',
            html
        )
        parsed_dates = []
        for item in matches[:20]:
            dt = self._parse_date(item)
            if dt:
                parsed_dates.append(dt)

        if parsed_dates:
            start = min(parsed_dates)
            end = max(parsed_dates) if len(parsed_dates) > 1 else None
            return start, end

        # 3) fallback по простой дате без времени
        m = re.search(r'([A-Z][a-z]+ \d{1,2}, \d{4})', soup.get_text(" ", strip=True))
        if m:
            try:
                dt = datetime.strptime(m.group(1), "%B %d, %Y")
                return timezone.make_aware(dt), None
            except Exception:
                pass

        return None, None

    def _extract_artists(self, performers):
        artists = []

        if isinstance(performers, list):
            for p in performers:
                if isinstance(p, dict) and p.get("name"):
                    artists.append(p["name"])
                elif isinstance(p, str):
                    artists.append(p)
        elif isinstance(performers, dict) and performers.get("name"):
            artists.append(performers["name"])
        elif isinstance(performers, str):
            artists.append(performers)

        return artists

    def _extract_artists_from_title(self, title):
        if not title:
            return []

        # грубый fallback — хотя бы title как artist, если нет ничего лучше
        cleaned = title.strip()
        return [cleaned] if cleaned else []

    # =========================================================
    # Utils
    # =========================================================

    def _slug_from_url(self, url):
        return url.rstrip("/").split("/")[-1]

    def _nested_get(self, obj, *keys):
        cur = obj
        for key in keys:
            if not isinstance(cur, dict):
                return None
            cur = cur.get(key)
        return cur

    def _parse_date(self, ds):
        if not ds:
            return None
        try:
            dt = datetime.fromisoformat(str(ds).replace("Z", "+00:00"))
            return timezone.make_aware(dt) if dt.tzinfo is None else dt
        except Exception:
            return None

    def _safe_decimal(self, val):
        if val in (None, "", 0, 0.0):
            return None
        try:
            num = float(val)
            if abs(num) > 999:
                return None
            return num
        except (ValueError, TypeError):
            return None

    def _safe_price(self, val):
        if val in (None, "", 0, 0.0):
            return None
        try:
            num = float(val)
            if num < 0 or num >= 100000000:
                return None
            return num
        except (ValueError, TypeError):
            return None