"""Print what the demo RFQ actually produces, using a throwaway database."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.seed_database import seed  # noqa: E402
from src import workflow  # noqa: E402
from src.database import make_session_factory  # noqa: E402
from src.extraction import OfflineSampleExtractor, load_samples  # noqa: E402
from src.models import RFQ  # noqa: E402

with tempfile.TemporaryDirectory() as folder:
    factory = make_session_factory(f"sqlite:///{folder}/demo.db")
    seed(factory)
    rfq_id = workflow.submit_rfq(factory, "Demo", load_samples()[0]["text"])
    workflow.process_rfq(factory, rfq_id, OfflineSampleExtractor())
    workflow.select_recommended(factory, rfq_id, "Demo")
    with factory() as session:
        rfq = session.get(RFQ, rfq_id)
        for line in rfq.lines:
            print(f"LINE {line.position}")
            for m in line.matches:
                p = m.product
                print(f"  {m.rank:2} {p.supplier_id} {p.sku} {p.mpn:18} {m.status:20} "
                      f"cost={p.unit_cost} stock={p.inventory} moq={p.moq}"
                      f"{'  <- selected' if p.id == line.selected_product_id else ''}")
        q = rfq.quote
        print(q.status, q.total_price, q.total_cost, q.gross_profit, q.lead_time_days, q.blockers)
