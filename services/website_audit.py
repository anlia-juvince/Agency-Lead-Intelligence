import ipaddress
import json
import re
import socket
import time

from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse, urldefrag

import requests
from bs4 import BeautifulSoup


# =========================================================
# 1. CONFIGURATION
# =========================================================

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36 "
    "AgencyLeadIntelligenceBot/3.2"
)

REQUEST_TIMEOUT = (8, 20)
PROBE_TIMEOUT = (5, 8)

MAX_HTML_SIZE = 2_000_000
MAX_BROKEN_LINK_CHECKS = 5
MAX_REDIRECTS = 5
MAX_LINKS_STORED = 100
MAX_SITEMAPS_CHECKED = 5

CTA_KEYWORDS = [
    "contact", "book", "join", "register", "sign up",
    "signup", "get started", "enquire", "inquire",
    "call now", "learn more", "get in touch",
    "free trial", "schedule", "appointment",
    "consultation", "subscribe",
]

BOOKING_KEYWORDS = [
    "book", "booking", "appointment", "schedule",
    "reserve", "reservation", "register", "trial",
]

CONTACT_KEYWORDS = [
    "contact", "get in touch", "enquiry",
    "inquiry", "reach us", "message us",
]

SOCIAL_DOMAINS = {
    "instagram": ["instagram.com"],
    "facebook": ["facebook.com", "fb.com"],
    "youtube": ["youtube.com", "youtu.be"],
    "linkedin": ["linkedin.com"],
    "tiktok": ["tiktok.com"],
    "x": ["x.com", "twitter.com"],
    "pinterest": ["pinterest.com"],
}

WHATSAPP_DOMAINS = [
    "wa.me",
    "whatsapp.com",
    "api.whatsapp.com",
    "chat.whatsapp.com",
]

LOCAL_BUSINESS_SCHEMA_TYPES = {
    "localbusiness",
    "organization",
    "healthclub",
    "exercisegym",
    "sportsactivitylocation",
}

SECURITY_HEADERS = [
    "strict-transport-security",
    "content-security-policy",
    "x-content-type-options",
    "x-frame-options",
    "referrer-policy",
]

FETCH_DEPENDENT_FIELDS = [
    "http_status", "final_url", "redirected",
    "title", "meta_description", "title_length", "meta_description_length",
    "title_missing", "meta_description_missing",
    "has_open_graph", "has_twitter_card",
    "h1_count", "h1_text", "h2_count", "h2_text", "h3_count", "h3_text",
    "has_single_h1", "heading_structure",
    "has_viewport_meta", "page_language", "has_charset",
    "has_canonical", "canonical_url", "has_robots_meta", "robots_directives",
    "word_count", "main_content_word_count", "visible_text_preview",
    "business_name_mentioned",
    "image_count", "images_without_alt", "images_with_alt",
    "image_alt_coverage", "lazy_loaded_images", "images_without_dimensions",
    "modern_image_formats",
    "internal_link_count", "external_link_count", "internal_links",
    "external_links", "has_navigation",
    "phone_link_count", "email_link_count", "whatsapp_link_count",
    "social_profiles", "social_links_count",
    "has_contact_form", "contact_form_count", "has_contact_page_link",
    "has_cta", "cta_texts", "has_booking_signals", "booking_links",
    "has_address_signals", "has_phone_signals", "location_mentions",
    "has_faq_signals", "has_faq_content", "has_faq_schema",
    "structured_data_count", "structured_data_types",
    "has_local_business_schema",
    "response_time_seconds", "html_size_bytes", "content_type",
    "content_truncated", "https",
    "robots_txt_status", "robots_txt_url", "sitemap_status", "sitemap_urls",
    "security_headers_present", "security_headers_missing",
    "broken_internal_links", "broken_internal_link_count", "links_checked",
]


# =========================================================
# 2. CUSTOM ERRORS
# =========================================================

class UnsafeDestinationError(ValueError):
    """Raised when a URL resolves to a non-public destination."""


