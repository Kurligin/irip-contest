from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.db import _make_engine


@pytest.mark.parametrize("name", ["DATABASE_URL", "SECRET_KEY"])
def test_required_settings(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValidationError):
        Settings()


def test_static_pool_only_for_memory_sqlite(tmp_path: Path) -> None:
    assert isinstance(_make_engine("sqlite://").pool, StaticPool)
    file_engine = _make_engine(f"sqlite:///{tmp_path}/a.db")
    assert not isinstance(file_engine.pool, StaticPool)
    file_engine.dispose()
