"""Import the three supplier catalogs. Safe to run repeatedly."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from src.database import make_session_factory, transaction  # noqa: E402
from src.ingestion import ingest_csv  # noqa: E402


def seed(factory) -> list:
    with transaction(factory) as session:
        return [ingest_csv(session, ROOT / "data" / f"supplier_{key}.csv") for key in "abc"]


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    reports = seed(make_session_factory())
    for report in reports:
        print(f"{report.source}: inserted={report.inserted} updated={report.updated} "
              f"unchanged={report.unchanged} duplicates={len(report.duplicates)} "
              f"errors={len(report.errors)}")
        for message in report.errors + report.duplicates:
            print(f"  {message}")
    sys.exit(1 if any(r.errors for r in reports) else 0)
