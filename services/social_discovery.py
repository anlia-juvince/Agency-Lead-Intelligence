
import re
import requests

from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup


USER_AGENT = (
    "AgencyLeadIntelligenceBot/2.0 "
    "(public business profile discovery)"
)

REQUEST_TIMEOUT = 15

SOCIAL_PLATFORMS = {
    "instagram": [
        "instagram.com",
    ],
    "facebook": [
        "facebook.com",
        "fb.com",
    ],
    "youtube": [
        "youtube.com",
        "youtu.be",
    ],
    "linkedin": [
        "linkedin.com",
    ],
    "tiktok": [
        "tiktok.com",
    ],
}


class SocialDiscoveryError(RuntimeError):
    """Raised when social profile discovery fails."""
    pass


def normalize_website(url: str) -> str:
    """Normalize and validate a business website URL."""

    if not url or not isinstance(url, str):
        return ""

    url = url.strip()

    if not url.startswith(("https://", "http://")):
        url = "https://" + url

    try:
        parsed = urlparse(url)

        if (
            parsed.scheme not in ("https", "http")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            return ""

        return url

    except ValueError:
        return ""


def identify_platform(url: str):
    """Identify the social media platform from a URL."""

    try:
        hostname = (urlparse(url).hostname or "").lower()
    except ValueError:
        return None

    if hostname.startswith("www."):
        hostname = hostname[4:]

    for platform, domains in SOCIAL_PLATFORMS.items():
        for domain in domains:
            if hostname == domain or hostname.endswith("." + domain):
                return platform

    return None


def is_valid_social_url(url: str) -> bool:
    """Reject non-profile and invalid social URLs."""

    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("https", "http"):
            return False

        if not parsed.hostname:
            return False

        if parsed.username or parsed.password:
            return False

        platform = identify_platform(url)

        if not platform:
            return False

        path = parsed.path.strip("/").lower()

        if not path:
            return False

        # Ignore generic platform pages.
        ignored_paths = {
            "instagram": ["", "about", "explore", "accounts"],
            "facebook": ["", "about", "watch", "groups", "events"],
            "youtube": ["", "about", "feed", "results"],
            "linkedin": ["", "company", "jobs", "learning"],
            "tiktok": ["", "explore", "about"],
        }

        if path in ignored_paths.get(platform, []):
            return False

        return True

    except (ValueError, AttributeError):
        return False


def _empty_profile():
    """Create a consistent profile result."""

    return {
        "url": None,
        "status": "not_found",
        "source": None,
        "verification": "not_verified",
    }


def _extract_social_links(soup, base_url):
    """Find public social media links on a business website."""

    profiles = {
        platform: _empty_profile()
        for platform in SOCIAL_PLATFORMS
    }

    for link in soup.find_all("a", href=True):

        href = link.get("href", "").strip()

        if not href:
            continue

        absolute_url = urljoin(base_url, href)

        platform = identify_platform(absolute_url)

        if not platform:
            continue

        if not is_valid_social_url(absolute_url):
            continue

        current = profiles[platform]

        if current["url"] is None:
            profiles[platform] = {
                "url": absolute_url,
                "status": "found_but_not_verified",
                "source": "official_website_link",
                "verification": (
                    "Linked from the supplied business website. "
                    "Account ownership has not been independently verified."
                ),
            }

    return profiles


def discover_social_profiles(
    business_name: str,
    location: str = "",
    website_url: str = None,
) -> dict:
    """
    Discover public social media profiles.

    Current discovery method:
    1. Inspect the supplied business website.
    2. Find public links to social media platforms.
    3. Classify discovered profiles.
    4. Record unavailable or missing information.

    This function does not scrape private accounts,
    access login-protected content or collect private metrics.
    """

    result = {
        "business_name": business_name,
        "location": location,
        "website_url": website_url,
        "discovery_status": "not_started",
        "discovery_method": "official_website_link_inspection",
        "profiles": {
            platform: _empty_profile()
            for platform in SOCIAL_PLATFORMS
        },
        "profiles_found": 0,
        "platforms_checked": list(SOCIAL_PLATFORMS.keys()),
        "warnings": [],
    }

    normalized_url = normalize_website(website_url)

    if not normalized_url:
        result["discovery_status"] = "could_not_access"

        result["warnings"].append(
            "No valid business website URL was supplied. "
            "Social profile discovery could not be performed."
        )

        for profile in result["profiles"].values():
            profile["status"] = "could_not_access"

        return result

    try:
        response = requests.get(
            normalized_url,
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT,
            allow_redirects=True,
            stream=True,
        )

        if not response.ok:
            status_code = response.status_code
            response.close()

            result["discovery_status"] = "could_not_access"

            result["warnings"].append(
                f"Business website returned HTTP {status_code}."
            )

            for profile in result["profiles"].values():
                profile["status"] = "could_not_access"

            return result

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if content_type and "html" not in content_type:
            response.close()

            result["discovery_status"] = "could_not_access"

            result["warnings"].append(
                "Business website did not return an HTML page."
            )

            for profile in result["profiles"].values():
                profile["status"] = "could_not_access"

            return result

        # Limit downloaded content.
        max_size = 1_000_000
        chunks = []
        total_size = 0

        try:
            for chunk in response.iter_content(16384):
                if not chunk:
                    continue

                remaining = max_size - total_size

                if remaining <= 0:
                    result["warnings"].append(
                        "Website HTML inspection reached the size limit."
                    )
                    break

                chunks.append(chunk[:remaining])
                total_size += min(len(chunk), remaining)

                if len(chunk) > remaining:
                    result["warnings"].append(
                        "Website HTML inspection was truncated."
                    )
                    break

        finally:
            response.close()

        html = b"".join(chunks)

        if not html:
            raise SocialDiscoveryError(
                "The business website returned an empty response."
            )

        soup = BeautifulSoup(html, "html.parser")

        result["profiles"] = _extract_social_links(
            soup,
            response.url,
        )

        result["profiles_found"] = sum(
            1
            for profile in result["profiles"].values()
            if profile["url"]
        )

        result["discovery_status"] = "success"

        if result["profiles_found"] == 0:
            result["warnings"].append(
                "No public social profile links were found "
                "on the inspected homepage. This does not "
                "prove that the business has no social accounts."
            )

        return result

    except requests.Timeout:
        result["discovery_status"] = "could_not_access"

        result["warnings"].append(
            "The business website request timed out."
        )

    except requests.RequestException as exc:
        result["discovery_status"] = "could_not_access"

        result["warnings"].append(
            f"Website request failed: {str(exc)[:300]}"
        )

    except SocialDiscoveryError as exc:
        result["discovery_status"] = "could_not_access"
        result["warnings"].append(str(exc))

    except Exception as exc:
        result["discovery_status"] = "error"

        result["warnings"].append(
            f"Unexpected discovery error: {str(exc)[:300]}"
        )

    for profile in result["profiles"].values():
        profile["status"] = "could_not_access"

    return result
