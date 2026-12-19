
import requests
from urllib.parse import quote

from models.business import Business


# =========================================================
# 1. CONFIGURATION
# =========================================================

PLACES_TEXT_SEARCH_URL = (
    "https://places.googleapis.com/v1/places:searchText"
)

PLACES_DETAILS_URL = (
    "https://places.googleapis.com/v1/places"
)

REQUEST_TIMEOUT = 25
MAX_RESULTS_LIMIT = 20


# =========================================================
# 2. GOOGLE PLACES FIELD MASKS
# =========================================================

# Request the same useful fields during discovery and details.
# Unsupported fields should be removed if Google returns
# an INVALID_ARGUMENT response for the configured API version.

PLACE_FIELDS = [
    "id",
    "displayName",
    "formattedAddress",
    "shortFormattedAddress",
    "rating",
    "userRatingCount",
    "reviews",
    "websiteUri",
    "nationalPhoneNumber",
    "internationalPhoneNumber",
    "googleMapsUri",
    "googleMapsLinks",
    "primaryType",
    "primaryTypeDisplayName",
    "types",
    "businessStatus",
    "regularOpeningHours",
    "currentOpeningHours",
    "utcOffsetMinutes",
    "editorialSummary",
    "priceLevel",
    "photos",
    "accessibilityOptions",
    "paymentOptions",
    "parkingOptions",
    "location",
    "attributions",

    # General attributes
    "outdoorSeating",
    "liveMusic",
    "menuForChildren",
    "servesCocktails",
    "servesDessert",
    "servesCoffee",
    "goodForChildren",
    "allowsDogs",
    "restroom",
    "goodForGroups",
    "goodForWatchingSports",

    # Service and food attributes
    "takeout",
    "delivery",
    "dineIn",
    "curbsidePickup",
    "reservable",
    "servesBreakfast",
    "servesBrunch",
    "servesLunch",
    "servesDinner",
    "servesBeer",
    "servesWine",
    "servesVegetarianFood",
]

FIELD_MASK = ",".join(
    f"places.{field}"
    for field in PLACE_FIELDS
)

DETAILS_FIELD_MASK = ",".join(PLACE_FIELDS)


# =========================================================
# 3. BUSINESS ATTRIBUTE MAPPING
# =========================================================

BUSINESS_ATTRIBUTES = {
    "outdoorSeating": "Outdoor seating",
    "liveMusic": "Live music",
    "menuForChildren": "Children's menu",
    "servesCocktails": "Serves cocktails",
    "servesDessert": "Serves dessert",
    "servesCoffee": "Serves coffee",
    "goodForChildren": "Good for children",
    "allowsDogs": "Allows dogs",
    "restroom": "Restroom available",
    "goodForGroups": "Good for groups",
    "goodForWatchingSports": "Good for watching sports",
    "takeout": "Takeout",
    "delivery": "Delivery",
    "dineIn": "Dine-in",
    "curbsidePickup": "Curbside pickup",
    "reservable": "Reservations",
    "servesBreakfast": "Serves breakfast",
    "servesBrunch": "Serves brunch",
    "servesLunch": "Serves lunch",
    "servesDinner": "Serves dinner",
    "servesBeer": "Serves beer",
    "servesWine": "Serves wine",
    "servesVegetarianFood": "Serves vegetarian food",
}


class PlacesAPIError(RuntimeError):
    """Raised when Google Places API requests fail."""
    pass


# =========================================================
# 4. INPUT VALIDATION
# =========================================================

def _validate_api_key(api_key):

    if not isinstance(api_key, str) or not api_key.strip():
        raise PlacesAPIError(
            "Google Maps API key is missing."
        )

    return api_key.strip()


def _validate_search_input(api_key, query, max_results):

    api_key = _validate_api_key(api_key)

    if not isinstance(query, str) or not query.strip():
        raise PlacesAPIError(
            "Please enter a valid business search query."
        )

    query = query.strip()

    if len(query) > 500:
        raise PlacesAPIError(
            "Search query is too long."
        )

    if isinstance(max_results, bool):
        raise PlacesAPIError(
            "Number of businesses must be a valid integer."
        )

    try:
        max_results = int(max_results)

    except (TypeError, ValueError) as exc:
        raise PlacesAPIError(
            "Number of businesses must be a valid integer."
        ) from exc

    if not 1 <= max_results <= MAX_RESULTS_LIMIT:
        raise PlacesAPIError(
            f"Number of businesses must be between 1 and "
            f"{MAX_RESULTS_LIMIT}."
        )

    return api_key, query, max_results


