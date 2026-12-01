"""Isola cada teste numa pasta de dados temporária (banco e logs nunca tocam a pasta real)."""

from __future__ import annotations

import pytest

from wop_engine.core import logging_setup


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    data = tmp_path / "wopdata"
    monkeypatch.setenv("WOP_DATA_DIR", str(data))
    logging_setup.reset_logging()
    logging_setup.setup_logging()
    yield data
    logging_setup.reset_logging()
