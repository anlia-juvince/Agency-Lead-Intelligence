
import ipaddress
import re
import socket
import requests

from urllib.parse import urlparse, urljoin, urldefrag
from bs4 import BeautifulSoup


# =========================================================
# 1. CONFIGURATION
# =========================================================

USER_AGENT = (
    "AgencyLeadIntelligenceBot/3.0 "
    "(public business profile discovery)"
)

REQUEST_TIMEOUT = (5, 15)

MAX_HTML_SIZE = 1_000_000
MAX_PAGES_TO_INSPECT = 4
MAX_REDIRECTS = 5

SOCIAL_PLATFORMS = {
    "instagram": ["instagram.com"],
    "facebook": ["facebook.com", "fb.com"],
    "youtube": ["youtube.com", "youtu.be"],
    "linkedin": ["linkedin.com"],
    "tiktok": ["tiktok.com"],
    "x": ["x.com", "twitter.com"],
}

PAGE_KEYWORDS = [
    "contact",
    "about",
    "connect",
    "follow",
    "social",
]

GENERIC_PATHS = {
    "instagram": {
        "about", "explore", "accounts", "direct",
        "reels", "stories", "p",
    },
    "facebook": {
        "about", "watch", "groups", "events",
        "marketplace", "login", "share",
    },
    "youtube": {
        "about", "feed", "results", "shorts",
        "playlist", "watch",
    },
    "linkedin": {
        "jobs", "learning", "feed", "login",
        "pulse",
    },
    "tiktok": {
        "explore", "about", "login", "tag",
    },
    "x": {
        "explore", "search", "home", "login",
        "intent",
    },
}

SOCIAL_VERIFICATION_MESSAGE = (
    "A public social profile URL was found. "
    "Business ownership and account activity "
    "have not been independently verified."
)


class SocialDiscoveryError(RuntimeError):
    """Raised when social profile discovery fails."""
    pass


class UnsafeDestinationError(ValueError):
    """Raised when a URL resolves to a non-public destination."""
    pass


# =========================================================
# 2. WEBSITE URL VALIDATION
# =========================================================