# =========================================================
# 5. REQUEST HEADERS
# =========================================================

def _build_headers(api_key, field_mask):

    return {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": field_mask,
    }


# =========================================================
# 6. API ERROR HANDLING
# =========================================================

def _handle_api_error(response):

    error_message = None
    error_code = None

    try:
        error_data = response.json()
        error_details = error_data.get("error", {})

        if isinstance(error_details, dict):
            error_message = error_details.get("message")
            error_code = error_details.get("status")

    except (ValueError, AttributeError):
        error_message = response.text[:500]

    status_code = response.status_code

    if status_code == 400:
        message = (
            "Invalid Google Places API request. "
            "Check the requested fields and field mask."
        )

    elif status_code == 401:
        message = (
            "Google Places API authentication failed. "
            "Check your API key."
        )

    elif status_code == 403:
        message = (
            "Google Places API access was denied. "
            "Check API permissions, billing and key restrictions."
        )

    elif status_code == 404:
        message = (
            "The requested Google Places record was not found."
        )

    elif status_code == 429:
        message = (
            "Google Places API request limit exceeded. "
            "Please try again later."
        )

    elif status_code >= 500:
        message = (
            "Google Places service is temporarily unavailable."
        )

    else:
        message = (
            f"Google Places API request failed "
            f"with status code {status_code}."
        )

    if error_code:
        message += f" API status: {error_code}."

    if error_message:
        message += f" Details: {error_message}"

    raise PlacesAPIError(message)


# =========================================================
# 7. SAFE DATA EXTRACTION
# =========================================================

def _get_text(value, default=None):

    if isinstance(value, dict):
        result = value.get("text")

        if isinstance(result, str) and result.strip():
            return result.strip()

    elif isinstance(value, str) and value.strip():
        return value.strip()

    return default


def _get_dict(value):

    return value if isinstance(value, dict) else {}


def _get_list(value):

    return value if isinstance(value, list) else []


def _get_coordinates(item):

    location = _get_dict(item.get("location"))

    return (
        location.get("latitude"),
        location.get("longitude"),
    )


def _get_phone(item):

    return (
        item.get("nationalPhoneNumber")
        or item.get("internationalPhoneNumber")
    )


def _extract_business_attributes(item):

    """
    Collect only attributes actually returned by Google.

    False is retained as a valid value.
    Missing values are not converted to False.
    """

    attributes = {}

    for api_field, display_name in BUSINESS_ATTRIBUTES.items():

        if api_field in item:

            value = item[api_field]

            if isinstance(value, bool):
                attributes[display_name] = value

    return attributes


# =========================================================
# 8. PHOTO PROCESSING
# =========================================================

def _extract_photos(item):

    """
    Preserve Google photo resource information.

    Google Places photo names are resource identifiers.
    They are not direct image URLs.

    A photo must be requested through the Places Photo
    Media endpoint before displaying it.
    """

    photos = _get_list(item.get("photos"))

    processed_photos = []

    for photo in photos:

        if not isinstance(photo, dict):
            continue

        photo_name = photo.get("name")

        if not isinstance(photo_name, str) or not photo_name.strip():
            continue

        processed_photos.append({
            "name": photo_name,
            "width_px": photo.get("widthPx"),
            "height_px": photo.get("heightPx"),
            "author_attributions": _get_list(
                photo.get("authorAttributions")
            ),
        })

    return processed_photos


