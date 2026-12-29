"""RFQ lifecycle. Each public function is one transaction (the future API surface)."""
import logging
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit, matching, pricing
from .database import transaction
from .extraction import MAX_RFQ_CHARS, ExtractionError
from .models import (RFQ, ProductMatch, Quote, QuoteLineItem, RFQLineItem, SupplierProduct,
                     utcnow)
from .schemas import LineItem

log = logging.getLogger("industrial_quote")

RECEIVED, EXTRACTED, NEEDS_REVIEW = "Received", "Extracted", "Requires review"
MATCHED, DRAFT, APPROVED, REJECTED = "Matched", "Draft quote", "Approved", "Rejected"
FINAL = {APPROVED, REJECTED}
MAX_REJECTED_STORED = 10


class WorkflowError(ValueError):
    pass


def _open_rfq(session: Session, rfq_id: int) -> RFQ:
    rfq = session.get(RFQ, rfq_id)
    if rfq is None:
        raise WorkflowError(f"RFQ {rfq_id} not found")
    if rfq.status in FINAL:
        raise WorkflowError(f"RFQ {rfq_id} is {rfq.status.lower()} and can no longer change")
    return rfq


def submit_rfq(factory, customer: str, text: str) -> int:
    customer, text = customer.strip(), text.strip()
    if not customer or not text:
        raise WorkflowError("Customer name and RFQ text are required")
    if len(customer) > 200 or len(text) > MAX_RFQ_CHARS:
        raise WorkflowError(f"Input too long (RFQ limit {MAX_RFQ_CHARS} characters)")
    with transaction(factory) as session:
        rfq = RFQ(customer=customer, raw_text=text, status=RECEIVED)
        session.add(rfq)
        session.flush()
        audit.record(session, rfq.id, "rfq_received", characters=len(text))
        return rfq.id


def _match_line(session: Session, line: RFQLineItem, products: list[SupplierProduct]) -> None:
    candidates = matching.rank(LineItem.model_validate(line.requirements), products)
    usable = [c for c in candidates if c.status != matching.INCOMPATIBLE]
    rejected = [c for c in candidates if c.status == matching.INCOMPATIBLE]
    line.matches.clear()
    line.selected_product_id = line.review_note = None
    session.flush()
    for position, c in enumerate(usable + rejected[:MAX_REJECTED_STORED], start=1):
        line.matches.append(ProductMatch(
            product_id=c.product.id, rank=position, score=c.score, status=c.status,
            matched=c.matched, missing=c.missing, conflicting=c.conflicting,
            explanation=c.explanation))
    audit.record(session, line.rfq_id, "line_matched", line=line.position,
                 candidates=len(usable), rejected=len(rejected))


def _match_status(rfq: RFQ) -> str:
    ready = all(line.requirements.get("quantity")
                and any(m.status in matching.ACCEPTABLE for m in line.matches)
                for line in rfq.lines)
    return MATCHED if ready else NEEDS_REVIEW


def process_rfq(factory, rfq_id: int, extractor) -> str:
    """Extract, validate and match. Returns the resulting status."""
    with factory() as session:
        rfq = session.get(RFQ, rfq_id)
        if rfq is None or rfq.lines or rfq.status in FINAL:
            raise WorkflowError("RFQ does not exist or was already processed")
        text = rfq.raw_text
    try:
        result = extractor.extract(text)  # network call stays outside any transaction
    except ExtractionError as error:
        with transaction(factory) as session:
            rfq = _open_rfq(session, rfq_id)
            rfq.status, rfq.notes = NEEDS_REVIEW, [str(error)]
            audit.record(session, rfq_id, "extraction_failed", error=str(error))
        raise

    with transaction(factory) as session:
        rfq = _open_rfq(session, rfq_id)
        if rfq.lines:
            raise WorkflowError("RFQ was already processed")
        rfq.extraction_mode = extractor.mode
        rfq.delivery_date = result.requested_delivery_date
        rfq.status = EXTRACTED
        for position, item in enumerate(result.line_items, start=1):
            rfq.lines.append(RFQLineItem(position=position, requirements=item.model_dump()))
        audit.record(session, rfq_id, "requirements_extracted", mode=extractor.mode,
                     lines=len(result.line_items))
        session.flush()
        products = list(session.scalars(select(SupplierProduct)))
        if not products:
            raise WorkflowError("The catalog is empty. Run scripts/seed_database.py first.")
        for line in rfq.lines:
            _match_line(session, line, products)
        session.flush()
        rfq.status = _match_status(rfq)
        audit.record(session, rfq_id, "status_changed", status=rfq.status)
        return rfq.status


