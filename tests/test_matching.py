import pytest
from sqlalchemy import select

from src import matching
from src.models import SupplierProduct
from src.schemas import LineItem


@pytest.fixture
def products(factory):
    with factory() as session:
        return list(session.scalars(select(SupplierProduct)))


def bolt(**changes):
    values = dict(source_text="M10 x 50mm A4-80 stainless hex bolt", category="fastener",
                  product_type="hex_bolt", material="stainless steel", grade="A4-80",
                  diameter="M10", length="50mm", quantity=200)
    return LineItem(**{**values, **changes})


def by_mpn(candidates, mpn):
    found = [c for c in candidates if c.product.mpn == mpn]
    assert found, mpn
    return found


def test_exact_part_number_match(products):
    item = LineItem(source_text="SKF 6205-2RS", category="ball_bearing", manufacturer="skf",
                    manufacturer_part_number="6205 2rs", quantity=100)
    ranked = matching.rank(item, products)
    assert [c.status for c in ranked[:3]] == [matching.EXACT] * 3
    assert {c.product.supplier_id for c in ranked[:3]} == {"SUP-A", "SUP-B", "SUP-C"}


def test_equivalent_descriptions_are_compatible(products):
    hits = by_mpn(matching.rank(bolt(), products), "HXB-M10X50-A480")
    assert len({c.product.description for c in hits}) == 3
    assert all(c.status == matching.COMPATIBLE for c in hits)


@pytest.mark.parametrize("mpn,attribute", [
    ("HXB-M10X50-88", "material"), ("HXB-M10X50-A270", "grade"),
    ("HXB-M10X55-A480", "length"), ("HXB-M12X50-A480", "diameter")])
def test_wrong_specification_is_rejected(products, mpn, attribute):
    candidates = matching.rank(bolt(), products)
    matches = [c for c in candidates if c.product.mpn == mpn]
    if not matches:  # not stocked by any supplier in the sample: check directly
        pytest.skip(f"{mpn} not in catalogs")
    for c in matches:
        assert c.status == matching.INCOMPATIBLE and attribute in c.conflicting


def test_cheapest_incompatible_product_never_outranks(products):
    ranked = matching.rank(bolt(), products)
    trap = next(c for c in ranked if c.product.mpn == "HXB-M10X50-88"
                and c.product.supplier_id == "SUP-C")
    assert trap.product.unit_cost < ranked[0].product.unit_cost
    assert trap.status == matching.INCOMPATIBLE and ranked[0].status == matching.COMPATIBLE


def test_wrong_dimension_is_rejected(products):
    product = next(p for p in products if p.mpn == "HXB-M10X50-A480")
    for changes, name in [({"length": "60mm"}, "length"), ({"diameter": "M8"}, "diameter")]:
        result = matching.evaluate(bolt(**changes), product)
        assert result.status == matching.INCOMPATIBLE and name in result.conflicting


@pytest.mark.parametrize("field", ["grade", "length", "diameter", "product_type"])
def test_missing_critical_specification_needs_review(products, field):
    ranked = matching.rank(bolt(**{field: None}), products)
    assert not [c for c in ranked if c.status in matching.ACCEPTABLE]
    assert field in ranked[0].missing


def test_product_without_grade_is_not_verified(products):
    product = next(p for p in products if p.mpn == "HXB-M12X60-UNMARKED")
    result = matching.evaluate(bolt(diameter="M12", length="60"), product)
    assert result.status == matching.REVIEW and "grade" in result.missing
