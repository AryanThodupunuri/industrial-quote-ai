"""Terminology normalization and idempotent, validated CSV ingestion."""
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit
from .models import Supplier, SupplierProduct

REQUIRED_COLUMNS = [
    "supplier_id", "supplier_name", "sku", "manufacturer", "manufacturer_part_number",
    "category", "description", "material", "grade", "diameter", "length",
    "unit_cost", "inventory", "lead_time_days", "moq"]
SPEC_COLUMNS = [
    "product_type", "material", "grade", "diameter", "length", "inner_diameter",
    "outer_diameter", "width", "thread_pitch", "standard", "finish", "seal_type", "clearance"]
DIMENSION_FIELDS = {"diameter", "length", "inner_diameter", "outer_diameter", "width", "thread_pitch"}
CATEGORIES = {"fastener", "nut", "washer", "ball_bearing", "seal"}

MANUFACTURERS = {
    "skf": "SKF", "skf group": "SKF", "nsk": "NSK", "nsk ltd": "NSK", "fag": "FAG",
    "schaeffler fag": "FAG", "nordbolt": "Nordbolt", "nord bolt": "Nordbolt",
    "titan fixings": "Titan Fixings", "titan": "Titan Fixings",
    "sealtek": "Sealtek", "seal-tek": "Sealtek"}


def _clean(value) -> str:
    return " ".join(str(value or "").lower().split())


def normalize_manufacturer(value: str | None) -> str | None:
    text = _clean(value).rstrip(".")
    return MANUFACTURERS.get(text, str(value).strip()) if text else None


