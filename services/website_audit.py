
import re
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup


USER_AGENT = (
    "AgencyLeadIntelligenceBot/1.0 "
    "(website audit; respectful public-page fetch)"
)

REQUEST_TIMEOUT = 15
MAX_HTML_SIZE = 2_000_000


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

        # Validate the port if one is supplied.
        _ = parsed.port

        return url

    except ValueError:
        return ""


def _base_result(url: str) -> dict:
    """Create the standard audit result structure."""
    return {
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
    }


def _detect_dns_error(exc: Exception) -> bool:
    """Check whether a connection error was caused by DNS resolution."""
    error_text = str(exc).lower()

    dns_indicators = [
        "nameresolutionerror",
        "failed to resolve",
        "getaddrinfo failed",
        "non-existent domain",
        "temporary failure in name resolution",
        "name or service not known",
        "nodename nor servname provided",
    ]

    return any(term in error_text for term in dns_indicators)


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


def audit_website(url: str) -> dict:
    """
    Fetch and inspect one public homepage.

    Detects DNS, connection, timeout and HTTP errors.
    Never bypasses website access controls.
    """

    normalized = _normalize_url(url)

    # 1. No website URL supplied.
    if not url or not str(url).strip():
        result = _base_result("")
        return _set_failure(
            result,
            "not_provided",
            "missing_url",
            "No website URL was supplied. Website auditing was skipped.",
        )

    # 2. Invalid URL.
    if not normalized:
        result = _base_result(str(url))
        return _set_failure(
            result,
            "invalid_url",
            "invalid_url",
            "The supplied website URL is invalid. Please verify the URL.",
        )

    result = _base_result(normalized)

    try:
        response = requests.get(
            normalized,
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT,
            allow_redirects=True,
        )

        result["http_status"] = response.status_code
        result["final_url"] = response.url
        result["redirected"] = response.url != normalized
        result["https"] = response.url.startswith("https://")

        # 3. HTTP errors.
        response.raise_for_status()

        # 4. Check whether the response contains HTML.
        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if content_type and "html" not in content_type:
            return _set_failure(
                result,
                "non_html",
                "non_html_response",
                "The website responded, but the homepage did not return HTML.",
                f"Received Content-Type: {content_type}",
            )

        # 5. Parse website HTML.
        soup = BeautifulSoup(
            response.text[:MAX_HTML_SIZE],
            "html.parser",
        )

        result["fetch_success"] = True
        result["audit_status"] = "success"
        result["user_message"] = "Website audit completed successfully."

        # Page title.
        if soup.title:
            result["title"] = soup.title.get_text(
                " ", strip=True
            )[:300]

        # Meta description.
        description = soup.find(
            "meta",
            attrs={"name": re.compile("^description$", re.I)},
        )

        if description:
            result["meta_description"] = (
                description.get("content") or ""
            ).strip()[:500]

        # Heading analysis.
        h1s = soup.find_all("h1")

        result["h1_count"] = len(h1s)
        result["h1_text"] = [
            h.get_text(" ", strip=True)[:150]
            for h in h1s[:5]
        ]

        result["h2_count"] = len(soup.find_all("h2"))

        # Mobile viewport.
        result["has_viewport_meta"] = soup.find(
            "meta",
            attrs={"name": re.compile("^viewport$", re.I)},
        ) is not None

        # Contact form and contact links.
        result["has_contact_form"] = any(
            "contact" in " ".join([
                str(form.get("action", "")),
                str(form.get("id", "")),
                str(form.get("class", "")),
            ]).lower()
            for form in soup.find_all("form")
        ) or any(
            "contact" in (
                a.get_text(" ", strip=True)
                + " "
                + str(a.get("href", ""))
            ).lower()
            for a in soup.find_all("a")
        )

        # FAQ signals.
        text_lower = soup.get_text(
            " ", strip=True
        ).lower()

        result["has_faq_signals"] = any(
            phrase in text_lower
            for phrase in [
                "frequently asked questions",
                " faqs",
                "faq",
            ]
        )

        # Image analysis.
        images = soup.find_all("img")

        result["image_count"] = len(images)

        result["images_without_alt"] = sum(
            1
            for img in images
            if not (img.get("alt") or "").strip()
        )

        # Internal and external links.
        host = urlparse(response.url).hostname.lower()

        for link in soup.find_all("a", href=True):
            href = link["href"].strip()

            if href.startswith((
                "mailto:",
                "tel:",
                "javascript:",
                "#",
            )):
                continue

            parsed = urlparse(href)
            link_host = (parsed.hostname or host).lower()

            if link_host == host or link_host.endswith("." + host):
                result["internal_link_count"] += 1

            elif parsed.scheme in ("http", "https") or parsed.netloc:
                result["external_link_count"] += 1

        # Word count.
        result["word_count"] = len(text_lower.split())

        return result

    # 6. Timeout errors.
    except requests.exceptions.Timeout as exc:
        return _set_failure(
            result,
            "timeout",
            "timeout",
            "The website took too long to respond. "
            "The audit could not be completed.",
            str(exc)[:500],
        )

    # 7. SSL errors.
    except requests.exceptions.SSLError as exc:
        return _set_failure(
            result,
            "ssl_error",
            "ssl_error",
            "A secure connection to the website could not be established.",
            str(exc)[:500],
        )

    # 8. HTTP status errors.
    except requests.exceptions.HTTPError as exc:
        status_code = (
            exc.response.status_code
            if exc.response is not None
            else result["http_status"]
        )

        result["http_status"] = status_code

        if status_code == 403:
            message = (
                "The website denied the audit request (HTTP 403). "
                "Its content could not be inspected."
            )
        elif status_code == 404:
            message = (
                "The requested homepage was not found (HTTP 404)."
            )
        elif status_code and status_code >= 500:
            message = (
                "The website server returned an error. "
                "The audit could not be completed."
            )
        else:
            message = (
                f"The website returned an HTTP error "
                f"(status {status_code})."
            )

        return _set_failure(
            result,
            "http_error",
            "http_error",
            message,
            str(exc)[:500],
        )

    # 9. DNS and other connection errors.
    except requests.exceptions.ConnectionError as exc:
        if _detect_dns_error(exc):
            return _set_failure(
                result,
                "dns_error",
                "dns_error",
                "The website domain could not be resolved. "
                "The domain may be unavailable or its DNS "
                "records may be incorrectly configured. "
                "The website audit could not be completed.",
                str(exc)[:500],
            )

        return _set_failure(
            result,
            "connection_error",
            "connection_error",
            "A connection to the website could not be established.",
            str(exc)[:500],
        )

    # 10. Other request errors.
    except requests.RequestException as exc:
        return _set_failure(
            result,
            "request_error",
            "request_error",
            "An unexpected error occurred while accessing the website.",
            str(exc)[:500],
        )
