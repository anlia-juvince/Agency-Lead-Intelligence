
import json
import re
import time

from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests

from bs4 import BeautifulSoup


USER_AGENT = (
    "AgencyLeadIntelligenceBot/2.0 "
    "(public website audit; respectful page inspection)"
)

REQUEST_TIMEOUT = (5, 15)
PROBE_TIMEOUT = (3, 5)
MAX_HTML_SIZE = 2_000_000

CTA_KEYWORDS = [
    "contact us",
    "get started",
    "join now",
    "book now",
    "register",
    "enquire",
    "inquire",
    "get in touch",
    "free trial",
    "sign up",
    "schedule",
    "subscribe",
]

BOOKING_KEYWORDS = [
    "book",
    "booking",
    "appointment",
    "schedule",
    "reservation",
    "register",
]

FAQ_KEYWORDS = [
    "frequently asked questions",
    "faq",
    "faqs",
    "common questions",
]

LOCATION_KEYWORDS = [
    "coimbatore",
    "bangalore",
    "bengaluru",
    "chennai",
    "kerala",
    "india",
]


def _normalize_url(url: str) -> str:
    """Normalize and validate a website URL."""

    url = (url or "").strip()

    if not url:
        return ""

    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return ""

        if not parsed.hostname:
            return ""

        if parsed.username or parsed.password:
            return ""

        _ = parsed.port

        return url

    except ValueError:
        return ""


def _base_result(url: str) -> dict:
    """Create a consistent audit result."""

    return {
        # Existing fields - preserved for compatibility
        "url": url or None,
        "fetch_success": False,
        "audit_status": "not_started",
        "user_message": "",
        "error_type": None,
        "error": None,
        "technical_error": None,
        "http_status": None,
        "final_url": None,
        "redirected": False,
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
        "https": url.startswith("https://") if url else False,

        # Additional technical SEO fields
        "audit_timestamp": datetime.now(
            timezone.utc
        ).isoformat(),
        "response_time_seconds": None,
        "html_size_bytes": None,
        "content_type": None,
        "content_truncated": False,
        "canonical_url": None,
        "has_canonical": False,
        "has_robots_meta": False,
        "robots_directives": [],
        "has_charset": False,
        "page_language": None,

        # Additional SEO fields
        "title_length": 0,
        "meta_description_length": 0,
        "title_missing": True,
        "meta_description_missing": True,
        "h1_text": [],
        "h2_text": [],
        "h3_count": 0,
        "has_single_h1": False,
        "heading_structure": {},
        "has_open_graph": False,
        "has_twitter_card": False,

        # Content fields
        "visible_text_preview": "",
        "main_content_word_count": 0,

        # Image fields
        "images_with_alt": 0,
        "image_alt_coverage": 0,

        # Conversion fields
        "contact_form_count": 0,
        "phone_link_count": 0,
        "email_link_count": 0,
        "has_cta": False,
        "cta_texts": [],
        "has_booking_signals": False,
        "booking_links": [],

        # Local SEO fields
        "has_address_signals": False,
        "has_phone_signals": False,
        "location_mentions": [],

        # AEO and structured data fields
        "structured_data_count": 0,
        "structured_data_types": [],
        "has_faq_schema": False,
        "has_faq_content": False,

        # Link fields
        "internal_links": [],
        "external_links": [],
        "has_navigation": False,

        # Additional endpoint checks
        "robots_txt_status": "not_checked",
        "sitemap_status": "not_checked",

        # Audit observations
        "audit_warnings": [],
    }


def _set_failure(
    result: dict,
    status: str,
    error_type: str,
    message: str,
    technical_error: str = None,
) -> dict:
    """Set consistent failure information."""

    result["audit_status"] = status
    result["error_type"] = error_type
    result["user_message"] = message
    result["error"] = message
    result["technical_error"] = technical_error

    return result


def _detect_dns_error(exc: Exception) -> bool:
    """Identify common DNS resolution failures."""

    error_text = str(exc).lower()

    indicators = [
        "nameresolutionerror",
        "failed to resolve",
        "getaddrinfo failed",
        "non-existent domain",
        "temporary failure in name resolution",
        "name or service not known",
        "nodename nor servname provided",
    ]

    return any(term in error_text for term in indicators)


def _get_text(element) -> str:
    """Safely extract readable HTML text."""

    if not element:
        return ""

    return element.get_text(" ", strip=True)


def _check_endpoint(url: str) -> str:
    """
    Check whether robots.txt or sitemap.xml is reachable.

    This is an availability check only.
    It does not crawl or bypass website restrictions.
    """

    try:
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=PROBE_TIMEOUT,
            allow_redirects=True,
        )

        if response.status_code == 200:
            return "available"

        if response.status_code == 404:
            return "not_found"

        if response.status_code in (401, 403):
            return "restricted"

        return f"http_{response.status_code}"

    except requests.RequestException:
        return "unavailable"