# =========================================================
# 3. URL VALIDATION AND SECURITY
# =========================================================

def _normalize_url(url):
    if not isinstance(url, str):
        return None
    url = url.strip()
    if not url or len(url) > 2000:
        return None
    if any(ord(char) < 32 for char in url):
        return None
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        parsed = urlparse(url)
        if parsed.scheme.lower() not in ("http", "https"):
            return None
        if not parsed.hostname:
            return None
        if parsed.username or parsed.password:
            return None
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            return None
        return url
    except (ValueError, TypeError):
        return None


def _is_public_url(url):
    """
    Reject localhost, private, reserved and non-public destinations.
    Allows any real public domain/IP, including IPv4 and IPv6.
    """
    try:
        parsed = urlparse(url)
        hostname = parsed.hostname
        if not hostname:
            return False
        hostname = hostname.lower().rstrip(".")
        if (
            hostname == "localhost"
            or hostname.endswith(".localhost")
            or hostname.endswith(".local")
        ):
            return False

        # Literal IP check
        try:
            ip = ipaddress.ip_address(hostname)
            return not (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            )
        except ValueError:
            pass

        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            addresses = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except socket.gaierror:
            # DNS could not resolve — treat as non-public so we don't hang
            return False

        if not addresses:
            return False

        for address in addresses:
            raw_ip = address[4][0].split("%")[0]
            ip = ipaddress.ip_address(raw_ip)
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                return False
        return True
    except (ValueError, OSError, socket.gaierror):
        return False


def _same_host(url1, url2):
    try:
        host1 = urlparse(url1).hostname
        host2 = urlparse(url2).hostname
        return bool(host1 and host2 and host1.lower() == host2.lower())
    except (AttributeError, TypeError):
        return False


def _get_domain(url):
    try:
        return (urlparse(url).hostname or "").lower()
    except (AttributeError, TypeError):
        return ""


def _get_text(element):
    if not element:
        return ""
    return " ".join(element.stripped_strings).strip()


def _safe_session():
    session = requests.Session()
    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    })
    return session


# =========================================================
# 4. BASE RESULT
# =========================================================

def _base_result(url):
    result = {
        "audit_scope": "Homepage only",
        "audit_method": "Automated public website inspection",
        "evidence_based": True,
        "url": url,
        "fetch_success": False,
        "audit_status": "not_assessed",
        "user_message": "",
        "error_type": None,
        "error": None,
        "technical_error": None,
        "audit_timestamp": datetime.now(timezone.utc).isoformat(),
        "warnings": [],
        "audit_warnings": [],
    }
    for field in FETCH_DEPENDENT_FIELDS:
        result[field] = None
    return result


def _set_failure(result, error_type, message, status_code=None, dns_failed=False):
    result["fetch_success"] = False
    if error_type == "unsafe_destination":
        result["audit_status"] = "blocked_by_policy"
    elif dns_failed:
        result["audit_status"] = "dns_failure"
    elif error_type == "http_error":
        result["audit_status"] = "http_error"
    elif error_type in ("timeout", "ssl_error", "connection_error", "request_error"):
        result["audit_status"] = "network_error"
    else:
        result["audit_status"] = "could_not_access"

    result["error_type"] = error_type
    result["error"] = str(message)[:500]
    result["technical_error"] = str(message)[:500]

    if status_code is not None:
        result["http_status"] = status_code
        result["user_message"] = (
            f"The website returned HTTP {status_code}. "
            "The page could not be fully audited."
        )
    elif error_type == "timeout":
        result["user_message"] = (
            "The website request timed out. "
            "This does not necessarily mean the website is broken."
        )
    elif error_type == "ssl_error":
        result["user_message"] = (
            "A secure connection could not be established. "
            "Website checks could not be completed."
        )
    elif error_type == "invalid_url":
        result["user_message"] = "The supplied website URL is invalid."
    elif error_type == "unsafe_destination":
        result["user_message"] = (
            "The URL was blocked because it does not resolve to an approved public destination."
        )
    elif error_type == "unsupported_content_type":
        result["user_message"] = (
            "The URL did not return an HTML page. "
            "HTML website checks could not be completed."
        )
    elif error_type == "empty_response":
        result["user_message"] = "The website returned an empty HTML response."
    else:
        result["user_message"] = (
            "The website could not be accessed. "
            "Some audit checks could not be completed."
        )

    for field in FETCH_DEPENDENT_FIELDS:
        if field == "http_status" and status_code is not None:
            continue
        result[field] = None
    return result


