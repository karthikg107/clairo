"""Provider connection strings are normalised for asyncpg."""
import pytest

from app.db.url import to_asyncpg_url

H = "u:p@ep-x.eu-central-1.aws.neon.tech/neondb"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (f"postgresql://{H}?sslmode=require&channel_binding=require",
         f"postgresql+asyncpg://{H}?ssl=require"),
        (f"postgres://{H}?sslmode=require", f"postgresql+asyncpg://{H}?ssl=require"),
        (f"postgresql://{H}?ssl=require", f"postgresql+asyncpg://{H}?ssl=require"),
        (f"postgresql://{H}", f"postgresql+asyncpg://{H}"),
        (f"postgresql+asyncpg://{H}?ssl=require&sslmode=require",
         f"postgresql+asyncpg://{H}?ssl=require"),
        (f"psql 'postgresql://{H}?sslmode=require&channel_binding=require'",
         f"postgresql+asyncpg://{H}?ssl=require"),
        (f" 'postgresql://{H}?ssl=require' \n", f"postgresql+asyncpg://{H}?ssl=require"),
        ("postgresql://clairo:x@localhost:5432/clairo_dev",
         "postgresql+asyncpg://clairo:x@localhost:5432/clairo_dev"),
    ],
)
def test_to_asyncpg_url(raw, expected):
    assert to_asyncpg_url(raw) == expected