def normalize_mpn(value: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def normalize_material(value: str | None) -> str | None:
    text = re.sub(r"[-_]", " ", _clean(value))
    if not text:
        return None
    if re.search(r"\b(316l?|a4|1\.4401|1\.4404)\b|\bss316", text):
        return "stainless_316"
    if re.search(r"\b(304|a2|18.8|1\.4301)\b|\bss304", text):
        return "stainless_304"
    if "stainless" in text or text in {"ss", "inox"}:
        return "stainless"
    for pattern, name in [
            (r"chrome|52100|100cr6", "chrome_steel"), (r"carbon", "carbon_steel"),
            (r"alloy", "alloy_steel"), (r"spring steel", "spring_steel"),
            (r"brass", "brass"), (r"nylon|polyamide", "nylon"),
            (r"\b(nbr|nitrile|buna)", "nbr"), (r"\b(fkm|fpm|viton)", "fkm"),
            (r"\bepdm\b", "epdm"), (r"^steel$", "steel")]:
        if re.search(pattern, text):
            return name
    return text.replace(" ", "_")


def normalize_grade(value: str | None) -> str | None:
    text = _clean(value).upper().removeprefix("GRADE").removeprefix("CLASS").strip()
    text = re.sub(r"^(A[24])[\s-]*(\d{2})$", r"\1-\2", text)
    return text or None


def normalize_dimension(value: str | None) -> str | None:
    """Return millimetres as canonical text. Unparseable values are kept verbatim."""
    text = _clean(value).replace(",", ".")
    if not text:
        return None
    match = re.fullmatch(
        r"(?:m\s*)?(\d+(?:\.\d+)?|\d+/\d+|\d+[- ]\d+/\d+)\s*(mm|cm|in|inch|inches|\")?", text)
    if not match:
        return text
    number, unit = match.groups()
    parts = re.split(r"[- ](?=\d+/)", number)
    total = Decimal(0)
    for part in parts:
        top, _, bottom = part.partition("/")
        if bottom and Decimal(bottom) == 0:
            return text
        total += Decimal(top) / Decimal(bottom or 1)
    total *= {"cm": Decimal(10), "in": Decimal("25.4"), "inch": Decimal("25.4"),
              "inches": Decimal("25.4"), '"': Decimal("25.4")}.get(unit, Decimal(1))
    return format(total.normalize(), "f")


def normalize_standard(value: str | None) -> str | None:
    """Map common ISO standards onto their closest DIN counterpart."""
    text = re.sub(r"[^A-Z0-9]", "", (value or "").upper())
    return {"ISO4017": "DIN933", "ISO4014": "DIN931", "ISO4762": "DIN912",
            "ISO4032": "DIN934", "ISO7089": "DIN125"}.get(text, text) or None


def normalize_finish(value: str | None) -> str | None:
    text = re.sub(r"[-_]", " ", _clean(value))
    if not text:
        return None
    for pattern, name in [(r"hot dip|hdg", "hot_dip_galvanized"), (r"zinc|\bzp\b", "zinc_plated"),
                          (r"black", "black_oxide"), (r"plain|self colou?r|uncoated", "plain")]:
        if re.search(pattern, text):
            return name
    return text.replace(" ", "_")


def normalize_seal_type(value: str | None) -> str | None:
    text = re.sub(r"[^A-Z0-9]", "", (value or "").upper())
    if text in {"2RS", "2RS1", "2RSH", "2RSR", "DDU", "RUBBERSEALED", "2RUBBERSEALS"}:
        return "2RS"
    if text in {"ZZ", "2Z", "METALSHIELDED", "SHIELDED"}:
        return "ZZ"
    return text or None


def normalize_spec(name: str, value: str | None) -> str | None:
    if name in DIMENSION_FIELDS:
        return normalize_dimension(value)
    function = {"material": normalize_material, "grade": normalize_grade,
                "standard": normalize_standard, "finish": normalize_finish,
                "seal_type": normalize_seal_type}.get(name)
    if function:
        return function(value)
    text = _clean(value)
    return text.upper() if name == "clearance" and text else (text or None)


@dataclass
class ImportReport:
    source: str
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    duplicates: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _parse_row(row: dict) -> dict:
    for column in ("supplier_id", "supplier_name", "sku", "description", "category"):
        if not row[column].strip():
            raise ValueError(f"'{column}' is required")
    category = row["category"].strip().lower()
    if category not in CATEGORIES:
        raise ValueError(f"unknown category '{category}'")
    try:
        cost = Decimal(row["unit_cost"].strip())
    except InvalidOperation:
        raise ValueError(f"unit_cost '{row['unit_cost']}' is not a number") from None
    if not cost.is_finite() or cost <= 0:
        raise ValueError("unit_cost must be a positive number")
    numbers = {}
    for column, minimum in (("inventory", 0), ("lead_time_days", 0), ("moq", 1)):
        raw = row[column].strip()
        if not re.fullmatch(r"\d+", raw) or int(raw) < minimum:
            raise ValueError(f"{column} must be a whole number >= {minimum}, got '{raw}'")
        numbers[column] = int(raw)
    return dict(
        manufacturer=normalize_manufacturer(row["manufacturer"]) or "Unbranded",
        mpn=row["manufacturer_part_number"].strip(),
        mpn_key=normalize_mpn(row["manufacturer_part_number"]),
        category=category,
        description=row["description"].strip(),
        attributes={name: normalize_spec(name, row.get(name)) for name in SPEC_COLUMNS},
        unit_cost=cost, **numbers)


def ingest_csv(session: Session, path: str | Path) -> ImportReport:
    """Upsert a supplier file keyed on (supplier_id, sku). The caller owns the transaction."""
    report = ImportReport(source=Path(path).name)
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (OSError, ValueError) as error:
        report.errors.append(f"could not read file: {error}")
        return report
    missing = [c for c in REQUIRED_COLUMNS if c not in frame.columns]
    if missing:
        report.errors.append(f"missing columns: {', '.join(missing)}")
        return report

    seen: set[tuple[str, str]] = set()
    for number, row in enumerate(frame.to_dict("records"), start=2):
        try:
            values = _parse_row(row)
        except ValueError as error:
            report.errors.append(f"row {number}: {error}")
            continue
        supplier_id, sku = row["supplier_id"].strip(), row["sku"].strip()
        if (supplier_id, sku) in seen:
            report.duplicates.append(f"row {number}: duplicate {supplier_id}/{sku} (first row kept)")
            continue
        seen.add((supplier_id, sku))
        if session.get(Supplier, supplier_id) is None:
            session.add(Supplier(id=supplier_id, name=row["supplier_name"].strip()))
            session.flush()
        product = session.scalar(select(SupplierProduct).filter_by(supplier_id=supplier_id, sku=sku))
        if product is None:
            session.add(SupplierProduct(supplier_id=supplier_id, sku=sku, **values))
            report.inserted += 1
        elif any(getattr(product, key) != value for key, value in values.items()):
            for key, value in values.items():
                setattr(product, key, value)
            report.updated += 1
        else:
            report.unchanged += 1
    session.flush()
    audit.record(session, None, "catalog_imported", source=report.source,
                 inserted=report.inserted, updated=report.updated,
                 unchanged=report.unchanged, errors=len(report.errors),
                 duplicates=len(report.duplicates))
    return report
