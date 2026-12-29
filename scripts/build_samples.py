"""Write data/sample_rfqs.json: hand-labelled samples and evaluation cases.

Expected outcomes are written by hand from the requirement, not derived from the matcher.
"relevant": part numbers that are verified-acceptable ([] = a human must review).
"reject": look-alike part numbers that must be classified Incompatible.
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "sample_rfqs.json"


def line(source, category, product_type, quantity, relevant, reject, **specs):
    requirements = dict(source_text=source, category=category, product_type=product_type,
                        quantity=quantity, **specs)
    return requirements, dict(relevant=relevant, reject=reject)


def case(case_id, title, text, *lines, delivery=None):
    return {"id": case_id, "title": title, "text": text,
            "extraction": {"line_items": [l[0] for l in lines],
                           "requested_delivery_date": delivery},
            "expected": [l[1] for l in lines]}


def bolt(source, qty, relevant, reject, d="M10", length="50mm", grade="A4-80", **more):
    return line(source, "fastener", "hex_bolt", qty, relevant, reject,
                diameter=d, length=length, grade=grade, **more)


CASES = [
    case("demo", "Stainless bolts and SKF bearings",
         "Hi, we need 200 stainless steel M10 x 50mm A4-80 hex bolts and 100 SKF 6205-2RS "
         "bearings. Please provide pricing and availability.",
         bolt("200 stainless steel M10 x 50mm A4-80 hex bolts", 200, ["HXB-M10X50-A480"],
              ["HXB-M10X50-88", "HXB-M10X50-A270", "HXB-M10X50-A470", "HXB-M10X55-A480",
               "SHC-M10X50-A480"], material="stainless steel"),
         line("100 SKF 6205-2RS bearings", "ball_bearing", "deep_groove_ball_bearing", 100,
              ["6205-2RS"], ["6205DDU", "6205-2RSR", "6205-2Z"], manufacturer="SKF",
              manufacturer_part_number="6205-2RS")),
    case("grade88", "Zinc plated 8.8 carbon bolts",
         "Please quote 500 pcs M10x50 grade 8.8 carbon steel hex bolts, zinc plated.",
         bolt("500 pcs M10x50 grade 8.8 carbon steel hex bolts, zinc plated", 500,
              ["HXB-M10X50-88"], ["HXB-M10X50-A480", "HXB-M10X50-109", "HXB-M10X55-88"],
              grade="8.8", material="carbon steel", finish="zinc plated")),
    case("a270", "A2-70 bolts",
         "Need 300 A2-70 hex head bolts M10 x 50.",
         bolt("300 A2-70 hex head bolts M10 x 50", 300, ["HXB-M10X50-A270"],
              ["HXB-M10X50-A480", "HXB-M10X50-A470", "HXB-M10X50-88"], length="50",
              grade="A2-70")),
    case("short_form", "Terse bolt wording",
         "stainless hex bolt 10x55 A4-80 qty 150",
         bolt("stainless hex bolt 10x55 A4-80", 150, ["HXB-M10X55-A480"],
              ["HXB-M10X50-A480", "HXB-M10X55-A270", "HXB-M10X55-88"], d="10", length="55",
              material="stainless")),
    case("hdg_mismatch", "Unavailable finish",
         "Quote 100 M10 x 50 grade 8.8 hex bolts, hot dip galvanized.",
         bolt("100 M10 x 50 grade 8.8 hex bolts, hot dip galvanized", 100, [],
              ["HXB-M10X50-88"], length="50", grade="8.8", finish="hot dip galvanized")),
    case("fine_pitch", "Fine thread",
         "We require 100 M10x1.25 x 50mm A4-80 hex bolts.",
         bolt("100 M10x1.25 x 50mm A4-80 hex bolts", 100, ["HXB-M10X50-A480-F"],
              ["HXB-M10X50-A270"], thread_pitch="1.25")),
    case("socket", "Socket head cap screws",
         "80 off socket head cap screws M10 x 50mm A4-80 please.",
         line("80 off socket head cap screws M10 x 50mm A4-80", "fastener",
              "socket_head_cap_screw", 80, ["SHC-M10X50-A480"], ["HXB-M10X50-A480"],
              diameter="M10", length="50mm", grade="A4-80")),
    case("length_unavailable", "Unstocked length",
         "Looking for 100 M10 x 90mm A4-80 hex bolts.",
         bolt("100 M10 x 90mm A4-80 hex bolts", 100, [],
              ["HXB-M10X50-A480", "HXB-M10X55-A480"], length="90mm")),
    case("no_grade", "Grade missing",
         "Please price 200 stainless M10 x 50mm hex bolts.",
         bolt("200 stainless M10 x 50mm hex bolts", 200, [], ["HXB-M10X50-88"], grade=None,
              material="stainless")),
    case("no_length", "Length missing",
         "We need 250 A4-80 M10 hex bolts.",
         bolt("250 A4-80 M10 hex bolts", 250, [], ["HXB-M10X50-A270", "HXB-M10X50-88"],
              length=None)),
    case("nuts", "A4-80 nuts",
         "Send pricing for 400 M10 A4-80 hex nuts.",
         line("400 M10 A4-80 hex nuts", "nut", "hex_nut", 400, ["HXN-M10-A480"],
              ["HXN-M10-A270", "HXN-M10-8", "LKN-M10-A480"], diameter="M10", grade="A4-80")),
    case("carbon_nuts", "Class 8 nuts",
         "1000 x M10 class 8 carbon steel hex nuts",
         line("1000 x M10 class 8 carbon steel hex nuts", "nut", "hex_nut", 1000, ["HXN-M10-8"],
              ["HXN-M10-A480", "HXN-M10-A270"], diameter="M10", grade="class 8",
              material="carbon steel")),
    case("washers", "A4 washers",
         "600 flat washers M10 in A4 stainless.",
         line("600 flat washers M10 in A4 stainless", "washer", "flat_washer", 600,
              ["FLW-M10-A4"], ["FLW-M10-A2", "FLW-M10-ST"], diameter="M10", grade="A4",
              material="A4 stainless")),
    case("washers_316", "316 washers",
         "Need 500 SS316 flat washers 10mm.",
         line("500 SS316 flat washers 10mm", "washer", "flat_washer", 500, ["FLW-M10-A4"],
              ["FLW-M10-A2", "FLW-M10-ST"], diameter="10mm", material="SS316")),
    case("brg_nsk", "NSK bearing",
         "Please quote 40 NSK 6205DDU bearings.",
         line("40 NSK 6205DDU bearings", "ball_bearing", "deep_groove_ball_bearing", 40,
              ["6205DDU"], ["6205-2RS", "6205ZZ", "6205-2RSR"], manufacturer="NSK",
              manufacturer_part_number="6205DDU")),
    case("brg_shielded", "Shielded bearing by part number",
         "25 pieces SKF 6205-2Z",
         line("25 pieces SKF 6205-2Z", "ball_bearing", "deep_groove_ball_bearing", 25,
              ["6205-2Z"], ["6205ZZ", "6205DDU"], manufacturer="SKF",
              manufacturer_part_number="6205-2Z")),
    case("brg_c3", "C3 clearance",
         "We need 20 SKF 6205-2RS/C3 bearings.",
         line("20 SKF 6205-2RS/C3 bearings", "ball_bearing", "deep_groove_ball_bearing", 20,
              ["6205-2RS/C3"], ["6205DDU"], manufacturer="SKF",
              manufacturer_part_number="6205-2RS/C3")),
    case("brg_dims", "Bearing by dimensions",
         "Need 60 rubber sealed (2RS) deep groove ball bearings 25x62x17mm.",
         line("60 rubber sealed (2RS) deep groove ball bearings 25x62x17mm", "ball_bearing",
              "deep_groove_ball_bearing", 60, ["6305-2RS", "6305DDU", "6305-2RSR"],
              ["6305-2Z", "6305ZZ", "6205-2RS"], inner_diameter="25", outer_diameter="62",
              width="17mm", seal_type="2RS")),
    case("brg_no_seal", "Bearing seal type missing",
         "30 ball bearings, 25x52x15mm.",
         line("30 ball bearings, 25x52x15mm", "ball_bearing", "deep_groove_ball_bearing", 30,
              [], ["6305-2RS"], inner_diameter="25", outer_diameter="52", width="15mm")),
    case("seal_fkm", "Viton oil seals",
         "50 Viton oil seals 25x52x7.",
         line("50 Viton oil seals 25x52x7", "seal", "oil_seal", 50, ["TC-25X52X7-FKM"],
              ["TC-25X52X7-NBR", "TC-25X40X7-FKM"], material="Viton", inner_diameter="25",
              outer_diameter="52", width="7")),
    case("seal_nbr", "Nitrile oil seals",
         "Quote 120 nitrile radial shaft seals 25 x 52 x 7 mm.",
         line("120 nitrile radial shaft seals 25 x 52 x 7 mm", "seal", "oil_seal", 120,
              ["TC-25X52X7-NBR"], ["TC-25X52X7-FKM", "TC-30X47X7-NBR"], material="nitrile",
              inner_diameter="25", outer_diameter="52", width="7 mm")),
    case("oring", "O-rings",
         "200 NBR o-rings, 25mm ID x 3mm cross section.",
         line("200 NBR o-rings, 25mm ID x 3mm cross section", "seal", "o_ring", 200,
              ["OR-25X3-NBR"], ["OR-25X3-FKM", "OR-20X3-NBR"], material="NBR",
              inner_diameter="25mm", width="3mm")),
    case("certificate", "Certificate requirement",
         "100 M10 x 50mm A4-80 hex bolts with EN 10204 3.1 material certificate.",
         bolt("100 M10 x 50mm A4-80 hex bolts with EN 10204 3.1 material certificate", 100, [],
              ["HXB-M10X50-A270"], other_requirements=["EN 10204 3.1 certificate"])),
    case("multi", "Three-line maintenance order",
         "Maintenance order: 100 M12 x 40mm A4-80 hex bolts, 100 M12 A4-80 hex nuts and "
         "200 M12 A4 flat washers. Needed by 2027-02-15.",
         bolt("100 M12 x 40mm A4-80 hex bolts", 100, ["HXB-M12X40-A480"],
              ["HXB-M10X50-A480"], d="M12", length="40mm"),
         line("100 M12 A4-80 hex nuts", "nut", "hex_nut", 100, ["HXN-M12-A480"],
              ["HXN-M10-A480"], diameter="M12", grade="A4-80"),
         line("200 M12 A4 flat washers", "washer", "flat_washer", 200, ["FLW-M12-A4"],
              ["FLW-M10-A4"], diameter="M12", grade="A4"),
         delivery="2027-02-15"),
]

if __name__ == "__main__":
    OUT.write_text(json.dumps(CASES, indent=1) + "\n")
    print(f"wrote {len(CASES)} cases to {OUT}")
