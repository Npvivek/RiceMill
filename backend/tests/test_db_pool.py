"""Verify runtime SQLAlchemy pool allows concurrent /import requests."""

from app.v2.db import runtime_engine


def test_runtime_engine_pool_handles_concurrent_requests() -> None:
    runtime_engine.cache_clear()
    engine = runtime_engine(
        "postgresql+psycopg://mill_runtime.demo:pw@aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres",
        "production",
    )
    try:
        pool = engine.pool
        assert pool.size() == 4
        assert pool._max_overflow == 4  # type: ignore[attr-defined]
        assert pool.timeout() == 10  # type: ignore[attr-defined]
    finally:
        engine.dispose()
        runtime_engine.cache_clear()
