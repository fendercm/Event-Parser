import re
from datetime import datetime
from urllib.parse import urljoin, urlparse, parse_qs

from bs4 import BeautifulSoup
from django.utils import timezone

from apps.parser.base import BaseParser


class IndiaEveParser(BaseParser):
    """
    IndiaEve:
    - список собираем через Playwright со страницы /events/Music
    - детали читаем с event page
    """

    BASE_URL = "https://www.indiaeve.com"

    def fetch_events(self):
        result = self._fetch_with_playwright(
            self.source.url,
            wait_selector='.eventList a[href^="/event/"]',
            wait_time=5
        )

        if not result.get("success"):
            self.logger.warning(
                f"IndiaEve Playwright failed: {result.get('error')}"
            )
            return []

        html = result.get("html", "")
        self.logger.info(f"IndiaEve HTML len: {len(html)}")

        soup = BeautifulSoup(html, "html.parser")
        event_links = []

        for a in soup.select('a[href^="/event/"]'):
            href = a.get("href", "").strip()
            if href:
                full_url = urljoin(self.BASE_URL, href)
                if full_url not in event_links:
                    event_links.append(full_url)

        self.logger.info(
            f"IndiaEve: found {len(event_links)} event links via Playwright"
        )
        return event_links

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
                f"IndiaEve detail fetch failed: {detail_url} "
                f"status={getattr(resp, 'status_code', None)}"
            )
            return {}

        soup = BeautifulSoup(resp.text, "html.parser")

        title = self._extract_title(soup)
        date_text = self._extract_first_text(soup, ".event-date-details")
        venue_name = self._extract_venue(soup)
        description = self._extract_description(soup)
        image_url = self._extract_image(soup)
        ticket_url = self._extract_ticket_url(soup)
        latitude, longitude = self._extract_coords(soup)
        event_date, event_end = self._parse_date_range(date_text)

        slug = detail_url.rstrip("/").split("/")[-1]

        self.logger.info(
            f"IndiaEve parsed: title={title}, date={event_date}, venue={venue_name}"
        )

        return {
            "external_id": f"indiaeve_{slug}",
            "source_type": "SITE",
            "source_url": detail_url,
            "title": title,
            "description": description,
            "media_files": [],
            "country": "India",
            "city": "",
            "venue_name": venue_name,
            "venue_address": "",
            "location": "",
            "latitude": latitude,
            "longitude": longitude,
            "event_date": event_date,
            "event_end": event_end,
            "ticket_price": "",
            "ticket_price_min": None,
            "ticket_price_max": None,
            "ticket_url": ticket_url,
            "rsvp_url": "",
            "author_name": "",
            "author_contact": "",
            "artists": [],
            "genre": "Music",
            "image_url": image_url,
            "raw_data": {
                "detail_url": detail_url,
            },
            "is_processed": True,
        }

    def _extract_title(self, soup):
        for sel in [".event-deails-hero h1", "h1", "title"]:
            el = soup.select_one(sel)
            if el:
                text = el.get_text(" ", strip=True)
                if text:
                    if sel == "title":
                        text = text.split("|")[0].strip()
                    return text
        return ""

    def _extract_first_text(self, soup, selector):
        el = soup.select_one(selector)
        return el.get_text(" ", strip=True) if el else ""

    def _extract_venue(self, soup):
        el = soup.select_one(".event-location-details")
        if el:
            return el.get_text(" ", strip=True)
        return ""

    def _extract_description(self, soup):
        el = soup.select_one(".ticket-card")
        if el:
            return el.get_text(" ", strip=True)

        el = soup.select_one(".event-full-details-wrapper")
        if el:
            return el.get_text(" ", strip=True)

        return ""

    def _extract_image(self, soup):
        for sel in [
            ".event-detail-hero-image img",
            ".event-deails-hero img",
            ".event-detail-content-container img",
        ]:
            for img in soup.select(sel):
                src = img.get("src") or img.get("data-src")
                if src and src.startswith("http"):
                    return src
        return ""

    def _extract_ticket_url(self, soup):
        for a in soup.find_all("a", href=True):
            href = a["href"]
            low = href.lower()
            if "bookmyshow.com" in low or "/tickets" in low:
                return href
        return ""

    def _extract_coords(self, soup):
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "google.com/maps/search" in href and "query=" in href:
                parsed = urlparse(href)
                query = parse_qs(parsed.query)
                val = query.get("query", [None])[0]
                if val and "," in val:
                    try:
                        lat, lon = val.split(",", 1)
                        return float(lat), float(lon)
                    except Exception:
                        pass
        return None, None

    def _parse_date_range(self, text):
        """
        Example:
        April 05, 2026 | 07:00 PM - 10:00 PM
        """
        if not text:
            return None, None

        m = re.search(
            r'([A-Za-z]+ \d{1,2}, \d{4})\s*\|\s*'
            r'(\d{1,2}:\d{2}\s*[AP]M)'
            r'(?:\s*-\s*(\d{1,2}:\d{2}\s*[AP]M))?',
            text,
            re.I
        )
        if not m:
            return None, None

        date_part = m.group(1)
        start_time = m.group(2)
        end_time = m.group(3)

        start_dt = self._make_aware_dt(f"{date_part} {start_time}")
        end_dt = self._make_aware_dt(f"{date_part} {end_time}") if end_time else None

        return start_dt, end_dt

    def _make_aware_dt(self, ds):
        if not ds:
            return None
        try:
            dt = datetime.strptime(ds, "%B %d, %Y %I:%M %p")
            return timezone.make_aware(dt)
        except Exception:
            return None