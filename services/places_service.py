import requests
from models.business import Business

PLACES_TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"

FIELD_MASK = ",".join([
    "places.id",
    "places.displayName",
    "places.formattedAddress",
    "places.rating",
    "places.userRatingCount",
    "places.websiteUri",
    "places.nationalPhoneNumber",
    "places.googleMapsUri",
    "places.primaryType",
])


class PlacesAPIError(RuntimeError):
    pass


def search_businesses(api_key: str, query: str, max_results: int = 10) -> list[Business]:
    """Search Google Places API (New) using its Text Search endpoint."""
    if not api_key:
        raise PlacesAPIError("Google Maps API key is missing.")
    if not query.strip():
        return []

    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": FIELD_MASK,
    }
    payload = {"textQuery": query, "pageSize": min(max(int(max_results), 1), 20)}

    try:
        response = requests.post(
            PLACES_TEXT_SEARCH_URL,
            headers=headers,
            json=payload,
            timeout=25,
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        details = ""
        if getattr(exc, "response", None) is not None:
            details = f" Response: {exc.response.text[:500]}"
        raise PlacesAPIError(f"Google Places request failed: {exc}.{details}") from exc

    businesses = []
    for item in data.get("places", []):
        display_name = item.get("displayName") or {}
        businesses.append(Business(
            place_id=item.get("id", ""),
            name=display_name.get("text", "Unknown business"),
            address=item.get("formattedAddress", ""),
            rating=item.get("rating"),
            user_rating_count=item.get("userRatingCount"),
            website=item.get("websiteUri"),
            phone=item.get("nationalPhoneNumber"),
            google_maps_uri=item.get("googleMapsUri"),
            primary_type=item.get("primaryType"),
        ))
    return businesses
