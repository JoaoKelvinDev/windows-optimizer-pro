"""Autoteste (`--self-check`, Etapa 6A) em modo de desenvolvimento, sem janela."""

from __future__ import annotations

import json

from wop_engine import selfcheck
from wop_engine.__main__ import main


def test_self_check_passes_in_development(tmp_path, isolated_data_dir):
    out = tmp_path / "out.json"
    assert selfcheck.run(str(out)) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["ok"] and result["frozen"] is False
    names = [c["name"] for c in result["checks"]]
    assert names[:6] == ["imports", "database", "knowledge", "ui", "report_brand", "elevation_command"]
    assert all(f"rpc:{m}" in names for m, _ in selfcheck.READ_ONLY_RPC)
    assert "window" not in names  # a janela só com --window
    db = next(c for c in result["checks"] if c["name"] == "database")
    assert db["detail"]["data_dir"] == str(isolated_data_dir)


def test_self_check_only_reads():
    """Nenhum método do autoteste altera o sistema: nada de plano, execução, limpeza, reversão ou abertura."""
    writes = ("create", "authorize", "execute", "revert", "restore", "start", "set", "open", "reveal", "export", "cancel")
    for name, _ in selfcheck.READ_ONLY_RPC:
        assert not any(w in name.split(".")[1] for w in writes), name


def test_self_check_reports_failure(tmp_path, monkeypatch):
    out = tmp_path / "out.json"
    monkeypatch.setattr(selfcheck, "RUNTIME_IMPORTS", ("modulo_que_nao_existe_wop",))
    assert selfcheck.run(str(out)) == 1
    result = json.loads(out.read_text(encoding="utf-8"))
    bad = [c for c in result["checks"] if not c["ok"]]
    assert result["ok"] is False and [c["name"] for c in bad] == ["imports"]
    assert "modulo_que_nao_existe_wop" in bad[0]["detail"]


def test_cli_self_check_uses_data_dir_argument(tmp_path, monkeypatch):
    monkeypatch.delenv("WOP_DATA_DIR")
    data = tmp_path / "outra_pasta"
    out = tmp_path / "out.json"
    assert main(["--self-check", str(out), "--data-dir", str(data)]) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    db = next(c for c in result["checks"] if c["name"] == "database")
    assert db["detail"]["data_dir"] == str(data)
    assert any(data.glob("*.db"))  # o banco foi criado na pasta indicada