# =========================================================
# 5. SAFE PAGE FETCHING
# =========================================================

def _fetch_page(session, url):
    current_url = url
    start_time = time.monotonic()
    for redirect_count in range(MAX_REDIRECTS + 1):
        if not _is_public_url(current_url):
            raise UnsafeDestinationError(
                "The website resolves to a non-public destination."
            )
        response = session.get(
            current_url,
            timeout=REQUEST_TIMEOUT,
            stream=True,
            allow_redirects=False,
        )
        if response.status_code in (301, 302, 303, 307, 308):
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise requests.exceptions.RequestException(
                    "Redirect did not contain a destination."
                )
            next_url = _normalize_url(urljoin(current_url, location))
            if not next_url:
                raise ValueError("The website returned an invalid redirect URL.")
            if redirect_count >= MAX_REDIRECTS:
                raise requests.exceptions.TooManyRedirects(
                    "The website exceeded the redirect limit."
                )
            if not _is_public_url(next_url):
                raise UnsafeDestinationError(
                    "The redirect points to a non-public destination."
                )
            current_url = next_url
            continue

        if response.status_code >= 400:
            status = response.status_code
            response.close()
            error = requests.exceptions.HTTPError(f"Website returned HTTP {status}.")
            error.response = requests.Response()
            error.response.status_code = status
            raise error

        content = bytearray()
        truncated = False
        try:
            for chunk in response.iter_content(chunk_size=16384):
                if not chunk:
                    continue
                remaining = MAX_HTML_SIZE - len(content)
                if remaining <= 0:
                    truncated = True
                    break
                content.extend(chunk[:remaining])
                if len(content) >= MAX_HTML_SIZE:
                    truncated = True
                    break
            elapsed = round(time.monotonic() - start_time, 3)
            return response, bytes(content), elapsed, truncated
        except Exception:
            response.close()
            raise
    raise requests.exceptions.TooManyRedirects(
        "The website exceeded the redirect limit."
    )


# =========================================================
# 6. ENDPOINT CHECKING
# =========================================================

def _check_endpoint(session, url):
    if not _is_public_url(url):
        return "blocked_non_public_destination"
    response = None
    try:
        response = session.get(
            url, timeout=PROBE_TIMEOUT, stream=True, allow_redirects=False
        )
        status = response.status_code
        if 200 <= status < 300:
            return "available"
        if 300 <= status < 400:
            return "redirected"
        if status == 404:
            return "not_found"
        return f"http_{status}"
    except requests.exceptions.Timeout:
        return "timeout"
    except requests.exceptions.RequestException:
        return "could_not_access"
    finally:
        if response is not None:
            response.close()


# =========================================================
# 7. META INFORMATION
# =========================================================

