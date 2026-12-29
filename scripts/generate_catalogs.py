"""Generate three reproducible synthetic supplier catalogs (all prices and stock are fictional)."""
import random
from decimal import Decimal
from pathlib import Path

import pandas as pd

SEED = 42
ROWS = 100
DATA = Path(__file__).resolve().parents[1] / "data"
SUPPLIERS = {"A": ("SUP-A", "Atlas Industrial Supply"), "B": ("SUP-B", "Borealis Components"),
             "C": ("SUP-C", "Cobalt MRO Direct")}
MATERIAL_NAMES = {  # each supplier spells materials differently
    "316": ("Stainless Steel 316", "SS316", "A4 Stainless"),
    "304": ("Stainless Steel 304", "SS304", "A2 Stainless"),
    "carbon": ("Carbon Steel", "Carbon Stl", "CARBON STEEL"),
    "alloy": ("Alloy Steel", "Alloy Stl", "ALLOY STEEL"),
    "chrome": ("Chrome Steel", "52100 Chrome Steel", "Chrome Stl"),
    "spring": ("Spring Steel", "Spring Steel", "Spring Steel"),
    "nbr": ("Nitrile (NBR)", "NBR", "Buna-N"),
    "fkm": ("FKM", "Viton", "FPM"),
}
FINISH_TEXT = {"zinc": "Zinc Plated", "": ""}


def item(category, product_type, mpn, manufacturer, cost, **specs):
    return dict(category=category, product_type=product_type, mpn=mpn,
                manufacturer=manufacturer, cost=Decimal(cost), **specs)