def update_requirements(factory, rfq_id: int, line_id: int, changes: dict, actor: str) -> None:
    """A human corrects or completes requirements; the line is re-validated and re-matched."""
    if not actor.strip():
        raise WorkflowError("Reviewer name is required")
    with transaction(factory) as session:
        rfq = _open_rfq(session, rfq_id)
        line = next((l for l in rfq.lines if l.id == line_id), None)
        if line is None:
            raise WorkflowError("Line item not found on this RFQ")
        updated = LineItem.model_validate({**line.requirements, **changes}).model_dump()
        diff = {k: [line.requirements.get(k), v] for k, v in updated.items()
                if line.requirements.get(k) != v}
        if not diff:
            return
        line.requirements = updated
        _discard_quote(session, rfq)
        _match_line(session, line, list(session.scalars(select(SupplierProduct))))
        session.flush()
        audit.record(session, rfq_id, "requirements_edited", actor=actor.strip(),
                     line=line.position, changes=diff)
        rfq.status = _match_status(rfq)


def select_product(factory, rfq_id: int, line_id: int, product_id: int,
                   actor: str, note: str = "") -> None:
    if not actor.strip():
        raise WorkflowError("Reviewer name is required")
    with transaction(factory) as session:
        rfq = _open_rfq(session, rfq_id)
        line = next((l for l in rfq.lines if l.id == line_id), None)
        match = line and next((m for m in line.matches if m.product_id == product_id), None)
        if match is None:
            raise WorkflowError("Product is not a candidate for this line item")
        if match.status == matching.INCOMPATIBLE:
            raise WorkflowError("Incompatible products cannot be selected")
        if match.status == matching.REVIEW and len(note.strip()) < 10:
            raise WorkflowError("This candidate is unverified: enter a review note "
                                "(at least 10 characters) explaining how it was confirmed")
        line.selected_product_id = product_id
        line.review_note = note.strip() if match.status == matching.REVIEW else None
        audit.record(session, rfq_id, "product_selected", actor=actor.strip(),
                     line=line.position, sku=match.product.sku,
                     supplier=match.product.supplier_id, compatibility=match.status,
                     note=line.review_note)
        session.flush()
        margin = rfq.quote.target_margin if rfq.quote else pricing.DEFAULT_MARGIN
        if all(l.selected_product_id for l in rfq.lines):
            _build_quote(session, rfq, margin)
        else:
            rfq.status = _match_status(rfq)


def select_recommended(factory, rfq_id: int, actor: str) -> int:
    """Select the best verified, fully stocked, MOQ-satisfying candidate per open line."""
    with factory() as session:
        rfq = _open_rfq(session, rfq_id)
        picks = []
        for line in rfq.lines:
            quantity = line.requirements.get("quantity")
            if line.selected_product_id or not quantity:
                continue
            best = next((m for m in line.matches if m.status in matching.ACCEPTABLE
                         and m.product.moq <= quantity <= m.product.inventory), None)
            if best:
                picks.append((line.id, best.product_id))
    for line_id, product_id in picks:
        select_product(factory, rfq_id, line_id, product_id, actor)
    return len(picks)


def _discard_quote(session: Session, rfq: RFQ) -> None:
    if rfq.quote:
        rfq.quote = None
        session.flush()


