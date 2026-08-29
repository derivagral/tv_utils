from pathlib import Path

from tv_utils.config import data_dir, key_store_path


def test_data_dir_can_be_overridden(monkeypatch, tmp_path: Path) -> None:
    target = tmp_path / "private-state"
    monkeypatch.setenv("TV_UTILS_DATA_DIR", str(target))

    assert data_dir() == target
    assert target.is_dir()
    assert key_store_path() == target / "pairing.sqlite"

