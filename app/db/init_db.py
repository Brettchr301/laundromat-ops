"""Create all tables from ORM models. Use for quick dev setup; prefer Alembic for production."""
from app.db.models import Base
from app.db.session import sync_engine


def init_db():
    Base.metadata.create_all(bind=sync_engine)
    print("All tables created.")


if __name__ == "__main__":
    init_db()
