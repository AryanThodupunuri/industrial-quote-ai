"""Pydantic contracts for untrusted structured data.

None means "not stated". The extraction schema deliberately has no price,
inventory or supplier fields.
"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Category = Literal["fastener", "nut", "washer", "ball_bearing", "seal"]
ProductType = Literal[
    "hex_bolt", "socket_head_cap_screw", "hex_nut", "lock_nut", "flat_washer",
    "spring_washer", "deep_groove_ball_bearing", "oil_seal", "o_ring"]


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_text: str = Field(description="Verbatim excerpt of the RFQ for this item")
    category: Category | None = None
    product_type: ProductType | None = None
    manufacturer: str | None = None
    manufacturer_part_number: str | None = None
    material: str | None = None
    grade: str | None = None
    diameter: str | None = Field(None, description="Nominal thread or washer size, e.g. M10")
    length: str | None = None
    inner_diameter: str | None = None
    outer_diameter: str | None = None
    width: str | None = Field(None, description="Width, or O-ring cross-section")
    thread_pitch: str | None = None
    standard: str | None = None
    finish: str | None = None
    seal_type: str | None = None
    clearance: str | None = None
    quantity: int | None = Field(None, gt=0, le=10_000_000)
    other_requirements: list[str] = Field(default_factory=list)
    missing_or_ambiguous: list[str] = Field(default_factory=list)


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line_items: list[LineItem] = Field(min_length=1, max_length=50)
    requested_delivery_date: str | None = Field(None, description="ISO date YYYY-MM-DD if stated")

    @field_validator("requested_delivery_date")
    @classmethod
    def _iso_date(cls, value):
        if value is not None:
            date.fromisoformat(value)
        return value
