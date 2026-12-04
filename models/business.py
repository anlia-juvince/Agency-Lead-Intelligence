from typing import Optional
from pydantic import BaseModel, Field, HttpUrl, ConfigDict


class Business(BaseModel):
    """Normalized subset of a Google Places API (New) Place."""
    model_config = ConfigDict(extra="ignore")

    place_id: str
    name: str
    address: str = ""
    rating: Optional[float] = None
    user_rating_count: Optional[int] = None
    website: Optional[str] = None
    phone: Optional[str] = None
    google_maps_uri: Optional[str] = None
    primary_type: Optional[str] = None
