"""Multi-stage, deterministic product matching. No LLM calls here.

Hard technical constraints decide compatibility; text similarity only orders
candidates that already share a compatibility status.
"""
import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from .ingestion import normalize_manufacturer, normalize_mpn, normalize_spec
from .models import SupplierProduct
from .schemas import LineItem

EXACT, COMPATIBLE, REVIEW, INCOMPATIBLE = (
    "Exact match", "Compatible candidate", "Requires review", "Incompatible")
STATUS_ORDER = {EXACT: 0, COMPATIBLE: 1, REVIEW: 2, INCOMPATIBLE: 3}
ACCEPTABLE = {EXACT, COMPATIBLE}

SPEC_FIELDS = ["material", "grade", "diameter", "length", "inner_diameter", "outer_diameter",
               "width", "thread_pitch", "standard", "finish", "seal_type", "clearance"]
_FASTENER = ["diameter", "length", "material", "grade"]
_NUT = ["diameter", "material", "grade"]
_WASHER = ["diameter", "material"]
_BEARING = ["inner_diameter", "outer_diameter", "width", "seal_type"]
CRITICAL = {
    "hex_bolt": _FASTENER, "socket_head_cap_screw": _FASTENER,
    "hex_nut": _NUT, "lock_nut": _NUT, "flat_washer": _WASHER, "spring_washer": _WASHER,
    "deep_groove_ball_bearing": _BEARING,
    "oil_seal": ["inner_diameter", "outer_diameter", "width", "material"],
    "o_ring": ["inner_diameter", "width", "material"]}
SYNONYMS = {"brg": "bearing", "stl": "steel", "ss": "stainless", "hexagon": "hex",
            "bolts": "bolt", "bearings": "bearing", "washers": "washer", "nuts": "nut",
            "seals": "seal", "screws": "screw", "oring": "o ring", "dg": "deep groove"}


@dataclass
class Candidate:
    product: SupplierProduct
    status: str
    score: float
    matched: list[str]
    missing: list[str]
    conflicting: list[str]
    explanation: str


def normalize_text(text: str) -> str:
    text = re.sub(r"(\d)\s*[x×*]\s*(?=\d)", r"\1 x ", text.lower())
    text = re.sub(r"\bm(\d+)", r"\1", text)
    text = re.sub(r"(\d)\s*mm\b", r"\1", text)
    words = re.findall(r"[a-z0-9.]+", text)
    return " ".join(SYNONYMS.get(w, w) for w in (word.strip(".") for word in words) if w)


def requested_specs(item: LineItem) -> dict[str, str]:
    values = {name: normalize_spec(name, getattr(item, name)) for name in SPEC_FIELDS}
    # A bearing designation such as 6205-2RS encodes its seal type.
    designation = _bearing_designation(item)
    if designation and designation.group(2) and not values["seal_type"]:
        values["seal_type"] = normalize_spec("seal_type", designation.group(2))
    return {name: value for name, value in values.items() if value}


def _bearing_designation(item: LineItem) -> re.Match | None:
    """Split a deep groove ball bearing part number into series and seal code."""
    if item.category != "ball_bearing":
        return None
    return re.match(r"(6\d{3})(2RSR|2RS1|2RSH|2RS|DDU|2Z|ZZ)?",
                    normalize_mpn(item.manufacturer_part_number))


def _compare(name: str, wanted: str, actual: str | None, category: str) -> str:
    """Return 'matched', 'missing' (cannot verify) or 'conflict'."""
    if not actual:
        return "missing"
    if wanted == actual:
        return "matched"
    if name == "material":
        if wanted == "stainless" and actual.startswith("stainless"):
            return "matched"
        if actual == "stainless" and wanted.startswith("stainless"):
            return "missing"
        if wanted == "steel" and actual.endswith("steel"):
            return "missing"
    if name == "grade":
        if actual.startswith(wanted + "-"):  # request omits the property class
            return "missing" if category in {"fastener", "nut"} else "matched"
        if wanted.startswith(actual + "-"):  # product omits the property class
            return "missing"
    return "conflict"