def _extract_meta_information(soup, result):
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    description_tag = soup.find(
        "meta", attrs={"name": re.compile(r"^description$", re.I)}
    )
    description = (
        description_tag.get("content", "").strip() if description_tag else ""
    )
    result["title"] = title
    result["meta_description"] = description
    result["title_length"] = len(title)
    result["meta_description_length"] = len(description)
    result["title_missing"] = not bool(title)
    result["meta_description_missing"] = not bool(description)
    result["has_viewport_meta"] = bool(
        soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)})
    )
    canonical = soup.find(
        "link", rel=lambda value: value and "canonical" in value
    )
    if canonical and canonical.get("href"):
        canonical_url = urljoin(result["final_url"], canonical.get("href"))
        normalized = _normalize_url(canonical_url)
        result["canonical_url"] = normalized
        result["has_canonical"] = bool(normalized)

    robots = soup.find(
        "meta", attrs={"name": re.compile(r"^(robots|googlebot)$", re.I)}
    )
    if robots:
        directives = robots.get("content", "")
        result["robots_directives"] = [
            item.strip().lower()
            for item in re.split(r"[,;\s]+", directives)
            if item.strip()
        ]
        result["has_robots_meta"] = True

    charset = soup.find("meta", charset=True)
    if not charset:
        charset = soup.find(
            "meta", attrs={"http-equiv": re.compile("content-type", re.I)}
        )
    result["has_charset"] = bool(charset)
    result["page_language"] = (
        soup.html.get("lang", "").strip() if soup.html else ""
    )
    result["has_open_graph"] = bool(
        soup.find("meta", property=re.compile(r"^og:", re.I))
    )
    result["has_twitter_card"] = bool(
        soup.find("meta", attrs={"name": re.compile(r"^twitter:", re.I)})
    )


# =========================================================
# 8. HEADING ANALYSIS
# =========================================================

def _extract_headings(soup, result):
    headings = []
    for level in (1, 2, 3):
        tags = soup.find_all(f"h{level}")
        texts = [_get_text(tag) for tag in tags if _get_text(tag)]
        result[f"h{level}_count"] = len(texts)
        if level == 1:
            result["h1_text"] = texts
        elif level == 2:
            result["h2_text"] = texts
        else:
            result["h3_text"] = texts
        for text in texts:
            headings.append({"level": level, "text": text[:200]})
    result["heading_structure"] = headings
    result["has_single_h1"] = result["h1_count"] == 1


# =========================================================
# 9. IMAGE ANALYSIS
# =========================================================

def _extract_images(soup, result):
    images = soup.find_all("img")
    total = len(images)
    with_alt = 0
    without_alt = 0
    lazy_loaded = 0
    without_dimensions = 0
    modern_formats = set()

    for img in images:
        alt = img.get("alt")
        if alt is not None and str(alt).strip():
            with_alt += 1
        else:
            without_alt += 1
        if img.get("loading", "").lower() == "lazy":
            lazy_loaded += 1
        if not img.get("width") or not img.get("height"):
            without_dimensions += 1
        src = (img.get("src", "") or img.get("data-src", "")).lower()
        for image_format in ("webp", "avif"):
            if f".{image_format}" in src:
                modern_formats.add(image_format)

    for source in soup.find_all("source"):
        srcset = source.get("srcset", "").lower()
        for image_format in ("webp", "avif"):
            if f".{image_format}" in srcset:
                modern_formats.add(image_format)

    result["image_count"] = total
    result["images_with_alt"] = with_alt
    result["images_without_alt"] = without_alt
    result["lazy_loaded_images"] = lazy_loaded
    result["images_without_dimensions"] = without_dimensions
    result["modern_image_formats"] = sorted(modern_formats)
    result["image_alt_coverage"] = round((with_alt / total) * 100, 2) if total else 0


# =========================================================
# 10. SOCIAL MEDIA DETECTION
# =========================================================

def _identify_social_platform(url):
    domain = _get_domain(url)
    for platform, domains in SOCIAL_DOMAINS.items():
        for social_domain in domains:
            if domain == social_domain or domain.endswith("." + social_domain):
                return platform
    return None


def _is_whatsapp_url(url):
    domain = _get_domain(url)
    return any(
        domain == item or domain.endswith("." + item)
        for item in WHATSAPP_DOMAINS
    )


# =========================================================
# 11. LINK ANALYSIS
# =========================================================