def master_items():
    """Return (core, extra). Core items include the deliberate look-alike traps."""
    core, extra = [], []
    grades = [("A4-80", "316", "0.42", ""), ("A2-70", "304", "0.31", ""),
              ("A4-70", "316", "0.37", ""), ("8.8", "carbon", "0.14", "zinc"),
              ("10.9", "alloy", "0.22", "")]
    size_factor = {6: "0.5", 8: "0.7", 10: "1", 12: "1.5", 16: "2.6"}
    for d in size_factor:
        for length in (25, 40, 50, 55, 60):
            for grade, material, cost, finish in grades:
                code = grade.replace("-", "").replace(".", "")
                price = (Decimal(cost) * Decimal(size_factor[d]) * (Decimal(length) + 50) / 100)
                row = item("fastener", "hex_bolt", f"HXB-M{d}X{length}-{code}", "Nordbolt",
                           price.quantize(Decimal("0.0001")), material=material, grade=grade,
                           diameter=d, length=length, standard="DIN 933", finish=finish)
                (core if d == 10 and length in (50, 55) else extra).append(row)
    core += [
        item("fastener", "hex_bolt", "HXB-M10X50-A480-F", "Nordbolt", "0.5100", material="316",
             grade="A4-80", diameter=10, length=50, standard="DIN 933", thread_pitch="1.25"),
        item("fastener", "hex_bolt", "HXP-M10X50-A480", "Nordbolt", "0.4000", material="316",
             grade="A4-80", diameter=10, length=50, standard="DIN 931"),
        item("fastener", "socket_head_cap_screw", "SHC-M10X50-A480", "Titan Fixings", "0.5800",
             material="316", grade="A4-80", diameter=10, length=50, standard="DIN 912"),
        item("fastener", "hex_bolt", "HXB-M12X60-UNMARKED", "Titan Fixings", "0.2900",
             material="316", grade="", diameter=12, length=60, standard="DIN 933"),
    ]
    for d, factor in size_factor.items():
        for grade, material, cost in [("A4-80", "316", "0.11"), ("A2-70", "304", "0.08"),
                                      ("8", "carbon", "0.04")]:
            code = grade.replace("-", "")
            price = Decimal(cost) * Decimal(factor)
            row = item("nut", "hex_nut", f"HXN-M{d}-{code}", "Nordbolt", price, material=material,
                       grade=grade, diameter=d, standard="DIN 934")
            (core if d == 10 else extra).append(row)
            extra.append(item("nut", "lock_nut", f"LKN-M{d}-{code}", "Titan Fixings", price * 2,
                              material=material, grade=grade, diameter=d, standard="DIN 985"))
        for material, grade, cost in [("316", "A4", "0.0600"), ("304", "A2", "0.0400"),
                                      ("carbon", "", "0.0150")]:
            tag = grade or "ST"
            row = item("washer", "flat_washer", f"FLW-M{d}-{tag}", "Titan Fixings",
                       Decimal(cost) * Decimal(factor), material=material, grade=grade,
                       diameter=d, standard="DIN 125")
            (core if d == 10 else extra).append(row)
        extra.append(item("washer", "spring_washer", f"SPW-M{d}-ST", "Titan Fixings",
                          Decimal("0.0200") * Decimal(factor), material="spring", grade="",
                          diameter=d, standard="DIN 127"))

    bearings = {"6000": (10, 26, 8), "6201": (12, 32, 10), "6203": (17, 40, 12),
                "6204": (20, 47, 14), "6205": (25, 52, 15), "6206": (30, 62, 16),
                "6305": (25, 62, 17)}
    suffixes = {"SKF": {"2RS": "-2RS", "ZZ": "-2Z"}, "NSK": {"2RS": "DDU", "ZZ": "ZZ"},
                "FAG": {"2RS": "-2RSR", "ZZ": "-2Z"}}
    cost = {"SKF": Decimal("4.20"), "NSK": Decimal("3.60"), "FAG": Decimal("3.85")}
    for number, (bore, outer, width) in bearings.items():
        for brand, codes in suffixes.items():
            for seal, suffix in codes.items():
                # "2RS" is the common SKF trade designation used in the demo RFQ.
                mpn = f"{number}-2RS" if brand == "SKF" and seal == "2RS" else number + suffix
                row = item("ball_bearing", "deep_groove_ball_bearing", mpn, brand,
                           cost[brand] * bore / 25, material="chrome", grade="",
                           inner_diameter=bore, outer_diameter=outer, width=width, seal_type=seal)
                (core if number in ("6205", "6305") else extra).append(row)
    core.append(item("ball_bearing", "deep_groove_ball_bearing", "6205-2RS/C3", "SKF", "4.55",
                     material="chrome", grade="", inner_diameter=25, outer_diameter=52, width=15,
                     seal_type="2RS", clearance="C3"))

    for bore, outer, width in [(20, 35, 7), (25, 40, 7), (25, 52, 7), (30, 47, 7),
                               (35, 52, 8), (40, 62, 8)]:
        for material, cost_text in (("nbr", "0.85"), ("fkm", "2.40")):
            row = item("seal", "oil_seal", f"TC-{bore}X{outer}X{width}-{material.upper()}",
                       "Sealtek", cost_text, material=material, grade="", inner_diameter=bore,
                       outer_diameter=outer, width=width)
            (core if (bore, outer) == (25, 52) else extra).append(row)
    for bore, section in [(10, 2), (15, 2), (20, 3), (25, 3), (30, 3), (40, 4)]:
        for material, cost_text in (("nbr", "0.12"), ("fkm", "0.55")):
            row = item("seal", "o_ring", f"OR-{bore}X{section}-{material.upper()}", "Sealtek",
                       cost_text, material=material, grade="", inner_diameter=bore, width=section)
            (core if bore == 25 else extra).append(row)
    return core, extra