def _extract_structured_data(soup, result: dict):
    """Inspect JSON-LD structured data."""

    scripts = soup.find_all(
        "script",
        attrs={"type": re.compile("application/ld\\+json", re.I)},
    )

    schema_types = set()

    def collect_types(data):
        if isinstance(data, list):
            for item in data:
                collect_types(item)

        elif isinstance(data, dict):
            schema_type = data.get("@type")

            if isinstance(schema_type, str):
                schema_types.add(schema_type)

            elif isinstance(schema_type, list):
                schema_types.update(
                    str(item) for item in schema_type
                )

            if "mainEntity" in data:
                collect_types(data["mainEntity"])

            if "@graph" in data:
                collect_types(data["@graph"])

    for script in scripts:
        try:
            data = json.loads(script.string or script.get_text())
            collect_types(data)
            result["structured_data_count"] += 1

        except (ValueError, TypeError):
            result["audit_warnings"].append(
                "Some structured data could not be parsed."
            )

    result["structured_data_types"] = sorted(schema_types)

    result["has_faq_schema"] = any(
        "FAQPage" in item or "QAPage" in item
        for item in schema_types
    )


def _extract_headings(soup, result: dict):
    """Inspect heading tags and their structure."""

    for tag in ("h1", "h2", "h3"):
        result["heading_structure"][tag] = len(
            soup.find_all(tag)
        )

    h1s = soup.find_all("h1")
    h2s = soup.find_all("h2")

    result["h1_count"] = len(h1s)
    result["h1_text"] = [
        _get_text(item)[:150]
        for item in h1s[:10]
    ]

    result["h2_count"] = len(h2s)
    result["h2_text"] = [
        _get_text(item)[:150]
        for item in h2s[:15]
    ]

    result["h3_count"] = len(soup.find_all("h3"))
    result["has_single_h1"] = len(h1s) == 1


def _extract_meta_information(soup, result: dict):
    """Inspect SEO and social metadata."""

    title = _get_text(soup.title)

    result["title"] = title[:300]
    result["title_length"] = len(title)
    result["title_missing"] = not bool(title)

    description = soup.find(
        "meta",
        attrs={"name": re.compile("^description$", re.I)},
    )

    if description:
        content = (description.get("content") or "").strip()

        result["meta_description"] = content[:500]
        result["meta_description_length"] = len(content)

    result["meta_description_missing"] = (
        not bool(result["meta_description"])
    )

    viewport = soup.find(
        "meta",
        attrs={"name": re.compile("^viewport$", re.I)},
    )

    result["has_viewport_meta"] = viewport is not None

    canonical = soup.find(
        "link",
        attrs={"rel": lambda value: value and "canonical" in value},
    )

    if canonical:
        result["canonical_url"] = canonical.get("href")
        result["has_canonical"] = bool(
            canonical.get("href")
        )

    robots = soup.find(
        "meta",
        attrs={"name": re.compile("^robots$", re.I)},
    )

    result["has_robots_meta"] = robots is not None

    if robots:
        result["robots_directives"] = [
            item.strip().lower()
            for item in (robots.get("content") or "").split(",")
            if item.strip()
        ]

    charset = soup.find("meta", charset=True)

    if not charset:
        charset = soup.find(
            "meta",
            attrs={"http-equiv": re.compile("^content-type$", re.I)},
        )

    result["has_charset"] = charset is not None

    html_tag = soup.find("html")

    if html_tag:
        result["page_language"] = html_tag.get("lang")

    result["has_open_graph"] = bool(
        soup.find(
            "meta",
            attrs={"property": re.compile("^og:", re.I)},
        )
    )

    result["has_twitter_card"] = bool(
        soup.find(
            "meta",
            attrs={"name": re.compile("^twitter:card$", re.I)},
        )
    )


def _extract_images(soup, result: dict):
    """Inspect image accessibility indicators."""

    images = soup.find_all("img")

    result["image_count"] = len(images)

    result["images_without_alt"] = sum(
        1
        for img in images
        if not (img.get("alt") or "").strip()
    )

    result["images_with_alt"] = (
        result["image_count"] - result["images_without_alt"]
    )

    if result["image_count"]:
        result["image_alt_coverage"] = round(
            result["images_with_alt"]
            / result["image_count"] * 100,
            1,
        )


