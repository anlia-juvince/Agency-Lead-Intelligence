
from typing import Optional, Any

from pydantic import BaseModel, ConfigDict


class Business(BaseModel):
    """
    Normalized business information collected
    from Google Places API (New).
    """

    model_config = ConfigDict(extra="ignore")

    # Basic business information
    place_id: str
    name: str
    address: str = ""
    short_address: Optional[str] = None

    # Ratings and reviews
    rating: Optional[float] = None
    user_rating_count: Optional[int] = None

    # Contact information
    website: Optional[str] = None
    phone: Optional[str] = None
    international_phone: Optional[str] = None

    # Google Maps information
    google_maps_uri: Optional[str] = None

    # Business classification
    primary_type: Optional[str] = None
    business_types: list[str] = []

    # Business operating information
    business_status: Optional[str] = None
    opening_hours: Optional[dict[str, Any]] = None
