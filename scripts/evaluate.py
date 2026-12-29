"""Synthetic-data matching benchmark. Uses the hand-written extractions, so it measures
the matcher only, not language-model extraction."""
import json
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from scripts.seed_database import seed  # noqa: E402
from src import matching  # noqa: E402
from src.database import make_session_factory  # noqa: E402
from src.extraction import OfflineSampleExtractor, load_samples  # noqa: E402
from src.ingestion import normalize_mpn  # noqa: E402
from src.models import SupplierProduct  # noqa: E402

REPEATS = 5


def run() -> dict:
    samples = load_samples()
    extractor = OfflineSampleExtractor(samples)
    with tempfile.TemporaryDirectory() as folder:
        factory = make_session_factory(f"sqlite:///{folder}/eval.db")
        seed(factory)
        with factory() as session:
            products = list(session.scalars(select(SupplierProduct)))

    top1 = scored = rejected = must_reject = abstained = review_lines = unsafe = lines = 0
    recall, latencies, failures = [], [], []
    for sample in samples:
        items = extractor.extract(sample["text"]).line_items
        for number, (item, expected) in enumerate(zip(items, sample["expected"]), start=1):
            lines += 1
            for _ in range(REPEATS):
                start = time.perf_counter()
                ranked = matching.rank(item, products)
                latencies.append((time.perf_counter() - start) * 1000)
            status = {c.product.id: c.status for c in ranked}
            keys = {normalize_mpn(m) for m in expected["relevant"]}
            relevant = {p.id for p in products if p.mpn_key in keys}
            accepted = [c for c in ranked if c.status in matching.ACCEPTABLE]
            unsafe += sum(c.product.id not in relevant for c in accepted)
            if relevant:
                scored += 1
                hit = bool(accepted) and accepted[0].product.id in relevant
                top1 += hit
                found = sum(c.product.id in relevant for c in accepted[:3])
                recall.append(found / min(3, len(relevant)))
                if not hit or recall[-1] < 1:
                    failures.append(f"{sample['id']} line {number}: top1={hit} "
                                    f"recall@3={recall[-1]:.2f}")
            else:
                review_lines += 1
                abstained += not accepted
                if accepted:
                    failures.append(f"{sample['id']} line {number}: should require review")
            trap_keys = {normalize_mpn(m) for m in expected["reject"]}
            for product in (p for p in products if p.mpn_key in trap_keys):
                must_reject += 1
                # Outside the category filter counts as rejected too.
                if status.get(product.id, matching.INCOMPATIBLE) == matching.INCOMPATIBLE:
                    rejected += 1
                else:
                    failures.append(f"{sample['id']} line {number}: {product.mpn} not rejected")

    latencies.sort()
    return {
        "benchmark": "synthetic data", "rfqs": len(samples), "line_items": lines,
        "catalog_products": len(products),
        "top1_accuracy": f"{top1}/{scored} ({top1 / scored:.1%})",
        "top3_recall": f"{sum(recall) / len(recall):.1%} (mean over {len(recall)} lines)",
        "incompatible_rejection_rate": f"{rejected}/{must_reject} ({rejected / must_reject:.1%})",
        "review_lines_correctly_withheld": f"{abstained}/{review_lines}",
        "unexpected_verified_candidates": unsafe,
        "latency_ms_per_line_mean": round(statistics.mean(latencies), 2),
        "latency_ms_per_line_p95": round(latencies[int(0.95 * (len(latencies) - 1))], 2),
        "environment": f"Python {platform.python_version()}, {platform.system()} "
                       f"{platform.machine()}",
        "failures": failures,
    }


if __name__ == "__main__":
    results = run()
    (ROOT / "data" / "evaluation_results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
