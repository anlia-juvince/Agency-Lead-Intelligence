
from typing import Optional, Any

from pydantic import BaseModel, ConfigDict, Field


class Business(BaseModel):
    """
    Normalized business information collected
    from Google Places API (New).

    Missing API fields are kept as unknown/unavailable.
    They are not automatically treated as negative findings.
    """

    model_config = ConfigDict(
        extra="ignore",
        validate_assignment=True,
    )

    # ------------------------------------------
    # Basic business information
    # ------------------------------------------

    place_id: str
    name: str

    address: str = ""
    short_address: Optional[str] = None

    # ------------------------------------------
    # Business classification
    # ------------------------------------------

    primary_type: Optional[str] = None

    primary_type_display_name: Optional[str] = None

    business_types: list[str] = Field(
        default_factory=list
    )

    # ------------------------------------------
    # Ratings and reviews
    # ------------------------------------------

    rating: Optional[float] = None

    user_rating_count: Optional[int] = None

    reviews: list[dict[str, Any]] = Field(
        default_factory=list
    )

    # Indicates whether review data was returned.
    # It does not indicate whether the business has reviews.

    reviews_data_status: str = "Not assessed"

    # ------------------------------------------
    # Contact information
    # ------------------------------------------

    website: Optional[str] = None

    phone: Optional[str] = None

    international_phone: Optional[str] = None

    # ------------------------------------------
    # Google Maps information
    # ------------------------------------------

    google_maps_uri: Optional[str] = None

    google_maps_directions_uri: Optional[str] = None

    # ------------------------------------------
    # Business operating information
    # ------------------------------------------

    business_status: Optional[str] = None

    opening_hours: Optional[dict[str, Any]] = None

    current_opening_hours: Optional[dict[str, Any]] = None

    utc_offset_minutes: Optional[int] = None

    # ------------------------------------------
    # Business description and pricing
    # ------------------------------------------

    editorial_summary: Optional[str] = None

    editorial_summary_status: str = "Not assessed"

    price_level: Optional[str] = None

    # ------------------------------------------
    # Photos
    # ------------------------------------------

    photos: list[dict[str, Any]] = Field(
        default_factory=list
    )

    # Possible values:
    # Available
    # Not returned by API
    # Not assessed

    photos_status: str = "Not assessed"

    photo_count: Optional[int] = None

    # ------------------------------------------
    # Business amenities and attributes
    # ------------------------------------------

    accessibility_options: Optional[dict[str, Any]] = None

    payment_options: Optional[dict[str, Any]] = None

    parking_options: Optional[dict[str, Any]] = None

    amenities: Optional[dict[str, Any]] = None

    # ------------------------------------------
    # Location information
    # ------------------------------------------

    latitude: Optional[float] = None

    longitude: Optional[float] = None

    # ------------------------------------------
    # Additional business information
    # ------------------------------------------

    google_attributions: list[dict[str, Any]] = Field(
        default_factory=list
    )

    # ------------------------------------------
    # Data availability and source
    # ------------------------------------------

    data_source: str = "Google Places API"

    data_status: str = "Partially assessed"

    # ------------------------------------------
    # Research metadata
    # ------------------------------------------

    research_status: str = "Discovered"

    # ------------------------------------------
    # HELPER METHODS
    # ------------------------------------------

    def has_photos(self) -> bool:
        """
        Returns True only when photo records are available.
        """

        return bool(self.photos)

    def has_website(self) -> bool:
        """
        Checks whether a website URL was returned.
        """

        return bool(
            isinstance(self.website, str)
            and self.website.strip()
        )

    def has_reviews(self) -> bool:
        """
        Checks whether review records are available.
        """

        return bool(self.reviews)

    def get_photo_count(self) -> int:
        """
        Returns the number of photo records available
        in the current Business object.
        """

        if self.photo_count is not None:
            return self.photo_count

        return len(self.photos)

    def get_available_attributes(self) -> dict[str, Any]:
        """
        Returns the business attributes actually collected.
        """

        return {
            key: value
            for key, value in (self.amenities or {}).items()
            if value is not None
        }
