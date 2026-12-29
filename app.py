"""IndustrialQuote AI - Streamlit presentation layer. Business rules live in src/."""
import logging
import os
from decimal import Decimal

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

import ui
from scripts.seed_database import seed
from src import audit, matching, workflow
from src.database import make_session_factory
from src.extraction import (MAX_RFQ_CHARS, ExtractionError, OfflineSampleExtractor,
                            OpenAIExtractor, load_samples)
from src.models import RFQ, Quote, SupplierProduct

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("industrial_quote")
st.set_page_config(page_title="IndustrialQuote AI", page_icon=":material/request_quote:",
                   layout="wide")


@st.cache_resource
def get_factory():
    factory = make_session_factory()
    with factory() as session:
        empty = not session.scalar(select(func.count()).select_from(SupplierProduct))
    if empty:
        seed(factory)
    return factory


def money(value: Decimal) -> str:
    return f"${value:,.2f}"


def table(rows: list[dict], status_column: str | None = None, **kwargs):
    data = pd.DataFrame(rows)
    if status_column and not data.empty:
        data = data.style.map(ui.status_style, subset=[status_column])
    st.dataframe(data, hide_index=True, width="stretch", **kwargs)


def attempt(action, success: str | None = None) -> bool:
    """Run a workflow action, showing expected errors to the user."""
    try:
        action()
    except (workflow.WorkflowError, ExtractionError, ValueError) as error:
        message = "Invalid value entered." if isinstance(error, ValidationError) else str(error)
        st.session_state.flash = ("error", message)
        return False
    except SQLAlchemyError:
        log.exception("database error")
        st.session_state.flash = ("error", "A database error occurred; no changes were saved.")
        return False
    if success:
        st.session_state.flash = ("success", success)
    return True