def normalize_website(url):
    """
    Normalize and validate an HTTP or HTTPS website URL.

    Rejects unsupported schemes, credentials, malformed
    ports, whitespace and protocol-relative URLs.
    """

    if not isinstance(url, str):
        return ""

    url = url.strip()

    if not url or len(url) > 2000:
        return ""

    if any(character.isspace() for character in url):
        return ""

    if any(ord(character) < 32 for character in url):
        return ""

    if url.startswith("//"):
        return ""

    hostname_with_port = bool(
        re.match(
            r"^[A-Za-z0-9.-]+:\d+(?:/|$)",
            url,
        )
    )

    if (
        re.match(
            r"^[A-Za-z][A-Za-z0-9+.-]*:",
            url,
        )
        and not url.lower().startswith(
            ("http://", "https://")
        )
        and not hostname_with_port
    ):
        return ""

    if not url.lower().startswith(
        ("https://", "http://")
    ):
        url = "https://" + url

    try:
        parsed = urlparse(url)

        if (
            parsed.scheme.lower() not in ("https", "http")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            return ""

        _ = parsed.port

        return url

    except (ValueError, TypeError):
        return ""


# =========================================================
# 3. PUBLIC DESTINATION VALIDATION
# =========================================================

def _is_public_url(url):
    """
    Reject localhost, private, reserved and non-public
    network destinations.

    Production deployments should additionally restrict
    outbound network access to protect against DNS rebinding.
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

        try:
            ip = ipaddress.ip_address(hostname)
            return ip.is_global

        except ValueError:
            pass

        port = parsed.port or (
            443 if parsed.scheme == "https" else 80
        )

        addresses = socket.getaddrinfo(
            hostname,
            port,
            type=socket.SOCK_STREAM,
        )

        if not addresses:
            return False

        for address in addresses:

            ip = ipaddress.ip_address(
                address[4][0]
            )

            if not ip.is_global:
                return False

        return True

    except (ValueError, OSError, socket.gaierror):
        return False


# =========================================================
# 4. SOCIAL URL IDENTIFICATION
# =========================================================

def identify_platform(url):
    """Identify the social platform from a URL."""

    try:
        hostname = (
            urlparse(url).hostname or ""
        ).lower().rstrip(".")

    except (ValueError, TypeError):
        return None

    if hostname.startswith("www."):
        hostname = hostname[4:]

    for platform, domains in SOCIAL_PLATFORMS.items():

        for domain in domains:

            if (
                hostname == domain
                or hostname.endswith("." + domain)
            ):
                return platform

    return None


def is_valid_social_url(url):
    """
    Check whether a social URL has a plausible public
    profile path.

    This is URL validation only. It does not establish
    business ownership, authenticity or account activity.
    """

    try:
        parsed = urlparse(url)

        if (
            parsed.scheme.lower() not in ("https", "http")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            return False

        _ = parsed.port

        platform = identify_platform(url)

        if not platform:
            return False

        segments = [
            segment.lower()
            for segment in parsed.path.strip("/").split("/")
            if segment
        ]

        if not segments:
            return False

        first_segment = segments[0]

        if first_segment in GENERIC_PATHS.get(
            platform, set()
        ):
            return False

        if platform in ("instagram", "tiktok", "x"):

            if len(segments) != 1:
                return False

            if (
                first_segment.startswith("@")
                and platform != "tiktok"
            ):
                return False

            if first_segment.startswith("#"):
                return False

        elif platform == "facebook":

            if len(segments) > 2:
                return False

        elif platform == "youtube":

            path = parsed.path.strip("/")

            valid_channel_path = (
                path.startswith("@")
                or path.startswith("channel/")
                or path.startswith("c/")
                or path.startswith("user/")
            )

            if not valid_channel_path:
                return False

            if path.startswith("@") and len(path) <= 1:
                return False

        elif platform == "linkedin":

            if len(segments) < 2:
                return False

            if first_segment not in {
                "company",
                "in",
                "school",
            }:
                return False

        return True

    except (ValueError, AttributeError, TypeError):
        return False


# =========================================================
# 5. PROFILE RESULT STRUCTURE
# =========================================================

def _empty_profile():

    return {
        "url": None,
        "urls": [],
        "url_sources": {},
        "status": "not_found",
        "source": None,
        "sources": [],
        "verification": "Not verified",
        "evidence": None,
    }


def _create_profiles():

    return {
        platform: _empty_profile()
        for platform in SOCIAL_PLATFORMS
    }


def _add_profile(
    profiles,
    platform,
    url,
    source,
):
    """Add a discovered profile without duplication."""

    if platform not in profiles:
        return

    if not is_valid_social_url(url):
        return

    profile = profiles[platform]

    if url not in profile["urls"]:
        profile["urls"].append(url)

    profile["url_sources"].setdefault(
        url,
        [],
    )

    if source not in profile["url_sources"][url]:
        profile["url_sources"][url].append(source)

    if not profile["url"]:
        profile["url"] = url

    if source not in profile["sources"]:
        profile["sources"].append(source)

    profile["status"] = "found_but_not_verified"

    profile["source"] = profile["sources"][0]

    profile["verification"] = SOCIAL_VERIFICATION_MESSAGE

    profile["evidence"] = (
        "The profile URL was found in publicly accessible "
        "business website content or metadata."
    )


def _merge_profiles(target, source):
    """
    Merge profile URLs and discovery sources.

    Each URL retains its own source information.
    """

    for platform in SOCIAL_PLATFORMS:

        source_profile = source.get(platform, {})
        target_profile = target.get(platform)

        if not target_profile:
            continue

        source_urls = source_profile.get("urls", [])

        for url in source_urls:

            if not is_valid_social_url(url):
                continue

            if url not in target_profile["urls"]:
                target_profile["urls"].append(url)

            url_sources = source_profile.get(
                "url_sources", {}
            ).get(url, [])

            target_profile["url_sources"].setdefault(
                url,
                [],
            )

            for source_name in url_sources:

                if source_name not in target_profile["url_sources"][url]:
                    target_profile["url_sources"][url].append(
                        source_name
                    )

        for source_name in source_profile.get(
            "sources", []
        ):

            if source_name not in target_profile["sources"]:
                target_profile["sources"].append(
                    source_name
                )

        if (
            not target_profile["url"]
            and source_profile.get("url")
        ):
            target_profile["url"] = source_profile["url"]

        if target_profile["urls"]:

            target_profile["status"] = (
                "found_but_not_verified"
            )

            target_profile["source"] = (
                target_profile["sources"][0]
                if target_profile["sources"]
                else None
            )

            target_profile["verification"] = (
                SOCIAL_VERIFICATION_MESSAGE
            )

            target_profile["evidence"] = (
                "The profile URL was found in publicly "
                "accessible business website content "
                "or metadata."
            )


# =========================================================
# 6. SOCIAL LINK EXTRACTION
# =========================================================

def _extract_social_links(soup, base_url):

    profiles = _create_profiles()

    for link in soup.find_all("a", href=True):

        href = link.get("href", "").strip()

        if not href:
            continue

        absolute_url = urljoin(base_url, href)

        absolute_url, _ = urldefrag(absolute_url)

        platform = identify_platform(absolute_url)

        if not platform:
            continue

        if not is_valid_social_url(absolute_url):
            continue

        _add_profile(
            profiles,
            platform,
            absolute_url,
            "official_website_link",
        )

    return profiles


# =========================================================
# 7. WEBSITE METADATA DISCOVERY
# =========================================================

def _extract_metadata_profiles(soup, base_url):
    """
    Extract social profile URLs from public website metadata.

    Supported:
    - og:see_also
    - twitter:site

    twitter:creator is excluded because it may identify
    an individual rather than the business.
    """

    profiles = _create_profiles()

    metadata_attributes = [
        ("property", "og:see_also"),
        ("name", "twitter:site"),
    ]

    for attribute, value in metadata_attributes:

        tags = soup.find_all(
            "meta",
            attrs={attribute: value},
        )

        for tag in tags:

            content = (
                tag.get("content") or ""
            ).strip()

            if not content:
                continue

            if value == "twitter:site" and content.startswith("@"):

                handle = content[1:].strip()

                if not re.fullmatch(
                    r"[A-Za-z0-9_]{1,15}",
                    handle,
                ):
                    continue

                absolute_url = f"https://x.com/{handle}"

            else:

                if content.startswith("@"):
                    continue

                absolute_url = urljoin(
                    base_url,
                    content,
                )

            absolute_url, _ = urldefrag(absolute_url)

            platform = identify_platform(absolute_url)

            if not platform:
                continue

            if not is_valid_social_url(absolute_url):
                continue

            _add_profile(
                profiles,
                platform,
                absolute_url,
                "website_metadata",
            )

    return profiles


# =========================================================
# 8. FIND RELEVANT INTERNAL PAGES
# =========================================================

def _find_relevant_pages(soup, base_url):
    """
    Find relevant pages on the same website.

    Examples:
    - About
    - Contact
    - Social
    - Follow us
    """

    pages = []

    try:
        base_host = (
            urlparse(base_url).hostname or ""
        ).lower()

    except (ValueError, TypeError):
        return pages

    for link in soup.find_all("a", href=True):

        href = link.get("href", "").strip()

        text = (
            link.get_text(" ", strip=True) or ""
        ).lower()

        if not href:
            continue

        combined = (href + " " + text).lower()

        if not any(
            keyword in combined
            for keyword in PAGE_KEYWORDS
        ):
            continue

        absolute_url = urljoin(base_url, href)

        absolute_url, _ = urldefrag(absolute_url)

        try:
            parsed = urlparse(absolute_url)

            link_host = (
                parsed.hostname or ""
            ).lower()

        except (ValueError, TypeError):
            continue

        if link_host != base_host:
            continue

        if parsed.scheme.lower() not in ("http", "https"):
            continue

        if not normalize_website(absolute_url):
            continue

        if absolute_url not in pages:
            pages.append(absolute_url)

        if len(pages) >= MAX_PAGES_TO_INSPECT - 1:
            break

    return pages


# =========================================================
# 9. SAFE WEBSITE PAGE FETCHING
# =========================================================

def _fetch_page(session, url):
    """
    Fetch limited public HTML.

    Each redirect destination is validated before access.
    """

    current_url = normalize_website(url)

    if not current_url:
        return None, None, "Invalid website URL"

    for redirect_count in range(MAX_REDIRECTS + 1):

        if not _is_public_url(current_url):
            return None, None, "Non-public destination"

        response = None

        try:

            response = session.get(
                current_url,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                stream=True,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml",
                },
            )

            if response.status_code in (
                301, 302, 303, 307, 308
            ):

                location = response.headers.get("Location")

                if not location:
                    return (
                        None,
                        None,
                        "Redirect location missing",
                    )

                if redirect_count >= MAX_REDIRECTS:
                    return (
                        None,
                        None,
                        "Too many redirects",
                    )

                next_url = normalize_website(
                    urljoin(current_url, location)
                )

                if not next_url:
                    return (
                        None,
                        None,
                        "Invalid redirect URL",
                    )

                if not _is_public_url(next_url):
                    return (
                        None,
                        None,
                        "Unsafe redirect destination",
                    )

                current_url = next_url
                continue

            if not response.ok:
                return (
                    None,
                    None,
                    f"HTTP {response.status_code}",
                )

            content_type = response.headers.get(
                "Content-Type", ""
            ).lower()

            if (
                content_type
                and "html" not in content_type
                and "xhtml" not in content_type
            ):
                return (
                    None,
                    None,
                    "Non-HTML response",
                )

            content = bytearray()

            for chunk in response.iter_content(
                chunk_size=16384
            ):

                if not chunk:
                    continue

                remaining = MAX_HTML_SIZE - len(content)

                if remaining <= 0:
                    break

                content.extend(chunk[:remaining])

                if len(content) >= MAX_HTML_SIZE:
                    break

            if not content:
                return (
                    None,
                    None,
                    "Empty HTML response",
                )

            return (
                bytes(content),
                current_url,
                None,
            )

        except requests.exceptions.Timeout:
            return (
                None,
                None,
                "Request timed out",
            )

        except requests.exceptions.RequestException as exc:
            return (
                None,
                None,
                str(exc)[:250],
            )

        finally:

            if response is not None:
                response.close()

    return None, None, "Too many redirects"


# =========================================================
# 10. DISCOVERY SUMMARY
# =========================================================

def _update_summary(result):

    profiles = result["profiles"]

    result["profiles_found"] = sum(
        1
        for profile in profiles.values()
        if profile["url"]
    )

    summary = {
        "verified": 0,
        "found_but_not_verified": 0,
        "not_found": 0,
        "could_not_access": 0,
    }

    for profile in profiles.values():

        status = profile["status"]

        if status in summary:
            summary[status] += 1

    result["verification_summary"] = summary


# =========================================================
# 11. INITIAL RESULT
# =========================================================

def _initial_result(
    business_name,
    location,
    website_url,
):

    return {
        "business_name": business_name,
        "location": location,
        "website_url": website_url,

        "discovery_status": "not_started",

        "discovery_method": (
            "official_website_link_inspection"
        ),

        "profiles": _create_profiles(),

        "profiles_found": 0,

        "platforms_checked": list(
            SOCIAL_PLATFORMS.keys()
        ),

        "verification_summary": {
            "verified": 0,
            "found_but_not_verified": 0,
            "not_found": 0,
            "could_not_access": 0,
        },

        "warnings": [],

        "pages_inspected": [],
        "pages_inspected_count": 0,

        "discovery_limitations": [
            "Only the supplied business website is inspected.",
            "Search engines and social platforms are not independently searched.",
            "Profile ownership is not independently verified.",
            "Private follower counts and engagement metrics are not collected.",
            "A profile not found on the website may still exist.",
        ],
    }


# =========================================================
# 12. MAIN SOCIAL DISCOVERY
# =========================================================

def discover_social_profiles(
    business_name: str,
    location: str = "",
    website_url: str = None,
) -> dict:

    """
    Discover public social profile links from a business website.

    Inspection:
    1. Homepage social links.
    2. Public website metadata.
    3. Relevant About, Contact and Social pages.

    This function does not independently search the web.

    A discovered profile is NOT automatically verified.
    """

    result = _initial_result(
        business_name,
        location,
        website_url,
    )

    normalized_url = normalize_website(website_url)

    # -----------------------------------------------------
    # NO WEBSITE AVAILABLE
    # -----------------------------------------------------

    if not normalized_url:

        result["discovery_status"] = "could_not_access"

        result["warnings"].append(
            "No valid business website URL was supplied. "
            "Website-based social discovery could not be performed."
        )

        for profile in result["profiles"].values():
            profile["status"] = "could_not_access"

        _update_summary(result)

        return result

    result["website_url"] = normalized_url

    # -----------------------------------------------------
    # INITIAL WEBSITE SECURITY CHECK
    # -----------------------------------------------------

    if not _is_public_url(normalized_url):

        result["discovery_status"] = "could_not_access"

        result["warnings"].append(
            "The website URL does not resolve to an approved "
            "public destination."
        )

        for profile in result["profiles"].values():
            profile["status"] = "could_not_access"

        _update_summary(result)

        return result

    session = requests.Session()

    session.headers.update({
        "User-Agent": USER_AGENT,
    })

    try:

        # =================================================
        # STEP 1: INSPECT HOMEPAGE
        # =================================================

        html, final_url, error = _fetch_page(
            session,
            normalized_url,
        )

        if error:

            result["discovery_status"] = "could_not_access"

            result["warnings"].append(
                f"Homepage could not be inspected: {error}."
            )

            for profile in result["profiles"].values():
                profile["status"] = "could_not_access"

            _update_summary(result)

            return result

        homepage = BeautifulSoup(
            html,
            "html.parser",
        )

        result["website_url"] = final_url

        result["pages_inspected"].append(final_url)

        # Homepage social links.

        homepage_profiles = _extract_social_links(
            homepage,
            final_url,
        )

        # Homepage metadata.

        metadata_profiles = _extract_metadata_profiles(
            homepage,
            final_url,
        )

        _merge_profiles(
            result["profiles"],
            homepage_profiles,
        )

        _merge_profiles(
            result["profiles"],
            metadata_profiles,
        )

        # =================================================
        # STEP 2: FIND RELEVANT WEBSITE PAGES
        # =================================================

        relevant_pages = _find_relevant_pages(
            homepage,
            final_url,
        )

        # =================================================
        # STEP 3: INSPECT RELEVANT WEBSITE PAGES
        # =================================================

        for page_url in relevant_pages:

            page_html, page_final_url, page_error = (
                _fetch_page(
                    session,
                    page_url,
                )
            )

            if page_error:

                result["warnings"].append(
                    "A relevant internal website page "
                    f"could not be inspected: {page_error}."
                )

                continue

            page_soup = BeautifulSoup(
                page_html,
                "html.parser",
            )

            if page_final_url not in result["pages_inspected"]:
                result["pages_inspected"].append(
                    page_final_url
                )

            page_profiles = _extract_social_links(
                page_soup,
                page_final_url,
            )

            page_metadata = _extract_metadata_profiles(
                page_soup,
                page_final_url,
            )

            _merge_profiles(
                result["profiles"],
                page_profiles,
            )

            _merge_profiles(
                result["profiles"],
                page_metadata,
            )

        # =================================================
        # STEP 4: FINALIZE DISCOVERY
        # =================================================

        result["pages_inspected_count"] = len(
            result["pages_inspected"]
        )

        _update_summary(result)

        result["discovery_status"] = "success"

        if result["profiles_found"] == 0:

            result["warnings"].append(
                "No public social profile links were found "
                "on the inspected website pages. This does not "
                "prove that the business has no social accounts."
            )

        return result

    except requests.exceptions.Timeout:

        result["discovery_status"] = "could_not_access"

        result["warnings"].append(
            "The business website request timed out."
        )

    except requests.exceptions.RequestException as exc:

        result["discovery_status"] = "could_not_access"

        result["warnings"].append(
            f"Website request failed: {str(exc)[:300]}"
        )

    except Exception as exc:

        result["discovery_status"] = "error"

        result["warnings"].append(
            f"Unexpected discovery error: {str(exc)[:300]}"
        )

    finally:

        session.close()

    # Only mark profiles as inaccessible if the homepage
    # itself could not be inspected.
    if not result["pages_inspected"]:

        for profile in result["profiles"].values():

            if profile["status"] == "not_found":
                profile["status"] = "could_not_access"

    result["pages_inspected_count"] = len(
        result["pages_inspected"]
    )

    _update_summary(result)

    return result
