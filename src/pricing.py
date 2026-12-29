"""Decimal-only pricing. Nothing here comes from a language model."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, ROUND_UP, Decimal

CENT = Decimal("0.01")
MIN_MARGIN, MAX_MARGIN = Decimal("0.10"), Decimal("0.50")
DEFAULT_MARGIN = Decimal("0.25")


class PricingError(ValueError):
    pass


def validate_margin(margin: Decimal) -> Decimal:
    if not isinstance(margin, Decimal) or not margin.is_finite():
        raise PricingError("target margin must be a finite Decimal")
    if not MIN_MARGIN <= margin <= MAX_MARGIN:
        raise PricingError("target margin must be between 10% and 50%")
    return margin


def selling_price(unit_cost: Decimal, margin: Decimal) -> Decimal:
    """cost / (1 - margin), rounded UP to cents so margin never falls below target."""
    validate_margin(margin)
    if not isinstance(unit_cost, Decimal) or not unit_cost.is_finite() or unit_cost <= 0:
        raise PricingError("unit cost must be a positive Decimal")
    return (unit_cost / (Decimal(1) - margin)).quantize(CENT, rounding=ROUND_UP)


@dataclass
class PricedLine:
    quantity: int
    unit_cost: Decimal
    unit_price: Decimal
    line_cost: Decimal
    line_total: Decimal
    lead_time_days: int
    issues: list[str]


def price_line(quantity: int, unit_cost: Decimal, inventory: int, moq: int,
               lead_time_days: int, margin: Decimal) -> PricedLine:
    if not isinstance(quantity, int) or quantity <= 0:
        raise PricingError("quantity must be a positive whole number")
    price = selling_price(unit_cost, margin)
    issues = []
    if quantity > inventory:
        issues.append(f"insufficient stock: {quantity} requested, {inventory} available")
    if quantity < moq:
        issues.append(f"below minimum order quantity: {quantity} requested, MOQ {moq}")
    return PricedLine(quantity, unit_cost, price,
                      (unit_cost * quantity).quantize(CENT, rounding=ROUND_HALF_UP),
                      price * quantity, lead_time_days, issues)


@dataclass
class Totals:
    total_cost: Decimal
    total_price: Decimal
    gross_profit: Decimal
    gross_margin: Decimal
    lead_time_days: int


def totals(lines: list[PricedLine]) -> Totals:
    cost = sum((line.line_cost for line in lines), Decimal("0.00"))
    price = sum((line.line_total for line in lines), Decimal("0.00"))
    profit = price - cost
    margin = (profit / price).quantize(Decimal("0.0001")) if price else Decimal("0")
    return Totals(cost, price, profit, margin, max((l.lead_time_days for l in lines), default=0))