def _extract_links(soup, result: dict, final_url: str):
    """Inspect internal, external, contact and booking links."""

    host = (urlparse(final_url).hostname or "").lower()

    internal_links = set()
    external_links = set()
    booking_links = set()

    phone_count = 0
    email_count = 0
    cta_texts = []

    for link in soup.find_all("a", href=True):
        href = link["href"].strip()
        text = _get_text(link)

        if not href:
            continue

        lower_href = href.lower()
        lower_text = text.lower()

        if lower_href.startswith("tel:"):
            phone_count += 1
            continue

        if lower_href.startswith("mailto:"):
            email_count += 1
            continue

        if lower_href.startswith(("javascript:", "#")):
            continue

        absolute_url = urljoin(final_url, href)
        parsed = urlparse(absolute_url)

        if parsed.scheme not in ("http", "https"):
            continue

        link_host = (parsed.hostname or "").lower()

        if link_host == host or link_host.endswith("." + host):
            internal_links.add(absolute_url)
        else:
            external_links.add(absolute_url)

        if any(word in lower_text for word in CTA_KEYWORDS):
            cta_texts.append(text[:100])

        if any(
            word in lower_text or word in lower_href
            for word in BOOKING_KEYWORDS
        ):
            booking_links.add(absolute_url)

    result["internal_link_count"] = len(internal_links)
    result["external_link_count"] = len(external_links)

    result["internal_links"] = sorted(internal_links)[:30]
    result["external_links"] = sorted(external_links)[:30]

    result["phone_link_count"] = phone_count
    result["email_link_count"] = email_count

    result["has_cta"] = bool(cta_texts)
    result["cta_texts"] = list(dict.fromkeys(cta_texts))[:10]

    result["booking_links"] = sorted(booking_links)[:10]
    result["has_booking_signals"] = bool(booking_links)

    result["has_navigation"] = bool(
        soup.find("nav")
    )


def _extract_conversion_signals(soup, result: dict):
    """Inspect forms and contact-related elements."""

    forms = soup.find_all("form")

    result["contact_form_count"] = len(forms)

    result["has_contact_form"] = bool(forms) or any(
        "contact" in (
            _get_text(link) + " " + str(link.get("href", ""))
        ).lower()
        for link in soup.find_all("a")
    )

    page_text = _get_text(soup).lower()

    result["has_faq_signals"] = any(
        keyword in page_text
        for keyword in FAQ_KEYWORDS
    )

    result["has_faq_content"] = (
        result["has_faq_signals"]
        or result["has_faq_schema"]
    )


def _extract_content(soup, result: dict):
    """Inspect visible content and content structure."""

    # Remove elements that do not represent normal page content.
    for element in soup.find_all([
        "script",
        "style",
        "noscript",
        "svg",
    ]):
        element.decompose()

    visible_text = _get_text(soup)

    result["word_count"] = len(visible_text.split())

    main = soup.find("main") or soup.find("article")

    if main:
        result["main_content_word_count"] = len(
            _get_text(main).split()
        )
    else:
        result["main_content_word_count"] = result["word_count"]

    result["visible_text_preview"] = visible_text[:3000]

    lower_text = visible_text.lower()

    result["location_mentions"] = [
        location
        for location in LOCATION_KEYWORDS
        if location in lower_text
    ]

    result["has_address_signals"] = bool(
        soup.find("address")
        or re.search(
            r"\b\d{6}\b",
            visible_text,
        )
    )

    result["has_phone_signals"] = bool(
        re.search(
            r"\+?\d[\d\s().-]{7,}\d",
            visible_text,
        )
    )