def _extract_links(soup, result):
    base_url = result["final_url"]
    base_domain = _get_domain(base_url)
    internal_links = []
    external_links = []
    booking_links = []
    cta_texts = []
    social_profiles = {}
    phone_count = 0
    email_count = 0
    whatsapp_count = 0
    has_contact_page_link = False
    seen_internal = set()
    seen_external = set()

    for anchor in soup.find_all("a", href=True):
        raw_href = anchor.get("href", "").strip()
        if not raw_href:
            continue
        text = _get_text(anchor)[:150]
        href_lower = raw_href.lower()

        if href_lower.startswith("tel:"):
            phone_count += 1
            continue
        if href_lower.startswith("mailto:"):
            email_count += 1
            continue
        if href_lower.startswith(("javascript:", "data:", "#")):
            continue

        full_url = urljoin(base_url, raw_href)
        parsed = urlparse(full_url)
        if parsed.scheme not in ("http", "https"):
            continue
        full_url = urldefrag(full_url).url
        if not full_url:
            continue

        platform = _identify_social_platform(full_url)
        if platform:
            social_profiles.setdefault(platform, [])
            if full_url not in social_profiles[platform]:
                social_profiles[platform].append(full_url)

        if _is_whatsapp_url(full_url):
            whatsapp_count += 1

        combined_text = f"{text} {full_url}".lower()
        if any(word in combined_text for word in CONTACT_KEYWORDS):
            has_contact_page_link = True
        if any(word in text.lower() for word in CTA_KEYWORDS):
            if text and text not in cta_texts:
                cta_texts.append(text)
        if any(word in combined_text for word in BOOKING_KEYWORDS):
            if full_url not in booking_links:
                booking_links.append(full_url)

        link_domain = _get_domain(full_url)
        if link_domain == base_domain:
            if full_url not in seen_internal:
                seen_internal.add(full_url)
                internal_links.append(full_url)
        else:
            if full_url not in seen_external:
                seen_external.add(full_url)
                external_links.append(full_url)

    result["internal_links"] = internal_links[:MAX_LINKS_STORED]
    result["external_links"] = external_links[:MAX_LINKS_STORED]
    result["internal_link_count"] = len(internal_links)
    result["external_link_count"] = len(external_links)
    result["phone_link_count"] = phone_count
    result["email_link_count"] = email_count
    result["whatsapp_link_count"] = whatsapp_count
    result["social_profiles"] = social_profiles
    result["social_links_count"] = sum(len(urls) for urls in social_profiles.values())
    result["has_contact_page_link"] = has_contact_page_link
    result["booking_links"] = booking_links[:20]
    result["has_booking_signals"] = bool(booking_links)
    result["cta_texts"] = cta_texts[:20]
    result["has_cta"] = bool(cta_texts)
    result["has_navigation"] = bool(
        soup.find("nav") or soup.find(attrs={"role": "navigation"})
    )


# =========================================================
# 12. CONTACT AND CONVERSION ANALYSIS
# =========================================================

def _extract_conversion_signals(soup, result):
    forms = soup.find_all("form")
    contact_forms = []
    for form in forms:
        form_text = _get_text(form).lower()
        action = str(form.get("action", "")).lower()
        form_id = str(form.get("id", "")).lower()
        form_class = " ".join(form.get("class", [])).lower()
        combined = " ".join([form_text, action, form_id, form_class])
        has_textarea = bool(form.find("textarea"))
        has_email = bool(form.find("input", attrs={"type": re.compile(r"email", re.I)}))
        has_phone = bool(form.find("input", attrs={"type": re.compile(r"tel", re.I)}))
        has_contact_keyword = any(word in combined for word in CONTACT_KEYWORDS)
        is_newsletter = any(word in combined for word in ("newsletter", "subscribe", "search"))
        if has_contact_keyword or (
            has_textarea and (has_email or has_phone) and not is_newsletter
        ):
            contact_forms.append(form)

    result["contact_form_count"] = len(contact_forms)
    result["has_contact_form"] = bool(contact_forms)
    page_text = _get_text(soup).lower()
    result["has_faq_content"] = bool(
        soup.find(attrs={"class": re.compile(r"faq", re.I)})
        or soup.find(attrs={"id": re.compile(r"faq", re.I)})
        or any(
            phrase in page_text
            for phrase in (
                "frequently asked questions",
                "questions and answers",
                "common questions",
            )
        )
    )
    result["has_faq_signals"] = result["has_faq_content"]