def _build_quote(session: Session, rfq: RFQ, margin: Decimal) -> Quote:
    """(Re)price the draft from current catalog data."""
    pricing.validate_margin(margin)
    priced, rows, blockers, warnings = [], [], [], []
    for line in rfq.lines:
        label = f"Line {line.position}"
        quantity = line.requirements.get("quantity")
        product = (session.get(SupplierProduct, line.selected_product_id)
                   if line.selected_product_id else None)
        if product is None:
            blockers.append(f"{label}: no product selected")
            continue
        if not quantity:
            blockers.append(f"{label}: quantity is missing")
            continue
        # Re-check compatibility so a catalog change cannot slip through.
        check = matching.evaluate(LineItem.model_validate(line.requirements), product)
        if check.status == matching.INCOMPATIBLE:
            blockers.append(f"{label}: selected product is no longer compatible")
        elif check.status == matching.REVIEW:
            if line.review_note:
                warnings.append(f"{label}: unverified product accepted by reviewer: "
                                f"{line.review_note}")
            else:
                blockers.append(f"{label}: selected product needs review")
        try:
            result = pricing.price_line(quantity, product.unit_cost, product.inventory,
                                        product.moq, product.lead_time_days, margin)
        except pricing.PricingError as error:
            blockers.append(f"{label}: {error}")
            continue
        blockers.extend(f"{label}: {issue}" for issue in result.issues)
        for note in line.requirements.get("missing_or_ambiguous", []):
            warnings.append(f"{label}: {note}")
        priced.append(result)
        rows.append(QuoteLineItem(
            rfq_line_id=line.id, product_id=product.id, sku=product.sku,
            supplier_name=product.supplier.name, description=product.description,
            quantity=quantity, unit_cost=result.unit_cost, unit_price=result.unit_price,
            line_cost=result.line_cost, line_total=result.line_total,
            lead_time_days=result.lead_time_days))
    summary = pricing.totals(priced)
    if rfq.delivery_date:
        earliest = date.today() + timedelta(days=summary.lead_time_days)
        if date.fromisoformat(rfq.delivery_date) < earliest:
            warnings.append(f"Requested delivery {rfq.delivery_date} is before the estimated "
                            f"{earliest.isoformat()}")
    quote = rfq.quote or Quote(rfq_id=rfq.id)
    rfq.quote = quote
    quote.status, quote.target_margin = DRAFT, margin
    for name, value in vars(summary).items():
        setattr(quote, name, value)
    quote.blockers, quote.warnings, quote.lines = blockers, warnings, rows
    rfq.status = NEEDS_REVIEW if blockers else DRAFT
    session.flush()
    audit.record(session, rfq.id, "quote_priced", margin=str(margin),
                 total=str(quote.total_price), blockers=len(blockers))
    return quote


def price_quote(factory, rfq_id: int, margin: Decimal) -> None:
    with transaction(factory) as session:
        _build_quote(session, _open_rfq(session, rfq_id), margin)


def _snapshot(quote: Quote):
    return (quote.total_price, quote.total_cost, quote.lead_time_days,
            sorted((l.product_id, l.quantity, l.unit_price) for l in quote.lines))


def approve(factory, rfq_id: int, approver: str) -> None:
    if not approver.strip():
        raise WorkflowError("Approver name is required")
    problem = None
    with transaction(factory) as session:
        rfq = _open_rfq(session, rfq_id)
        if rfq.quote is None:
            raise WorkflowError("There is no draft quote: select a product for every line")
        before = _snapshot(rfq.quote)
        quote = _build_quote(session, rfq, rfq.quote.target_margin)
        if quote.blockers:
            problem = "Cannot approve: " + "; ".join(quote.blockers)
        elif _snapshot(quote) != before:
            problem = "Catalog data changed; the draft was repriced. Review it and approve again."
        else:
            quote.status = rfq.status = APPROVED
            quote.decided_by, quote.decided_at = approver.strip(), utcnow()
            audit.record(session, rfq_id, "quote_approved", actor=approver.strip(),
                         total=str(quote.total_price))
    if problem:  # raised after commit so the refreshed draft is kept
        raise WorkflowError(problem)


def reject(factory, rfq_id: int, approver: str, reason: str) -> None:
    if not approver.strip() or not reason.strip():
        raise WorkflowError("Name and rejection reason are required")
    with transaction(factory) as session:
        rfq = _open_rfq(session, rfq_id)
        rfq.status = REJECTED
        if rfq.quote:
            rfq.quote.status = REJECTED
            rfq.quote.decided_by, rfq.quote.decided_at = approver.strip(), utcnow()
        audit.record(session, rfq_id, "quote_rejected", actor=approver.strip(),
                     reason=reason.strip()[:500])