def get_photo_media_url(
    api_key,
    photo_name,
    max_width=800,
):

    """
    Retrieve a Google Places photo media URL.

    The returned URL can be used for displaying the photo.
    It is not permanently guaranteed to remain valid.
    """

    api_key = _validate_api_key(api_key)

    if not isinstance(photo_name, str) or not photo_name.strip():
        raise PlacesAPIError(
            "A valid Google photo resource name is required."
        )

    try:
        max_width = int(max_width)

    except (TypeError, ValueError) as exc:
        raise PlacesAPIError(
            "Photo width must be a valid integer."
        ) from exc

    max_width = max(1, min(max_width, 4800))

    encoded_name = quote(
        photo_name.strip(),
        safe="/",
    )

    url = (
        f"https://places.googleapis.com/v1/{encoded_name}/media"
        f"?maxWidthPx={max_width}&skipHttpRedirect=false"
    )

    headers = {
        "X-Goog-Api-Key": api_key,
    }

    try:

        response = requests.get(
            url,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=True,
        )

        if not response.ok:
            _handle_api_error(response)

        return response.url

    except requests.Timeout as exc:

        raise PlacesAPIError(
            "Google photo request timed out."
        ) from exc

    except requests.ConnectionError as exc:

        raise PlacesAPIError(
            "Could not connect to Google photo service."
        ) from exc

    except requests.RequestException as exc:

        raise PlacesAPIError(
            f"Google photo request failed: {exc}"
        ) from exc

    finally:
        if "response" in locals():
            response.close()


# =========================================================
# 9. CONVERT PLACES DATA INTO BUSINESS MODEL
# =========================================================

def _convert_business(item):

    if not isinstance(item, dict):
        raise PlacesAPIError(
            "Business result must be a dictionary."
        )

    place_id = item.get("id")

    if not place_id:
        raise PlacesAPIError(
            "Google Places returned a business without a Place ID."
        )

    display_name = _get_text(
        item.get("displayName"),
        "Unknown business",
    )

    primary_type_name = _get_text(
        item.get("primaryTypeDisplayName")
    )

    editorial_summary = _get_text(
        item.get("editorialSummary")
    )

    maps_links = _get_dict(
        item.get("googleMapsLinks")
    )

    latitude, longitude = _get_coordinates(item)

    amenities = _extract_business_attributes(item)

    photos = _extract_photos(item)

    return Business(

        # Basic information

        place_id=place_id,

        name=display_name,

        address=(
            item.get("formattedAddress")
            or item.get("shortFormattedAddress")
            or ""
        ),

        short_address=item.get(
            "shortFormattedAddress"
        ),

        # Business classification

        primary_type=item.get("primaryType"),

        primary_type_display_name=primary_type_name,

        business_types=_get_list(
            item.get("types")
        ),

        # Ratings and reviews

        rating=item.get("rating"),

        user_rating_count=item.get(
            "userRatingCount"
        ),

        reviews=_get_list(
            item.get("reviews")
        ),

        # Contact information

        website=item.get("websiteUri"),

        phone=_get_phone(item),

        international_phone=item.get(
            "internationalPhoneNumber"
        ),

        # Google Maps information

        google_maps_uri=item.get(
            "googleMapsUri"
        ),

        google_maps_directions_uri=(
            maps_links.get("directionsUri")
        ),

        # Business status and opening hours

        business_status=item.get(
            "businessStatus"
        ),

        opening_hours=item.get(
            "regularOpeningHours"
        ),

        current_opening_hours=item.get(
            "currentOpeningHours"
        ),

        utc_offset_minutes=item.get(
            "utcOffsetMinutes"
        ),

        # Additional business information

        editorial_summary=editorial_summary,

        price_level=item.get("priceLevel"),

        photos=photos,

        accessibility_options=item.get(
            "accessibilityOptions"
        ),

        payment_options=item.get(
            "paymentOptions"
        ),

        parking_options=item.get(
            "parkingOptions"
        ),

        amenities=amenities,

        # Location

        latitude=latitude,

        longitude=longitude,

        # Attribution

        google_attributions=_get_list(
            item.get("attributions")
        ),

        data_source="Google Places API",

        research_status="Discovered",
    )


# =========================================================
# 10. SEND GOOGLE PLACES REQUEST
# =========================================================