# =========================================================
# 13. STRUCTURED DATA
# =========================================================

def _collect_schema_types(data, types):
    if isinstance(data, dict):
        schema_type = data.get("@type")
        if isinstance(schema_type, str):
            types.add(schema_type.lower().split("/")[-1])
        elif isinstance(schema_type, list):
            for item in schema_type:
                if isinstance(item, str):
                    types.add(item.lower().split("/")[-1])
        for value in data.values():
            _collect_schema_types(value, types)
    elif isinstance(data, list):
        for item in data:
            _collect_schema_types(item, types)


def _extract_structured_data(soup, result):
    scripts = soup.find_all(
        "script", attrs={"type": re.compile(r"application/ld\+json", re.I)}
    )
    schema_types = set()
    valid_count = 0
    for script in scripts:
        raw_json = script.string or script.get_text()
        if not raw_json:
            continue
        try:
            data = json.loads(raw_json)
            valid_count += 1
            _collect_schema_types(data, schema_types)
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
    result["structured_data_count"] = valid_count
    result["structured_data_types"] = sorted(schema_types)
    result["has_faq_schema"] = bool({"faqpage", "qapage"} & schema_types)
    result["has_local_business_schema"] = bool(
        LOCAL_BUSINESS_SCHEMA_TYPES & schema_types
    )


# =========================================================
# 14. CONTENT AND LOCAL SEO
# =========================================================

def _extract_content(soup, result, business_name="", location=""):
    content_soup = BeautifulSoup(str(soup), "html.parser")
    for element in content_soup(["script", "style", "noscript", "svg", "iframe"]):
        element.decompose()
    visible_text = _get_text(content_soup)
    words = re.findall(r"\b[\w'-]+\b", visible_text)
    result["word_count"] = len(words)
    main_element = (
        content_soup.find("main")
        or content_soup.find("article")
        or content_soup.body
    )
    main_text = _get_text(main_element)
    result["main_content_word_count"] = len(re.findall(r"\b[\w'-]+\b", main_text))
    result["visible_text_preview"] = visible_text[:1500]
    text_lower = visible_text.lower()
    if business_name:
        result["business_name_mentioned"] = (
            str(business_name).strip().lower() in text_lower
        )
    location_terms = []
    if location:
        location_terms = [
            item.strip().lower()
            for item in re.split(r"[,|]", str(location))
            if len(item.strip()) > 2
        ]
    result["location_mentions"] = sorted(
        {item for item in location_terms if item in text_lower}
    )
    result["has_address_signals"] = bool(
        content_soup.find("address") or re.search(r"\b\d{6}\b", visible_text)
    )
    result["has_phone_signals"] = bool(
        re.search(
            r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?)?\d{3,5}[\s.-]?\d{4}",
            visible_text,
        )
    )


# =========================================================
# 15. SECURITY HEADERS
# =========================================================

def _extract_security_headers(headers, result):
    present = []
    missing = []
    normalized_headers = {key.lower(): value for key, value in headers.items()}
    for header in SECURITY_HEADERS:
        if normalized_headers.get(header):
            present.append(header)
        else:
            missing.append(header)
    result["security_headers_present"] = present
    result["security_headers_missing"] = missing


# =========================================================
# 16. ROBOTS.TXT AND SITEMAP
# =========================================================

