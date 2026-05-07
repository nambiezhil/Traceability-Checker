from contextlib import contextmanager

from sqlmodel import SQLModel, Session, create_engine

sqlite_file_name = "traceability.db"
sqlite_url = f"sqlite:///{sqlite_file_name}"

# Set echo to True to aid debugging SQL
engine = create_engine(sqlite_url, echo=False)


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


@contextmanager
def get_session() -> Session:
    with Session(engine) as session:
        yield session
