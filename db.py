from sqlmodel import SQLModel, create_engine, Session

DATABASE_URL = "sqlite:///gmao.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


def init_db() -> None:
    import models  # noqa: F401  (enregistre les tables)
    SQLModel.metadata.create_all(engine)


def get_session() -> Session:
    return Session(engine)