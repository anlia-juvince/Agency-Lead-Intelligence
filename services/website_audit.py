import re
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup


USER_AGENT = "AgencyLeadIntelligenceBot/1.0 (website audit; respectful public-page fetch)"


def _normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urlparse(url)
    if not parsed.netloc:
        return ""
    return url


def audit_website(url: str) -> dict:
    """Fetch and inspect one public homepage. Never bypass access controls."""
    normalized = _normalize_url(url)
    if not normalized:
        return {
            "url": url or None,
            "fetch_success": False,
            "error": "No website URL was supplied.",
            "http_status": None,
        }

    result = {
        "url": normalized,
        "fetch_success": False,
        "http_status": None,
        "title": "",
        "meta_description": "",
        "h1_count": 0,
        "h1_text": [],
        "h2_count": 0,
        "has_viewport_meta": False,
        "has_contact_form": False,
        "has_faq_signals": False,
        "image_count": 0,
        "images_without_alt": 0,
        "internal_link_count": 0,
        "external_link_count": 0,
        "word_count": 0,
        "https": normalized.startswith("https://"),
        "error": None,
    }

    try:
        response = requests.get(
            normalized,
            headers={"User-Agent": USER_AGENT},
            timeout=15,
            allow_redirects=True,
        )
        result["http_status"] = response.status_code
        response.raise_for_status()

        content_type = response.headers.get("Content-Type", "").lower()
        if "html" not in content_type and content_type:
            result["error"] = f"Homepage did not return HTML (Content-Type: {content_type})."
            return result

        soup = BeautifulSoup(response.text[:2_000_000], "html.parser")
        result["fetch_success"] = True
        result["url"] = response.url
        result["https"] = response.url.startswith("https://")

        if soup.title:
            result["title"] = soup.title.get_text(" ", strip=True)[:300]

        description = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
        if description:
            result["meta_description"] = (description.get("content") or "").strip()[:500]

        h1s = soup.find_all("h1")
        result["h1_count"] = len(h1s)
        result["h1_text"] = [h.get_text(" ", strip=True)[:150] for h in h1s[:5]]
        result["h2_count"] = len(soup.find_all("h2"))

        result["has_viewport_meta"] = soup.find(
            "meta", attrs={"name": re.compile("^viewport$", re.I)}
        ) is not None
        result["has_contact_form"] = any(
            "contact" in " ".join([
                str(form.get("action", "")),
                str(form.get("id", "")),
                str(form.get("class", "")),
            ]).lower()
            for form in soup.find_all("form")
        ) or any(
            "contact" in (a.get_text(" ", strip=True) + " " + str(a.get("href", ""))).lower()
            for a in soup.find_all("a")
        )
        text_lower = soup.get_text(" ", strip=True).lower()
        result["has_faq_signals"] = any(
            phrase in text_lower for phrase in ["frequently asked questions", " faqs", "faq"]
        )

        images = soup.find_all("img")
        result["image_count"] = len(images)
        result["images_without_alt"] = sum(
            1 for img in images if not (img.get("alt") or "").strip()
        )

        host = urlparse(response.url).netloc.lower()
        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            if href.startswith(("mailto:", "tel:", "javascript:", "#")):
                continue
            parsed = urlparse(href)
            link_host = (parsed.netloc or host).lower()
            if link_host == host or link_host.endswith("." + host):
                result["internal_link_count"] += 1
            elif parsed.scheme in ("http", "https") or parsed.netloc:
                result["external_link_count"] += 1

        result["word_count"] = len(text_lower.split())
        return result

    except requests.RequestException as exc:
        result["error"] = f"Could not fetch website: {str(exc)[:300]}"
        return result
