from decimal import Decimal as D

import pytest

from src.pricing import PricingError, price_line, selling_price, totals


def test_gross_margin_formula():
    assert selling_price(D("75"), D("0.25")) == D("100.00")
    assert selling_price(D("1.00"), D("0.30")) == D("1.43")  # rounds up


def test_quote_totals():
    lines = [price_line(10, D("7.50"), 100, 1, 3, D("0.25")),
             price_line(3, D("0.1000"), 100, 1, 9, D("0.50"))]
    result = totals(lines)
    assert (result.total_cost, result.total_price, result.gross_profit) == \
        (D("75.30"), D("100.60"), D("25.30"))
    assert result.gross_margin == D("0.2515") and result.lead_time_days == 9


@pytest.mark.parametrize("margin", [D("0.09"), D("0.51"), D("NaN"), 0.25])
def test_invalid_margin(margin):
    with pytest.raises(PricingError):
        selling_price(D("1"), margin)


@pytest.mark.parametrize("cost", [D("0"), D("-1"), D("Infinity")])
def test_invalid_cost(cost):
    with pytest.raises(PricingError):
        selling_price(cost, D("0.25"))


def test_insufficient_inventory_is_flagged():
    assert "insufficient stock" in price_line(100, D("1"), 60, 1, 1, D("0.2")).issues[0]


def test_minimum_order_quantity_is_flagged():
    assert "minimum order" in price_line(5, D("1"), 60, 25, 1, D("0.2")).issues[0]
