"""Relational models. Money is stored as exact decimal text."""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


class DecimalText(TypeDecorator):
    """SQLite has no exact decimal type, so persist Decimal as a string."""

    impl = String(40)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if not isinstance(value, Decimal):
            raise TypeError("money values must be Decimal")
        return str(value)

    def process_result_value(self, value, dialect):
        return None if value is None else Decimal(value)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]


class SupplierProduct(Base):
    __tablename__ = "supplier_products"
    __table_args__ = (UniqueConstraint("supplier_id", "sku", name="uq_supplier_sku"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.id"))
    sku: Mapped[str]
    manufacturer: Mapped[str]
    mpn: Mapped[str]
    mpn_key: Mapped[str] = mapped_column(index=True)
    category: Mapped[str] = mapped_column(index=True)
    description: Mapped[str]
    attributes: Mapped[dict] = mapped_column(JSON)  # normalized technical specs
    unit_cost: Mapped[Decimal] = mapped_column(DecimalText)
    inventory: Mapped[int]
    lead_time_days: Mapped[int]
    moq: Mapped[int]
    supplier: Mapped[Supplier] = relationship(lazy="joined")


class RFQ(Base):
    __tablename__ = "rfqs"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer: Mapped[str]
    raw_text: Mapped[str]
    status: Mapped[str]
    extraction_mode: Mapped[str | None]
    delivery_date: Mapped[str | None]
    notes: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    lines: Mapped[list["RFQLineItem"]] = relationship(
        order_by="RFQLineItem.position", cascade="all, delete-orphan")
    quote: Mapped["Quote | None"] = relationship(cascade="all, delete-orphan")


class RFQLineItem(Base):
    __tablename__ = "rfq_line_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    rfq_id: Mapped[int] = mapped_column(ForeignKey("rfqs.id"), index=True)
    position: Mapped[int]
    requirements: Mapped[dict] = mapped_column(JSON)
    selected_product_id: Mapped[int | None] = mapped_column(ForeignKey("supplier_products.id"))
    review_note: Mapped[str | None]
    matches: Mapped[list["ProductMatch"]] = relationship(
        order_by="ProductMatch.rank", cascade="all, delete-orphan")


class ProductMatch(Base):
    __tablename__ = "product_matches"
    id: Mapped[int] = mapped_column(primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("rfq_line_items.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("supplier_products.id"))
    rank: Mapped[int]
    score: Mapped[float]
    status: Mapped[str]
    matched: Mapped[list] = mapped_column(JSON)
    missing: Mapped[list] = mapped_column(JSON)
    conflicting: Mapped[list] = mapped_column(JSON)
    explanation: Mapped[str]
    product: Mapped[SupplierProduct] = relationship(lazy="joined")


class Quote(Base):
    __tablename__ = "quotes"
    id: Mapped[int] = mapped_column(primary_key=True)
    rfq_id: Mapped[int] = mapped_column(ForeignKey("rfqs.id"), unique=True)
    status: Mapped[str]
    target_margin: Mapped[Decimal] = mapped_column(DecimalText)
    total_cost: Mapped[Decimal] = mapped_column(DecimalText)
    total_price: Mapped[Decimal] = mapped_column(DecimalText)
    gross_profit: Mapped[Decimal] = mapped_column(DecimalText)
    gross_margin: Mapped[Decimal] = mapped_column(DecimalText)
    lead_time_days: Mapped[int]
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    blockers: Mapped[list] = mapped_column(JSON, default=list)
    decided_by: Mapped[str | None]
    decided_at: Mapped[datetime | None]
    lines: Mapped[list["QuoteLineItem"]] = relationship(cascade="all, delete-orphan")


class QuoteLineItem(Base):
    __tablename__ = "quote_line_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), index=True)
    rfq_line_id: Mapped[int] = mapped_column(ForeignKey("rfq_line_items.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("supplier_products.id"))
    sku: Mapped[str]
    supplier_name: Mapped[str]
    description: Mapped[str]
    quantity: Mapped[int]
    unit_cost: Mapped[Decimal] = mapped_column(DecimalText)
    unit_price: Mapped[Decimal] = mapped_column(DecimalText)
    line_cost: Mapped[Decimal] = mapped_column(DecimalText)
    line_total: Mapped[Decimal] = mapped_column(DecimalText)
    lead_time_days: Mapped[int]


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    rfq_id: Mapped[int | None] = mapped_column(ForeignKey("rfqs.id"), index=True)
    event: Mapped[str]
    detail: Mapped[dict] = mapped_column(JSON)
    actor: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