def evaluate(item: LineItem, product: SupplierProduct) -> Candidate:
    attributes = product.attributes
    specs = requested_specs(item)
    matched, missing, conflicting, notes = [], [], [], []
    mpn = normalize_mpn(item.manufacturer_part_number)
    exact_mpn = bool(mpn) and mpn == product.mpn_key

    if item.category:
        (matched if item.category == product.category else conflicting).append("category")
    if item.product_type:
        (matched if item.product_type == attributes.get("product_type")
         else conflicting).append("product_type")
    maker = normalize_manufacturer(item.manufacturer)
    if maker:
        if maker.lower() == product.manufacturer.lower():
            matched.append("manufacturer")
        else:
            conflicting.append("manufacturer")
            notes.append(f"requested {maker}, product is {product.manufacturer}")

    for name, wanted in specs.items():
        actual = attributes.get(name)
        outcome = _compare(name, wanted, actual, product.category)
        {"matched": matched, "missing": missing, "conflict": conflicting}[outcome].append(name)
        if outcome == "conflict":
            notes.append(f"{name.replace('_', ' ')}: requested {wanted}, product has {actual}")

    designation = _bearing_designation(item)
    if designation and not product.mpn_key.startswith(designation.group(1)):
        conflicting.append("bearing_series")
        notes.append(f"bearing series: requested {designation.group(1)}, product is {product.mpn}")

    if exact_mpn:
        matched.append("manufacturer_part_number")
    else:
        if mpn:
            missing.append("manufacturer_part_number")
            notes.append(f"part number differs ({product.mpn}); this would be a substitution")
        # Without an exact part number, every safety-critical spec must be stated.
        kind = item.product_type or attributes.get("product_type")
        if not item.product_type:
            missing.append("product_type")
            notes.append("product type not stated")
        for name in CRITICAL.get(kind, []):
            # A grade such as A4-80 already fixes the material.
            implied = name == "material" and str(specs.get("grade", "")).startswith(("A2", "A4"))
            if name not in specs and not implied:
                missing.append(name)
                notes.append(f"{name.replace('_', ' ')} not stated in request")
        for name, label in (("thread_pitch", "non-default thread pitch"),
                            ("clearance", "special internal clearance")):
            if attributes.get(name) and name not in specs:
                missing.append(name)
                notes.append(f"product has {label} {attributes[name]} that was not requested")
        if attributes.get("standard") == "DIN931" and "standard" not in specs:
            missing.append("standard")
            notes.append("product is partially threaded (DIN 931); thread length not requested")
    if item.other_requirements:
        missing.extend(f"unverifiable: {text}" for text in item.other_requirements)
        notes.append("catalog cannot verify the additional requirements")

    if conflicting:
        status = INCOMPATIBLE
    elif missing:
        status = REVIEW
    else:
        status = EXACT if exact_mpn else COMPATIBLE

    query = normalize_text(item.source_text)
    description = normalize_text(f"{product.manufacturer} {product.mpn} {product.description}")
    words = set(query.split())
    keywords = len(words & set(description.split())) / len(words) if words else 0.0
    similarity = fuzz.token_set_ratio(query, description) / 100
    checked = len(matched) + len(missing) + len(conflicting)
    score = (60 * (len(matched) / checked if checked else 0) + 20 * exact_mpn
             + 10 * keywords + 10 * similarity)

    lead = {EXACT: "Part number and all stated specifications verified.",
            COMPATIBLE: "All stated and safety-critical specifications verified.",
            REVIEW: "Not verified; a reviewer must confirm.",
            INCOMPATIBLE: "Rejected on hard technical constraints."}[status]
    explanation = " ".join([lead] + ([("; ".join(notes)).capitalize() + "."] if notes else []))
    return Candidate(product, status, round(score, 1), matched, missing, conflicting, explanation)


def rank(item: LineItem, products: list[SupplierProduct]) -> list[Candidate]:
    mpn = normalize_mpn(item.manufacturer_part_number)
    # Stages 1 and 2: exact part-number hits, plus everything in the requested category.
    pool = [p for p in products
            if (mpn and p.mpn_key == mpn) or (item.category and p.category == item.category)]
    candidates = [evaluate(item, p) for p in pool]
    if not candidates:
        return []
    cheapest = min(c.product.unit_cost for c in candidates if c.status != INCOMPATIBLE) \
        if any(c.status != INCOMPATIBLE for c in candidates) else None
    quantity = item.quantity or 1

    def key(c: Candidate):
        product = c.product
        if c.status == INCOMPATIBLE:
            return (STATUS_ORDER[c.status], -c.score, product.supplier_id, product.sku)
        value = (c.score + 10 * (product.inventory >= quantity)
                 + 8 * float(cheapest / product.unit_cost) + 4 / (1 + product.lead_time_days / 7))
        return (STATUS_ORDER[c.status], -value, product.supplier_id, product.sku)

    return sorted(candidates, key=key)
