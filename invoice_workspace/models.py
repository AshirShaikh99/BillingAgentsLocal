from datetime import date as Date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Money = Decimal


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: str
    page: int = Field(ge=1)


class BoundingBox(BaseModel):
    model_config = ConfigDict(extra="forbid")
    left: Decimal
    top: Decimal
    right: Decimal
    bottom: Decimal
    coordinate_system: Literal["top_left", "bottom_left"]
    units: Literal["points", "pixels"]


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sku: str = Field(default="", max_length=120)
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    unit: str = Field(default="each", min_length=1, max_length=50)
    unit_price: Decimal | None = Field(
        default=None, ge=0, max_digits=18, decimal_places=4
    )
    discount: Decimal = Field(default=Decimal(0), ge=0, max_digits=18, decimal_places=4)
    tax_rate: Decimal = Field(
        default=Decimal(0), ge=0, le=1, max_digits=8, decimal_places=6
    )
    tax_amount: Decimal | None = Field(
        default=None, ge=0, max_digits=20, decimal_places=4
    )
    line_total: Decimal | None = Field(
        default=None, ge=0, max_digits=20, decimal_places=4
    )
    page: int = Field(default=1, ge=1)
    evidence: str = Field(default="", max_length=2000)
    bbox: BoundingBox | None = None
    confidence: Decimal | None = Field(default=None, ge=0, le=1)
    raw: dict[str, str] = Field(default_factory=dict)

    @field_validator(
        "quantity",
        "unit_price",
        "discount",
        "tax_rate",
        "tax_amount",
        "line_total",
        "confidence",
    )
    @classmethod
    def finite(cls, value):
        if value is not None and not value.is_finite():
            raise ValueError("A finite number is required")
        return value


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["invoice", "purchase_order", "delivery"]
    number: str = Field(min_length=1, max_length=120)
    supplier: str = Field(min_length=1, max_length=200)
    supplier_id: str | None = Field(default=None, max_length=120)
    order_number: str = Field(min_length=1, max_length=120)
    references: list[str] = Field(default_factory=list, max_length=50)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    date: Date
    subtotal: Decimal | None = Field(
        default=None, ge=0, max_digits=20, decimal_places=4
    )
    discount: Decimal = Field(default=Decimal(0), ge=0, max_digits=20, decimal_places=4)
    tax_total: Decimal | None = Field(
        default=None, ge=0, max_digits=20, decimal_places=4
    )
    total: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=4)
    total_evidence: str = Field(default="", max_length=2000)
    original_text: str = Field(default="", max_length=200000)
    raw: dict[str, str] = Field(default_factory=dict)
    lines: list[Line] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def monetary_prices(self):
        if self.kind != "delivery" and any(
            line.unit_price is None for line in self.lines
        ):
            raise ValueError(
                "Invoices and purchase orders require source unit prices; delivery records may omit them"
            )
        return self
