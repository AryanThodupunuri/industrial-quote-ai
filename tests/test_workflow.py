from decimal import Decimal

import pytest
from sqlalchemy import select

from src import audit, matching, workflow
from src.extraction import ExtractionError, OfflineSampleExtractor, load_samples
from src.models import RFQ, SupplierProduct

SAMPLES = {s["id"]: s for s in load_samples()}


def run(factory, key):
    rfq_id = workflow.submit_rfq(factory, "Acme", SAMPLES[key]["text"])
    workflow.process_rfq(factory, rfq_id, OfflineSampleExtractor())
    return rfq_id


def get(factory, rfq_id):
    with factory() as session:
        rfq = session.get(RFQ, rfq_id)
        for line in rfq.lines:
            _ = [m.product.supplier.name for m in line.matches]
        if rfq.quote:
            _ = rfq.quote.lines
        return rfq


def test_multiple_lines_to_approval(factory):
    rfq_id = run(factory, "demo")
    assert get(factory, rfq_id).status == "Matched"
    assert workflow.select_recommended(factory, rfq_id, "Pat") == 2
    workflow.price_quote(factory, rfq_id, Decimal("0.30"))
    rfq = get(factory, rfq_id)
    assert rfq.status == "Draft quote" and len(rfq.quote.lines) == 2
    assert rfq.quote.total_price == sum(l.line_total for l in rfq.quote.lines)
    assert rfq.quote.gross_margin >= Decimal("0.30")
    workflow.approve(factory, rfq_id, "Pat")
    assert get(factory, rfq_id).status == "Approved"
    with factory() as session:
        events = [e.event for e in audit.history(session, rfq_id)]
    assert events[0] == "rfq_received" and events[-1] == "quote_approved"
    with pytest.raises(workflow.WorkflowError):
        workflow.price_quote(factory, rfq_id, Decimal("0.20"))


def test_cannot_approve_with_unresolved_line(factory):
    rfq_id = run(factory, "demo")
    line = get(factory, rfq_id).lines[0]
    workflow.select_product(factory, rfq_id, line.id, line.matches[0].product_id, "Pat")
    with pytest.raises(workflow.WorkflowError):
        workflow.approve(factory, rfq_id, "Pat")


def test_insufficient_stock_blocks_approval(factory):
    rfq_id = run(factory, "demo")
    workflow.select_recommended(factory, rfq_id, "Pat")
    line = get(factory, rfq_id).lines[1]
    short = next(m for m in line.matches if m.product.supplier_id == "SUP-C"
                 and m.status == matching.EXACT)
    workflow.select_product(factory, rfq_id, line.id, short.product_id, "Pat")
    assert get(factory, rfq_id).status == "Requires review"
    with pytest.raises(workflow.WorkflowError, match="insufficient stock"):
        workflow.approve(factory, rfq_id, "Pat")


def test_incompatible_and_unexplained_review_selections_refused(factory):
    rfq_id = run(factory, "demo")
    line = get(factory, rfq_id).lines[0]
    for status in (matching.INCOMPATIBLE, matching.REVIEW):
        match = next(m for m in line.matches if m.status == status)
        with pytest.raises(workflow.WorkflowError):
            workflow.select_product(factory, rfq_id, line.id, match.product_id, "Pat")


def test_completing_missing_requirement_rematches(factory):
    rfq_id = run(factory, "no_grade")
    assert get(factory, rfq_id).status == "Requires review"
    line = get(factory, rfq_id).lines[0]
    workflow.update_requirements(factory, rfq_id, line.id, {"grade": "A4-80"}, "Pat")
    assert get(factory, rfq_id).status == "Matched"


def test_catalog_change_forces_re_review(factory):
    rfq_id = run(factory, "demo")
    workflow.select_recommended(factory, rfq_id, "Pat")
    chosen = get(factory, rfq_id).quote.lines[0].product_id
    with factory.begin() as session:
        session.scalar(select(SupplierProduct).filter_by(id=chosen)).unit_cost = Decimal("9")
    with pytest.raises(workflow.WorkflowError, match="repriced"):
        workflow.approve(factory, rfq_id, "Pat")
    workflow.approve(factory, rfq_id, "Pat")


def test_extraction_failure_is_persisted(factory):
    rfq_id = workflow.submit_rfq(factory, "Acme", "unknown text")
    with pytest.raises(ExtractionError):
        workflow.process_rfq(factory, rfq_id, OfflineSampleExtractor())
    assert get(factory, rfq_id).status == "Requires review"


def test_rejection_is_final(factory):
    rfq_id = run(factory, "demo")
    workflow.reject(factory, rfq_id, "Pat", "customer cancelled")
    with pytest.raises(workflow.WorkflowError):
        workflow.approve(factory, rfq_id, "Pat")
