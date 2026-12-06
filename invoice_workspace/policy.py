"""Versioned, explicit reconciliation tolerances; Decimal throughout."""

from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .finance import financial_arithmetic


class ReconciliationPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    version: str = Field(default="1.0", min_length=1, max_length=80)
    rounding: Literal["half_up", "half_even"] = "half_up"
    currency_minor_units: dict[
        Annotated[str, Field(pattern=r"^[A-Z]{3}$")], Annotated[int, Field(ge=0, le=6)]
    ] = Field(default_factory=lambda: {"JPY": 0, "KRW": 0, "KWD": 3, "BHD": 3})
    amount_tolerance: Decimal = Field(default=Decimal("0.01"), ge=0)
    price_tolerance: Decimal = Field(default=Decimal("0.00"), ge=0)
    quantity_tolerance: Decimal = Field(default=Decimal("0.0000"), ge=0)
    tax_tolerance: Decimal = Field(default=Decimal("0.01"), ge=0)
    unit_aliases: dict[str, str] = Field(
        default_factory=lambda: {
            "ea": "each",
            "each": "each",
            "unit": "each",
            "units": "each",
            "pc": "each",
            "pcs": "each",
            "piece": "each",
            "pieces": "each",
        }
    )

    def unit(self, value):
        normalized = value.strip().casefold()
        return self.unit_aliases.get(normalized, normalized)

    @financial_arithmetic
    def money(self, value, currency="USD"):
        scale = self.currency_minor_units.get(currency, 2)
        if scale < 0 or scale > 6:
            raise ValueError("Currency minor units must be between 0 and 6")
        return value.quantize(
            Decimal(1).scaleb(-scale),
            rounding=ROUND_HALF_UP if self.rounding == "half_up" else ROUND_HALF_EVEN,
        )
