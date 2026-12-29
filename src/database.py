"""Engine and transaction management. Change DATABASE_URL to move off SQLite."""
import os
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from .models import Base

DEFAULT_URL = "sqlite:///industrial_quote.db"


def make_session_factory(url: str | None = None) -> sessionmaker[Session]:
    url = url or os.getenv("DATABASE_URL") or DEFAULT_URL
    engine = create_engine(url)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)


@contextmanager
def transaction(factory: sessionmaker[Session]):
    """Commit on success, roll back on any exception."""
    with factory() as session, session.begin():
        yield session
