
import requests

from models.business import Business


PLACES_TEXT_SEARCH_URL = (
    "https://places.googleapis.com/v1/places:searchText"
)

FIELD_MASK = ",".join([
    "places.id",
    "places.displayName",
    "places.formattedAddress",
    "places.shortFormattedAddress",
    "places.rating",
    "places.userRatingCount",
    "places.websiteUri",
    "places.nationalPhoneNumber",
    "places.internationalPhoneNumber",
    "places.googleMapsUri",
    "places.primaryType",
    "places.businessStatus",
    "places.regularOpeningHours",
    "places.types",
])


REQUEST_TIMEOUT = 25
MAX_RESULTS_LIMIT = 20


class PlacesAPIError(RuntimeError):
    """Raised when Google Places API requests fail."""
    pass


def _validate_search_input(
    api_key: str,
    query: str,
    max_results: int,
) -> int:
    """Validate API credentials, search query and result limit."""

    if not api_key or not api_key.strip():
        raise PlacesAPIError(
            "Google Maps API key is missing."
        )

    if not isinstance(query, str) or not query.strip():
        raise PlacesAPIError(
            "Please enter a valid business search query."
        )

    try:
        max_results = int(max_results)
    except (TypeError, ValueError):
        raise PlacesAPIError(
            "Number of businesses must be a valid integer."
        )

    if max_results < 1:
        raise PlacesAPIError(
            "Number of businesses must be at least 1."
        )

    return min(max_results, MAX_RESULTS_LIMIT)


def _build_headers(api_key: str) -> dict:
    """Create Google Places API request headers."""

    return {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": FIELD_MASK,
    }


def _build_payload(query: str, max_results: int) -> dict:
    """Create the Text Search request payload."""

    return {
        "textQuery": query.strip(),
        "pageSize": max_results,
    }


def _handle_api_error(response):
    """Convert Google API errors into readable messages."""

    try:
        error_data = response.json()
        error_message = (
            error_data.get("error", {}).get("message")
        )
    except ValueError:
        error_message = response.text[:500]

    if response.status_code == 400:
        message = "Invalid Google Places API request."

    elif response.status_code == 403:
        message = (
            "Google Places API access was denied. "
            "Check API permissions, billing and API key restrictions."
        )

    elif response.status_code == 429:
        message = (
            "Google Places API request limit exceeded. "
            "Please try again later."
        )

    elif response.status_code >= 500:
        message = (
            "Google Places service is temporarily unavailable."
        )

    else:
        message = "Google Places API request failed."

    if error_message:
        message += f" Details: {error_message}"

    raise PlacesAPIError(message)


def _convert_business(item: dict) -> Business:
    """Convert a Google Places result into a Business model."""

    display_name = item.get("displayName") or {}

    place_id = item.get("id")

    name = (
        display_name.get("text")
        or "Unknown business"
    )

    return Business(
        place_id=place_id or "",
        name=name,
        address=(
            item.get("formattedAddress")
            or item.get("shortFormattedAddress")
            or ""
        ),
        rating=item.get("rating"),
        user_rating_count=item.get("userRatingCount"),
        website=item.get("websiteUri"),
        phone=(
            item.get("nationalPhoneNumber")
            or item.get("internationalPhoneNumber")
        ),
        google_maps_uri=item.get("googleMapsUri"),
        primary_type=item.get("primaryType"),
    )


def search_businesses(
    api_key: str,
    query: str,
    max_results: int = 10,
) -> list[Business]:
    """
    Discover local businesses using Google Places API (New).

    Features:
    - Input validation
    - Configurable result limit
    - Additional Google Places fields
    - Duplicate removal
    - Better API error handling
    - Structured Business model output
    """

    max_results = _validate_search_input(
        api_key,
        query,
        max_results,
    )

    headers = _build_headers(api_key)

    payload = _build_payload(
        query,
        max_results,
    )

    try:
        response = requests.post(
            PLACES_TEXT_SEARCH_URL,
            headers=headers,
            json=payload,
            timeout=REQUEST_TIMEOUT,
        )

        if not response.ok:
            _handle_api_error(response)

        try:
            data = response.json()
        except ValueError as exc:
            raise PlacesAPIError(
                "Google Places returned an invalid JSON response."
            ) from exc

    except requests.Timeout as exc:
        raise PlacesAPIError(
            "Google Places request timed out. Please try again."
        ) from exc

    except requests.ConnectionError as exc:
        raise PlacesAPIError(
            "Could not connect to Google Places. "
            "Check your internet connection."
        ) from exc

    except requests.RequestException as exc:
        raise PlacesAPIError(
            f"Google Places request failed: {exc}"
        ) from exc

    places = data.get("places", [])

    if not isinstance(places, list):
        raise PlacesAPIError(
            "Google Places returned an unexpected response format."
        )

    businesses = []
    seen_place_ids = set()

    for item in places:

        if not isinstance(item, dict):
            continue

        place_id = item.get("id")

        # Skip duplicate results.
        if place_id and place_id in seen_place_ids:
            continue

        try:
            business = _convert_business(item)

            businesses.append(business)

            if place_id:
                seen_place_ids.add(place_id)

        except Exception as exc:
            raise PlacesAPIError(
                f"Could not process a business result: {exc}"
            ) from exc

        if len(businesses) >= max_results:
            break

    return businesses
