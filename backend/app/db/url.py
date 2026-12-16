"""Normalise a Postgres connection URL for SQLAlchemy + asyncpg."""
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# libpq-only query params that asyncpg's connect() rejects as unknown kwargs.
_DROP_PARAMS = {"channel_binding"}


def to_asyncpg_url(url: str) -> str:
    """
    Make a provider's copy-paste URL work with asyncpg:
    - postgres:// or postgresql:// → postgresql+asyncpg://
    - sslmode=… → ssl=… (Neon, Supabase and Render all hand out sslmode;
      asyncpg calls it ssl and raises "unexpected keyword argument 'sslmode'")
    - drop libpq-only params such as channel_binding
    - strip surrounding whitespace, quotes and a leading "psql " (the shape
      of Neon's copy-paste psql snippet)
    """
    url = url.strip()
    if url.startswith("psql "):
        url = url[len("psql "):].strip()
    url = url.strip("'\"").strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+asyncpg://" + url[len(prefix):]
            break
    parts = urlsplit(url)
    if not parts.query:
        return url
    params: list[tuple[str, str]] = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key in _DROP_PARAMS:
            continue
        if key == "sslmode":
            if any(k == "ssl" for k, _ in params):
                continue
            key = "ssl"
        params.append((key, value))
    return urlunsplit(parts._replace(query=urlencode(params)))