def describe(style: int, row: dict) -> str:
    kind = row["product_type"]
    material = MATERIAL_NAMES[row["material"]][style]
    grade, d, length = row["grade"], row.get("diameter", ""), row.get("length", "")
    finish = FINISH_TEXT[row.get("finish", "")]
    pitch = f"x{row['thread_pitch']}" if row.get("thread_pitch") else ""
    standard = row.get("standard", "")
    name = {"hex_bolt": ("Hex Head Bolt", "BOLT HEX", "hexagon screw"),
            "socket_head_cap_screw": ("Socket Head Cap Screw", "SCREW SHCS", "cap screw hex socket"),
            "hex_nut": ("Hex Nut", "NUT HEX", "hexagon nut"),
            "lock_nut": ("Nylon Insert Lock Nut", "NUT LOCK NYLOC", "self-locking nut"),
            "flat_washer": ("Flat Washer", "WASHER FLAT", "plain washer"),
            "spring_washer": ("Spring Lock Washer", "WASHER SPRING", "split washer"),
            "deep_groove_ball_bearing": ("Deep Groove Ball Bearing", "BRG BALL DG", "ball bearing"),
            "oil_seal": ("Radial Shaft Oil Seal", "SEAL OIL TC", "rotary shaft seal"),
            "o_ring": ("O-Ring", "ORING", "o ring seal")}[kind]
    if row["category"] == "ball_bearing":
        dims = f"{row['inner_diameter']}x{row['outer_diameter']}x{row['width']}"
        extra = f"{row['seal_type']} {row.get('clearance', '')}".strip()
        return (f"{name[0]} {row['mpn']} {dims}mm {extra}", f"{name[1]} {row['mpn']} {dims}",
                f"{row['manufacturer']} {row['mpn']} {name[2]}, {extra}")[style]
    if row["category"] == "seal":
        dims = "x".join(str(row[k]) for k in ("inner_diameter", "outer_diameter", "width") if k in row)
        return (f"{name[0]} {dims}mm {material}", f"{name[1]} {material} {dims}",
                f"{name[2]} {dims} {material}")[style]
    size = (f"M{d}{pitch} x {length}mm", f"{d}{pitch}X{length}", f"M{d}{pitch}-{length}")[style] \
        if length else (f"M{d}", f"M{d}", f"{d}mm")[style]
    parts = {0: [name[0], size, grade, material, standard, finish],
             1: [name[1], material.upper(), size, grade, finish.upper()],
             2: [size, name[2] + ",", material, grade.replace("-", " "), finish]}[style]
    return " ".join(p for p in parts if p)


def build_row(key: str, style: int, row: dict, rng: random.Random, index: int) -> dict:
    supplier_id, supplier_name = SUPPLIERS[key]
    factor = Decimal(rng.randint(92, 110)) / 100
    if key == "C" and row["grade"] == "8.8":
        factor = Decimal("0.75")  # the trap: incompatible look-alike is the cheapest
    inventory = rng.choice([0, 40, 150, 600, 1200, 5000])
    moq = rng.choice([1, 1, 10, 25, 50, 100])
    if row["mpn"] in ("HXB-M10X50-A480", "6205-2RS"):  # keep the demo scenario quotable
        inventory, moq = {"A": (1500, 50), "B": (800, 25), "C": (60, 1)}[key]
    if row["category"] == "ball_bearing":
        moq = min(moq, 10)
    dims = {k: (f"M{row[k]}" if style == 0 and k == "diameter" else f"{row[k]} mm" if style == 2
                else str(row[k])) if k in row else ""
            for k in ("diameter", "length", "inner_diameter", "outer_diameter", "width")}
    sku_prefix = {"A": "AT", "B": "BC", "C": "CMD"}[key]
    return {
        "supplier_id": supplier_id, "supplier_name": supplier_name,
        "sku": f"{sku_prefix}-{10000 + index * 7}", "manufacturer": row["manufacturer"],
        "manufacturer_part_number": row["mpn"], "category": row["category"],
        "product_type": row["product_type"], "description": describe(style, row),
        "material": MATERIAL_NAMES[row["material"]][style], "grade": row["grade"], **dims,
        "thread_pitch": row.get("thread_pitch", ""), "standard": row.get("standard", ""),
        "finish": FINISH_TEXT[row.get("finish", "")], "seal_type": row.get("seal_type", ""),
        "clearance": row.get("clearance", ""),
        "unit_cost": str((row["cost"] * factor).quantize(Decimal("0.0001"))),
        "inventory": inventory, "lead_time_days": rng.randint(*{"A": (2, 7), "B": (4, 12),
                                                                "C": (7, 21)}[key]),
        "moq": moq,
    }


def generate(out_dir: Path = DATA) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    core, extra = master_items()
    paths = []
    for style, key in enumerate("ABC"):
        rng = random.Random(SEED + style)
        chosen = core + rng.sample(extra, ROWS - len(core))
        frame = pd.DataFrame([build_row(key, style, row, rng, i) for i, row in enumerate(chosen)])
        path = out_dir / f"supplier_{key.lower()}.csv"
        frame.to_csv(path, index=False)
        paths.append(path)
    return paths


if __name__ == "__main__":
    for created in generate():
        print(f"wrote {created}")