def _check_robots_and_sitemap(session, result):
    parsed = urlparse(result["final_url"])
    origin = f"{parsed.scheme}://{parsed.netloc}"
    robots_url = urljoin(origin, "/robots.txt")
    result["robots_txt_url"] = robots_url
    robots_status = _check_endpoint(session, robots_url)
    result["robots_txt_status"] = robots_status
    sitemap_candidates = [urljoin(origin, "/sitemap.xml")]

    if robots_status == "available":
        response = None
        try:
            if _is_public_url(robots_url):
                response = session.get(
                    robots_url, timeout=PROBE_TIMEOUT, allow_redirects=False
                )
                if response.status_code == 200:
                    for line in response.text.splitlines():
                        if line.lower().startswith("sitemap:"):
                            sitemap_url = _normalize_url(
                                line.split(":", 1)[1].strip()
                            )
                            if sitemap_url and sitemap_url not in sitemap_candidates:
                                sitemap_candidates.append(sitemap_url)
        except requests.exceptions.RequestException:
            pass
        finally:
            if response is not None:
                response.close()

    checked_urls = []
    for sitemap_url in sitemap_candidates[:MAX_SITEMAPS_CHECKED]:
        status = _check_endpoint(session, sitemap_url)
        checked_urls.append({"url": sitemap_url, "status": status})
        if status == "available":
            result["sitemap_status"] = "available"
            result["sitemap_urls"] = checked_urls
            return

    result["sitemap_urls"] = checked_urls
    if checked_urls and all(item["status"] == "not_found" for item in checked_urls):
        result["sitemap_status"] = "not_found"
    elif any(item["status"] == "redirected" for item in checked_urls):
        result["sitemap_status"] = "redirected"
    else:
        result["sitemap_status"] = "could_not_confirm"


# =========================================================
# 17. INTERNAL LINK CHECKS
# =========================================================

def _check_internal_links(session, result):
    base_url = result["final_url"]
    links = result["internal_links"]
    checked = 0
    broken = []
    candidates = []
    for link in links:
        if not _same_host(link, base_url):
            continue
        if link.rstrip("/") == base_url.rstrip("/"):
            continue
        if link not in candidates:
            candidates.append(link)
        if len(candidates) >= MAX_BROKEN_LINK_CHECKS:
            break

    for link in candidates:
        response = None
        try:
            if not _is_public_url(link):
                continue
            response = session.get(
                link, timeout=PROBE_TIMEOUT, stream=True, allow_redirects=False
            )
            checked += 1
            status = response.status_code
            if status >= 400:
                broken.append({
                    "url": link,
                    "status_code": status,
                    "reason": f"HTTP {status}",
                })
        except requests.exceptions.RequestException:
            checked += 1
            broken.append({
                "url": link,
                "status_code": None,
                "reason": "Could not access the link",
            })
        finally:
            if response is not None:
                response.close()

    result["links_checked"] = checked
    result["broken_internal_links"] = broken
    result["broken_internal_link_count"] = len(broken)


# =========================================================
# 18. AUDIT WARNINGS
# =========================================================

def _generate_warnings(result):
    warnings = []
    if result.get("content_truncated"):
        warnings.append("HTML exceeded the audit size limit. Some checks may be incomplete.")
    if result.get("has_viewport_meta") is False:
        warnings.append("A viewport meta tag was not detected.")
    if result.get("title_missing"):
        warnings.append("The page title was not detected.")
    if result.get("meta_description_missing"):
        warnings.append("The meta description was not detected.")
    if result.get("h1_count") == 0:
        warnings.append("No H1 heading was detected.")
    elif (result.get("h1_count") or 0) > 1:
        warnings.append("Multiple H1 headings were detected. Review the heading structure.")
    if (result.get("images_without_alt") or 0) > 0:
        warnings.append("Some images do not have alt attributes.")
    if (result.get("broken_internal_link_count") or 0) > 0:
        warnings.append("Some sampled internal links returned errors or could not be accessed.")
    if result.get("has_local_business_schema") is False:
        warnings.append(
            "Local business structured data was not detected in the inspected homepage."
        )
    if (
        result.get("has_contact_form") is False
        and result.get("has_contact_page_link") is False
    ):
        warnings.append("No contact form or contact page link was detected.")
    if result.get("https") is False:
        warnings.append("The final website URL does not use HTTPS.")
    if result.get("robots_txt_status") == "not_found":
        warnings.append("robots.txt was not found at the website root.")
    if result.get("sitemap_status") == "not_found":
        warnings.append("No sitemap was found at the checked sitemap locations.")
    result["warnings"] = warnings
    result["audit_warnings"] = warnings