def safe_csv(value):
    """Neutralise spreadsheet formula injection from untrusted text."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def next_step(page: str, text: str):
    st.page_link(PAGES[page], label=text, icon=":material/arrow_forward:")


def pick_rfq(session) -> RFQ | None:
    rfqs = list(session.scalars(select(RFQ).order_by(RFQ.id.desc())))
    if not rfqs:
        with st.container(border=True):
            st.markdown("**No RFQs yet**")
            st.caption("Submit a customer request to get started.")
            next_step("new", "Create an RFQ")
        return None
    ids = [r.id for r in rfqs]
    by_id = {r.id: r for r in rfqs}
    current = st.session_state.get("rfq_id")
    chosen = st.selectbox(
        "RFQ", ids, index=ids.index(current) if current in ids else 0,
        format_func=lambda i: f"#{i} · {by_id[i].customer} · {by_id[i].status}")
    st.session_state.rfq_id = chosen
    rfq = by_id[chosen]
    ui.stepper(rfq.status)
    if rfq.extraction_mode == "offline_sample":
        st.warning("Offline demonstration: requirements are predefined sample data, "
                   "not live AI output.", icon=":material/science:")
    return rfq


def dashboard():
    ui.header("Overview", "Dashboard", "Quoting activity across all customer requests.")
    with factory() as session:
        rfqs = list(session.scalars(select(RFQ).order_by(RFQ.id.desc())))
        quotes = list(session.scalars(select(Quote)))
        approved = [q for q in quotes if q.status == workflow.APPROVED]
        cols = st.columns(4)
        cols[0].metric("RFQs processed", sum(bool(r.lines) for r in rfqs), border=True)
        cols[1].metric("Awaiting approval",
                       sum(r.status == workflow.DRAFT for r in rfqs), border=True)
        cols[2].metric("Approved quotes", len(approved), border=True)
        cols[3].metric("Approved quote value",
                       money(sum((q.total_price for q in approved), Decimal("0.00"))), border=True)
        if not rfqs:
            with st.container(border=True):
                st.markdown("**Your quoting pipeline is empty**")
                st.caption("Paste a customer email, or try a sample RFQ in demonstration mode.")
                next_step("new", "Create your first RFQ")
            return
        activity, pipeline = st.columns([3, 1], gap="medium")
        with activity, st.container(border=True):
            st.markdown("**Recent RFQ activity**")
            table([{"RFQ": f"#{r.id}", "Customer": r.customer, "Status": r.status,
                    "Lines": len(r.lines),
                    "Quote total": money(r.quote.total_price) if r.quote else "—",
                    "Received (UTC)": r.created_at.strftime("%d %b %Y, %H:%M")}
                   for r in rfqs[:15]], "Status")
        with pipeline, st.container(border=True):
            st.markdown("**Pipeline**")
            for status in [*ui.STEPS, "Requires review", "Rejected"]:
                if count := sum(r.status == status for r in rfqs):
                    st.html(f"{ui.pill(status)} <b style='float:right'>{count}</b>")


def requirements_view(rfq: RFQ):
    fields = ["quantity", "category", "product_type", "manufacturer", "manufacturer_part_number",
              *matching.SPEC_FIELDS]
    for line in rfq.lines:
        req = line.requirements
        verified = any(m.status in matching.ACCEPTABLE for m in line.matches)
        with st.container(border=True):
            st.html(f"<b>Line {line.position}</b> &nbsp; " + ui.pill(
                "Verified match found" if verified else "Needs attention",
                "green" if verified else "amber"))
            ui.source(req["source_text"])
            ui.attributes({f: req[f] for f in fields if req.get(f) is not None})
            unverified = sorted({name for m in line.matches[:3] if m.status == matching.REVIEW
                                 for name in m.missing})
            problems = list(req.get("missing_or_ambiguous", []))
            if not req.get("quantity"):
                problems.append("quantity not stated")
            if not verified:
                problems.append("no verified catalog match" + (
                    f"; unverified: {', '.join(map(ui.label, unverified))}" if unverified else ""))
            for problem in problems:
                st.warning(ui.plain(problem), icon=":material/warning:")


def new_rfq():
    ui.header("Intake", "New RFQ", "Turn a free-form request into structured requirements.")
    samples = load_samples()
    has_key = bool(os.getenv("OPENAI_API_KEY"))

    def load_sample():
        chosen = st.session_state.sample
        st.session_state.rfq_text = chosen["text"] if chosen else ""

    with st.container(border=True):
        mode = st.radio("Extraction mode", ["Live AI (OpenAI)", "Offline demonstration (no AI)"],
                        index=0 if has_key else 1, horizontal=True)
        live = mode.startswith("Live")
        if not live:
            st.info("Offline demonstration replays predefined extractions for the sample RFQs. "
                    "No AI is called and the text cannot be edited.", icon=":material/science:")
        elif not has_key:
            st.warning("OPENAI_API_KEY is not set, so live extraction will fail.",
                       icon=":material/key_off:")
        left, right = st.columns(2)
        customer = left.text_input("Customer name", max_chars=200,
                                   placeholder="e.g. Acme Fabrication")
        sample = right.selectbox("Sample RFQ", [None, *samples], key="sample",
                                 on_change=load_sample,
                                 format_func=lambda s: s["title"] if s else "Choose a sample…")
        if not live:
            st.session_state.rfq_text = sample["text"] if sample else ""
        text = st.text_area("RFQ text", key="rfq_text", height=150, max_chars=MAX_RFQ_CHARS,
                            disabled=not live,
                            placeholder="Paste the customer's email or request here…")
        submitted = st.button("Process RFQ", type="primary", icon=":material/bolt:")
    if submitted:
        def action():
            extractor = OpenAIExtractor() if live else OfflineSampleExtractor(samples)
            rfq_id = workflow.submit_rfq(factory, customer, text)
            st.session_state.rfq_id = st.session_state.last_rfq = rfq_id
            workflow.process_rfq(factory, rfq_id, extractor)
        with st.spinner("Extracting requirements and checking catalogs…"):
            attempt(action, "RFQ processed. Continue to Supplier comparison.")
        st.rerun()

    if rfq_id := st.session_state.get("last_rfq"):
        with factory() as session:
            rfq = session.get(RFQ, rfq_id)
            if rfq:
                st.subheader(f"RFQ #{rfq.id} · {rfq.status}")
                ui.stepper(rfq.status)
                for note in rfq.notes or []:
                    st.error(ui.plain(note), icon=":material/error:")
                if rfq.delivery_date:
                    st.caption(f"Requested delivery date: {rfq.delivery_date}")
                requirements_view(rfq)
                if rfq.lines:
                    next_step("compare", "Compare suppliers")


def candidate_table(matches):
    table([{"Rank": m.rank, "Status": m.status, "Supplier": m.product.supplier.name,
            "SKU": m.product.sku, "Unit cost": f"${m.product.unit_cost}",
            "Stock": m.product.inventory, "MOQ": m.product.moq,
            "Lead (days)": m.product.lead_time_days, "Score": m.score,
            "Description": m.product.description, "Explanation": m.explanation}
           for m in matches], "Status",
          column_config={
              "Score": st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                       format="%.0f"),
              "Explanation": st.column_config.TextColumn(width="large")})


def edit_form(rfq, line, reviewer):
    with st.expander("Correct or complete requirements", icon=":material/edit:"):
        with st.form(f"edit-{line.id}", border=False):
            names = ["quantity", "product_type", "finish", "manufacturer",
                     "manufacturer_part_number", "material", "grade",
                     "diameter", "length", "inner_diameter", "outer_diameter", "width",
                     "thread_pitch", "standard", "seal_type"]
            cols = st.columns(3)
            values = {n: cols[i % 3].text_input(ui.label(n).capitalize(),
                                                str(line.requirements.get(n) or ""))
                      for i, n in enumerate(names)}
            if st.form_submit_button("Save and re-match"):
                changes = {k: v.strip() or None for k, v in values.items()}
                attempt(lambda: workflow.update_requirements(
                    factory, rfq.id, line.id, changes, reviewer), "Requirements updated.")
                st.rerun()


def line_card(rfq, line, reviewer, locked):
    usable = [m for m in line.matches if m.status != matching.INCOMPATIBLE]
    rejected = [m for m in line.matches if m.status == matching.INCOMPATIBLE]
    selected = next((m for m in usable if m.product_id == line.selected_product_id), None)
    with st.container(border=True):
        state = (ui.pill(f"Selected: {selected.product.supplier.name} · {selected.product.sku}",
                         "green") if selected else ui.pill("Awaiting selection", "amber"))
        st.html(f"<b>Line {line.position} · "
                f"{line.requirements.get('quantity') or '?'} units</b> &nbsp; {state}")
        ui.source(line.requirements["source_text"])
        if usable:
            candidate_table(usable)
        else:
            st.error("No candidate passed the compatibility checks.", icon=":material/block:")
        if rejected:
            with st.expander(f"Rejected candidates (closest {len(rejected)})",
                             icon=":material/block:"):
                table([{"Supplier": m.product.supplier.name, "SKU": m.product.sku,
                        "Conflicts": ", ".join(map(ui.label, m.conflicting)),
                        "Unit cost": f"${m.product.unit_cost}",
                        "Description": m.product.description, "Reason": m.explanation}
                       for m in rejected])
        if usable and not locked:
            options = {m.product_id: m for m in usable}
            choice = st.selectbox(
                "Choose product", list(options), key=f"pick-{line.id}",
                format_func=lambda i, options=options:
                f"{options[i].product.supplier.name} · "
                f"{options[i].product.sku} · {options[i].status}")
            match = options[choice]
            with st.expander("Attribute check for this product", icon=":material/checklist:"):
                st.caption(ui.plain(match.explanation))
                ui.chips("Matched", match.matched, "green")
                ui.chips("Missing or unverified", match.missing, "amber")
                ui.chips("Conflicting", match.conflicting, "red")
            note = ""
            if match.status == matching.REVIEW:
                note = st.text_input("Review note (required: how did you confirm it?)",
                                     key=f"note-{line.id}", max_chars=500)
            if st.button("Select product", key=f"select-{line.id}", icon=":material/check:"):
                attempt(lambda: workflow.select_product(
                    factory, rfq.id, line.id, choice, reviewer, note), "Product selected.")
                st.rerun()
        if not locked:
            edit_form(rfq, line, reviewer)


def comparison():
    ui.header("Sourcing", "Supplier comparison",
              "Ranked candidates. Technical conflicts are rejected regardless of price.")
    with factory() as session:
        rfq = pick_rfq(session)
        if not rfq:
            return
        if not rfq.lines:
            st.info("This RFQ has no extracted line items.")
            return
        locked = rfq.status in workflow.FINAL
        left, right = st.columns(2, vertical_alignment="bottom")
        reviewer = left.text_input("Your name (recorded in the audit trail)", key="reviewer_name")
        if right.button("Select top verified, in-stock candidate for each line", disabled=locked,
                        type="primary", icon=":material/auto_awesome:"):
            def action():
                count = workflow.select_recommended(factory, rfq.id, reviewer)
                st.session_state.flash = ("success", f"Selected {count} line(s).")
            attempt(action)
            st.rerun()
        for line in rfq.lines:
            line_card(rfq, line, reviewer, locked)
        if rfq.quote:
            next_step("review", "Review the quote")


def review():
    ui.header("Approval", "Quote review", "Check pricing and warnings before approving.")
    with factory() as session:
        rfq = pick_rfq(session)
        if not rfq:
            return
        quote = rfq.quote
        locked = rfq.status in workflow.FINAL
        unresolved = [l.position for l in rfq.lines if not l.selected_product_id]
        if unresolved and not locked:
            st.error(f"Unresolved line items: {', '.join(map(str, unresolved))}. "
                     "Select products on Supplier comparison before approval.",
                     icon=":material/pending:")
            next_step("compare", "Go to Supplier comparison")
        if quote:
            with st.container(border=True):
                percent = st.slider("Target gross margin (%)", 10, 50,
                                    int(quote.target_margin * 100), disabled=locked,
                                    key=f"margin-{rfq.id}")
            if not locked and Decimal(percent) / 100 != quote.target_margin:
                attempt(lambda: workflow.price_quote(factory, rfq.id, Decimal(percent) / 100))
                st.rerun()
            cols = st.columns(5)
            cols[0].metric("Quote total", money(quote.total_price), border=True)
            cols[1].metric("Procurement cost", money(quote.total_cost), border=True)
            cols[2].metric("Gross profit", money(quote.gross_profit), border=True)
            cols[3].metric("Gross margin", f"{quote.gross_margin * 100:.2f}%", border=True)
            cols[4].metric("Est. lead time", f"{quote.lead_time_days} days", border=True)
            with st.container(border=True):
                st.markdown("**Line items**")
                table([{"SKU": l.sku, "Supplier": l.supplier_name, "Quantity": l.quantity,
                        "Unit cost": f"${l.unit_cost}", "Unit price": money(l.unit_price),
                        "Line cost": money(l.line_cost), "Line total": money(l.line_total),
                        "Lead days": l.lead_time_days, "Description": l.description}
                       for l in quote.lines])
                # The customer-facing file omits supplier cost and margin.
                export = pd.DataFrame([{
                    "quote_status": quote.status, "rfq": rfq.id,
                    "customer": safe_csv(rfq.customer),
                    "description": safe_csv(l.description), "sku": safe_csv(l.sku),
                    "quantity": l.quantity, "unit_price_usd": str(l.unit_price),
                    "line_total_usd": str(l.line_total), "lead_time_days": l.lead_time_days}
                    for l in quote.lines])
                st.download_button(
                    "Download quote CSV" if quote.status == workflow.APPROVED
                    else "Download DRAFT quote CSV", export.to_csv(index=False),
                    file_name=f"quote_rfq_{rfq.id}_{quote.status.lower().replace(' ', '_')}.csv",
                    mime="text/csv", icon=":material/download:")
            for blocker in quote.blockers:
                st.error(ui.plain(blocker), icon=":material/block:")
            for warning in quote.warnings:
                st.warning(ui.plain(warning), icon=":material/warning:")
        elif not locked:
            st.info("A draft quote is created once every line has a selected product.")

        if not locked:
            with st.container(border=True):
                st.markdown("**Decision**")
                left, right = st.columns(2)
                name = left.text_input("Approver name", key="approver_name")
                reason = right.text_input("Rejection reason", key=f"reason-{rfq.id}",
                                          placeholder="Only needed to reject")
                blocked = not quote or bool(quote.blockers) or bool(unresolved)
                if left.button("Approve quote", type="primary", disabled=blocked,
                               width="stretch", icon=":material/verified:"):
                    attempt(lambda: workflow.approve(factory, rfq.id, name), "Quote approved.")
                    st.rerun()
                if right.button("Reject RFQ", width="stretch", icon=":material/close:"):
                    attempt(lambda: workflow.reject(factory, rfq.id, name, reason),
                            "RFQ rejected.")
                    st.rerun()
        elif quote and quote.decided_by:
            banner = st.success if quote.status == workflow.APPROVED else st.error
            banner(f"{quote.status} by {ui.plain(quote.decided_by)} on "
                   f"{quote.decided_at:%Y-%m-%d %H:%M} UTC", icon=":material/gavel:")

        with st.expander("Audit history", icon=":material/history:", expanded=locked):
            table([{"Time (UTC)": e.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "Event": ui.label(e.event).capitalize(), "Actor": e.actor,
                    "Detail": " · ".join(f"{ui.label(k)}: {v}" for k, v in e.detail.items()
                                         if v is not None)}
                   for e in audit.history(session, rfq.id)])


factory = get_factory()
PAGES = {
    "home": st.Page(dashboard, title="Dashboard", icon=":material/space_dashboard:",
                    default=True),
    "new": st.Page(new_rfq, title="New RFQ", icon=":material/post_add:", url_path="new"),
    "compare": st.Page(comparison, title="Supplier comparison",
                       icon=":material/compare_arrows:", url_path="compare"),
    "review": st.Page(review, title="Quote review", icon=":material/fact_check:",
                      url_path="review")}
ui.inject_css()
st.sidebar.html('<div class="iq-brand">IndustrialQuote AI'
                "<small>Quoting for industrial distributors</small></div>")
page = st.navigation(list(PAGES.values()))
st.sidebar.caption("MVP · synthetic catalog data. Nothing is emailed or ordered.")
if flash := st.session_state.pop("flash", None):
    icon = ":material/check_circle:" if flash[0] == "success" else ":material/error:"
    getattr(st, flash[0])(ui.plain(flash[1]), icon=icon)
page.run()