def audit_website(url: str) -> dict:
    """
    Perform a public homepage website audit.

    Checks:
    - Technical SEO
    - On-page SEO
    - Content
    - Images
    - Local SEO signals
    - Conversion signals
    - AEO-related indicators
    - Structured data
    - Internal and external links
    - Response time and HTML size

    This is a lightweight automated audit, not a
    replacement for a complete SEO or performance audit.
    """

    normalized = _normalize_url(url)

    # Missing URL
    if not url or not str(url).strip():
        result = _base_result("")

        return _set_failure(
            result,
            "not_provided",
            "missing_url",
            "No website URL was supplied. Website auditing was skipped.",
        )

    # Invalid URL
    if not normalized:
        result = _base_result(str(url))

        return _set_failure(
            result,
            "invalid_url",
            "invalid_url",
            "The supplied website URL is invalid.",
        )

    result = _base_result(normalized)

    session = requests.Session()
    session.headers.update({
        "User-Agent": USER_AGENT,
    })

    start_time = time.perf_counter()

    try:
        response = session.get(
            normalized,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=True,
            stream=True,
        )

        result["response_time_seconds"] = round(
            time.perf_counter() - start_time,
            3,
        )

        result["http_status"] = response.status_code
        result["final_url"] = response.url
        result["redirected"] = response.url != normalized
        result["https"] = response.url.startswith("https://")

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        result["content_type"] = content_type

        if content_type and "html" not in content_type:
            response.close()

            return _set_failure(
                result,
                "non_html",
                "non_html_response",
                "The website responded, but the homepage did not return HTML.",
                f"Received Content-Type: {content_type}",
            )

        # Read a bounded amount of HTML.
        chunks = []
        total_size = 0

        try:
            for chunk in response.iter_content(chunk_size=16384):
                if not chunk:
                    continue

                remaining = MAX_HTML_SIZE - total_size

                if remaining <= 0:
                    result["content_truncated"] = True
                    break

                chunks.append(chunk[:remaining])
                total_size += min(len(chunk), remaining)

                if len(chunk) > remaining:
                    result["content_truncated"] = True
                    break

            if response.headers.get("Content-Length"):
                try:
                    if int(response.headers["Content-Length"]) > MAX_HTML_SIZE:
                        result["content_truncated"] = True
                except ValueError:
                    pass

        finally:
            response.close()

        html_content = b"".join(chunks)

        result["html_size_bytes"] = total_size

        if not html_content:
            return _set_failure(
                result,
                "empty_response",
                "empty_html",
                "The website returned an empty HTML response.",
            )

        soup = BeautifulSoup(
            html_content,
            "html.parser",
        )

        result["fetch_success"] = True
        result["audit_status"] = "success"
        result["user_message"] = (
            "Website homepage audit completed successfully."
        )

        # Perform individual audit checks.
        _extract_meta_information(soup, result)
        _extract_headings(soup, result)
        _extract_images(soup, result)

        _extract_links(
            soup,
            result,
            response.url,
        )

        _extract_conversion_signals(soup, result)
        _extract_structured_data(soup, result)
        _extract_content(soup, result)

        # Check common website endpoints.
        base_url = (
            f"{urlparse(response.url).scheme}://"
            f"{urlparse(response.url).netloc}"
        )

        result["robots_txt_status"] = _check_endpoint(
            urljoin(base_url, "/robots.txt")
        )

        result["sitemap_status"] = _check_endpoint(
            urljoin(base_url, "/sitemap.xml")
        )

        # Record observations without treating unknowns as failures.
        if result["title_missing"]:
            result["audit_warnings"].append(
                "Homepage title was not found."
            )

        if result["meta_description_missing"]:
            result["audit_warnings"].append(
                "Homepage meta description was not found."
            )

        if result["h1_count"] == 0:
            result["audit_warnings"].append(
                "No H1 heading was found."
            )

        elif result["h1_count"] > 1:
            result["audit_warnings"].append(
                "Multiple H1 headings were found. Review heading structure."
            )

        if not result["has_viewport_meta"]:
            result["audit_warnings"].append(
                "Mobile viewport metadata was not found."
            )

        if result["images_without_alt"]:
            result["audit_warnings"].append(
                f"{result['images_without_alt']} images have no alt text."
            )

        if result["content_truncated"]:
            result["audit_warnings"].append(
                "HTML inspection was limited to the configured size cap."
            )

        if not result["has_canonical"]:
            result["audit_warnings"].append(
                "No canonical URL was detected."
            )

        if result["robots_directives"] and any(
            directive in ("noindex", "none")
            for directive in result["robots_directives"]
        ):
            result["audit_warnings"].append(
                "A robots meta directive may prevent search indexing."
            )

        if result["response_time_seconds"] is not None:
            if result["response_time_seconds"] > 5:
                result["audit_warnings"].append(
                    "Homepage response time exceeded 5 seconds during this audit."
                )

        return result

    except requests.exceptions.Timeout as exc:
        return _set_failure(
            result,
            "timeout",
            "timeout",
            "The website took too long to respond.",
            str(exc)[:500],
        )

    except requests.exceptions.SSLError as exc:
        return _set_failure(
            result,
            "ssl_error",
            "ssl_error",
            "A secure connection to the website could not be established.",
            str(exc)[:500],
        )

    except requests.exceptions.HTTPError as exc:
        status_code = (
            exc.response.status_code
            if exc.response is not None
            else result["http_status"]
        )

        result["http_status"] = status_code

        return _set_failure(
            result,
            "http_error",
            "http_error",
            f"The website returned HTTP status {status_code}.",
            str(exc)[:500],
        )

    except requests.exceptions.ConnectionError as exc:
        if _detect_dns_error(exc):
            return _set_failure(
                result,
                "dns_error",
                "dns_error",
                "The website domain could not be resolved.",
                str(exc)[:500],
            )

        return _set_failure(
            result,
            "connection_error",
            "connection_error",
            "A connection to the website could not be established.",
            str(exc)[:500],
        )

    except requests.RequestException as exc:
        return _set_failure(
            result,
            "request_error",
            "request_error",
            "An unexpected error occurred while accessing the website.",
            str(exc)[:500],
        )

    except Exception as exc:
        return _set_failure(
            result,
            "audit_error",
            "unexpected_error",
            "An unexpected error occurred during website analysis.",
            str(exc)[:500],
        )

    finally:
        session.close()