# =========================================================
# 19. MAIN WEBSITE AUDIT
# =========================================================

def audit_website(url, business_name="", location=""):
    normalized_url = _normalize_url(url)
    if not normalized_url:
        result = _base_result(str(url or ""))
        return _set_failure(
            result, "invalid_url", "The supplied website URL is invalid."
        )

    result = _base_result(normalized_url)
    if not _is_public_url(normalized_url):
        return _set_failure(
            result,
            "unsafe_destination",
            "The website does not resolve to a public destination.",
            dns_failed=True,
        )

    session = _safe_session()
    response = None
    try:
        (response, html_content, elapsed, truncated) = _fetch_page(session, normalized_url)
        result["http_status"] = response.status_code
        result["final_url"] = response.url or normalized_url
        result["redirected"] = (
            result["final_url"].rstrip("/") != normalized_url.rstrip("/")
        )
        result["response_time_seconds"] = elapsed
        result["html_size_bytes"] = len(html_content)
        result["content_truncated"] = truncated
        result["content_type"] = response.headers.get("Content-Type", "")
        result["https"] = result["final_url"].startswith("https://")
        _extract_security_headers(response.headers, result)

        if "html" not in result["content_type"].lower():
            return _set_failure(
                result,
                "unsupported_content_type",
                "The URL did not return an HTML page.",
            )
        if not html_content:
            return _set_failure(
                result,
                "empty_response",
                "The website returned an empty HTML response.",
            )

        encoding = response.encoding or "utf-8"
        try:
            html = html_content.decode(encoding, errors="replace")
        except (LookupError, UnicodeDecodeError):
            html = html_content.decode("utf-8", errors="replace")

        soup = BeautifulSoup(html, "html.parser")
        _extract_meta_information(soup, result)
        _extract_headings(soup, result)
        _extract_images(soup, result)
        _extract_links(soup, result)
        _extract_conversion_signals(soup, result)
        _extract_structured_data(soup, result)
        _extract_content(
            soup, result, business_name=business_name, location=location
        )

        response.close()
        response = None

        _check_robots_and_sitemap(session, result)
        _check_internal_links(session, result)
        _generate_warnings(result)

        result["fetch_success"] = True
        result["audit_status"] = "success"
        result["user_message"] = (
            "Website successfully accessed and audited. "
            "This is an automated homepage-only audit; some checks may be incomplete."
        )
        return result

    except UnsafeDestinationError as exc:
        return _set_failure(result, "unsafe_destination", str(exc), dns_failed=True)
    except requests.exceptions.Timeout as exc:
        return _set_failure(result, "timeout", f"The website request timed out: {exc}")
    except requests.exceptions.SSLError as exc:
        return _set_failure(result, "ssl_error", f"SSL connection error: {exc}")
    except requests.exceptions.TooManyRedirects as exc:
        return _set_failure(result, "too_many_redirects", str(exc))
    except requests.exceptions.HTTPError as exc:
        error_response = getattr(exc, "response", None)
        status_code = None
        if error_response is not None:
            status_code = error_response.status_code
            error_response.close()
        return _set_failure(
            result, "http_error", str(exc), status_code=status_code
        )
    except requests.exceptions.ConnectionError as exc:
        return _set_failure(result, "connection_error", str(exc))
    except ValueError as exc:
        return _set_failure(result, "validation_error", str(exc))
    except requests.exceptions.RequestException as exc:
        return _set_failure(result, "request_error", str(exc))
    except Exception as exc:
        return _set_failure(result, "unexpected_error", str(exc))
    finally:
        if response is not None:
            response.close()
        session.close()