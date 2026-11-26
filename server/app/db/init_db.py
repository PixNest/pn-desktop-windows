from app.db import session as db_session
from app.db.base import Base


async def init_db() -> None:
    import app.models  # noqa: F401
    import app.models.drive  # noqa: F401
    import app.models.photo  # noqa: F401
    import app.models.person  # noqa: F401

    async with db_session.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Safe migration: add folder_name column to media_items if not present
        await conn.run_sync(_add_folder_name_column)


def _add_folder_name_column(conn) -> None:
    """Add folder_name column to media_items table if it doesn't already exist."""
    try:
        conn.execute(
            __import__("sqlalchemy").text(
                "ALTER TABLE media_items ADD COLUMN folder_name VARCHAR(255)"
            )
        )
    except Exception:
        # Column already exists — safe to ignore
        pass