def _send_request(
    method,
    url,
    headers,
    payload=None,
):

    try:

        response = requests.request(
            method=method,
            url=url,
            headers=headers,
            json=payload,
            timeout=REQUEST_TIMEOUT,
        )

    except requests.Timeout as exc:

        raise PlacesAPIError(
            "Google Places request timed out. "
            "Please try again."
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

    try:

        if not response.ok:
            _handle_api_error(response)

        try:
            data = response.json()

        except ValueError as exc:

            raise PlacesAPIError(
                "Google Places returned invalid JSON."
            ) from exc

        if not isinstance(data, dict):
            raise PlacesAPIError(
                "Google Places returned an unexpected response."
            )

        return data

    finally:
        response.close()


# =========================================================
# 11. BUSINESS DISCOVERY
# =========================================================

def search_businesses(
    api_key,
    query,
    max_results=10,
):

    """
    Discover businesses using Google Places Text Search.

    Supports any business category and location.
    """

    api_key, query, max_results = _validate_search_input(
        api_key,
        query,
        max_results,
    )

    headers = _build_headers(
        api_key,
        FIELD_MASK,
    )

    payload = {
        "textQuery": query,
        "pageSize": max_results,
    }

    data = _send_request(
        method="POST",
        url=PLACES_TEXT_SEARCH_URL,
        headers=headers,
        payload=payload,
    )

    places = data.get("places", [])

    if not isinstance(places, list):
        raise PlacesAPIError(
            "Google Places returned an unexpected results format."
        )

    businesses = []
    seen_place_ids = set()

    for item in places:

        if not isinstance(item, dict):
            continue

        place_id = item.get("id")

        if not place_id or place_id in seen_place_ids:
            continue

        business = _convert_business(item)

        businesses.append(business)

        seen_place_ids.add(place_id)

        if len(businesses) >= max_results:
            break

    return businesses


# =========================================================
# 12. GET DETAILS OF ONE BUSINESS
# =========================================================

def get_business_details(
    api_key,
    place_id,
):

    """
    Retrieve detailed information for one business.
    """

    api_key = _validate_api_key(api_key)

    if not isinstance(place_id, str) or not place_id.strip():
        raise PlacesAPIError(
            "A valid Google Place ID is required."
        )

    place_id = place_id.strip()

    if len(place_id) > 300:
        raise PlacesAPIError(
            "Invalid Google Place ID."
        )

    encoded_place_id = quote(
        place_id,
        safe="",
    )

    url = f"{PLACES_DETAILS_URL}/{encoded_place_id}"

    headers = _build_headers(
        api_key,
        DETAILS_FIELD_MASK,
    )

    data = _send_request(
        method="GET",
        url=url,
        headers=headers,
    )

    return _convert_business(data)


# =========================================================
# 13. GET PHOTOS FOR A BUSINESS
# =========================================================

def get_business_photos(
    api_key,
    place_id,
    max_photos=5,
    max_width=800,
):

    """
    Retrieve usable photo URLs for a business.

    Returns:
        {
            "status": "available" | "not_available" | "error",
            "photos": [...]
        }

    This function does not treat an API failure as proof
    that a business has no photos.
    """

    try:

        business = get_business_details(
            api_key=api_key,
            place_id=place_id,
        )

        photo_records = getattr(
            business,
            "photos",
            [],
        )

        if not photo_records:

            return {
                "status": "not_available",
                "photos": [],
                "message": (
                    "Google Places did not return photo records "
                    "for this request."
                ),
            }

        results = []

        for photo in photo_records[:max(1, min(int(max_photos), 20))]:

            photo_name = photo.get("name")

            if not photo_name:
                continue

            try:

                photo_url = get_photo_media_url(
                    api_key=api_key,
                    photo_name=photo_name,
                    max_width=max_width,
                )

                results.append({
                    **photo,
                    "photo_url": photo_url,
                })

            except PlacesAPIError:
                continue

        if results:

            return {
                "status": "available",
                "photos": results,
                "message": "Google Places photo records retrieved.",
            }

        return {
            "status": "not_assessed",
            "photos": [],
            "message": (
                "Photo records were returned, but their media "
                "could not be retrieved."
            ),
        }

    except (PlacesAPIError, ValueError, TypeError) as exc:

        return {
            "status": "not_assessed",
            "photos": [],
            "message": str(exc),
        }


# =========================================================
# 14. SEARCH COMPARISON BUSINESS CANDIDATES
# =========================================================

def search_comparison_candidates(
    api_key,
    query,
    our_place_id=None,
    max_results=20,
):

    """
    Legacy compatibility function.

    Retained so existing imports do not break.
    """

    candidates = search_businesses(
        api_key=api_key,
        query=query,
        max_results=max_results,
    )

    if not our_place_id:
        return candidates

    return [
        business
        for business in candidates
        if business.place_id != our_place_id
    ]
