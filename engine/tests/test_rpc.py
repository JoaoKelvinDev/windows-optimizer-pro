from __future__ import annotations

import json
import subprocess
import sys

import pytest

from wop_engine.core import errors
from wop_engine.rpc import dispatch, dispatch_line, registered_methods
from wop_engine.rpc.registry import Param, method


def call(method_name, params=None, req_id=1):
    req = {"jsonrpc": "2.0", "id": req_id, "method": method_name}
    if params is not None:
        req["params"] = params
    return dispatch(req)


def test_ping_ok():
    resp = call("system.ping", {"echo": "olá"})
    assert resp == {"jsonrpc": "2.0", "id": 1, "result": {"pong": True, "echo": "olá"}}


def test_version_reports_schema():
    result = call("system.version")["result"]
    assert result["schema_version"] >= 1
    assert result["engine"]


def test_unknown_method_rejected():
    resp = call("os.system", {"cmd": "dir"})
    assert resp["error"]["code"] == errors.METHOD_NOT_FOUND


@pytest.mark.parametrize(
    "params",
    [
        {"echo": 123},           # tipo errado
        {"echo": "x", "x": 1},   # parâmetro desconhecido
        ["x"],                   # posicional não aceito
    ],
)
def test_invalid_params_rejected(params):
    assert call("system.ping", params)["error"]["code"] == errors.INVALID_PARAMS


@pytest.mark.parametrize(
    "request_obj",
    [
        "texto",
        {"id": 1, "method": "system.ping"},                     # sem jsonrpc
        {"jsonrpc": "2.0", "id": 1, "method": 5},              # method não é texto
        {"jsonrpc": "2.0", "id": True, "method": "system.ping"},  # id booleano
        {"jsonrpc": "2.0", "id": [1], "method": "system.ping"},   # id lista
    ],
)
def test_invalid_request_rejected(request_obj):
    assert dispatch(request_obj)["error"]["code"] == errors.INVALID_REQUEST


def test_parse_error():
    resp = json.loads(dispatch_line("{nao é json"))
    assert resp["error"]["code"] == errors.PARSE_ERROR


def test_notification_has_no_response():
    assert dispatch({"jsonrpc": "2.0", "method": "system.ping"}) is None


def test_internal_error_hides_details(isolated_data_dir):
    @method("test.boom")
    def boom():
        raise RuntimeError("segredo interno")

    resp = call("test.boom")
    assert resp["error"]["code"] == errors.INTERNAL_ERROR
    assert "segredo" not in resp["error"]["message"]
    log_text = (isolated_data_dir / "logs" / "engine.log").read_text(encoding="utf-8")
    assert "segredo interno" in log_text  # o detalhe fica só no log local


def test_wop_error_message_returned():
    @method("test.denied")
    def denied():
        raise errors.WopError("Exige administrador.", code=errors.PERMISSION_DENIED)

    resp = call("test.denied")
    assert resp["error"] == {"code": errors.PERMISSION_DENIED, "message": "Exige administrador."}


def test_bool_not_accepted_as_int():
    @method("test.count", params={"n": Param(int)})
    def count(n):
        return n

    assert call("test.count", {"n": True})["error"]["code"] == errors.INVALID_PARAMS
    assert call("test.count", {"n": 3})["result"] == 3


def test_method_name_validation():
    with pytest.raises(ValueError):
        method("SemPonto")


def test_registered_methods_listed():
    assert {"system.ping", "system.version"} <= set(registered_methods())


def test_headless_process_roundtrip(isolated_data_dir):
    """Executa o motor como processo real, como a interface fará."""
    lines = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "system.ping", "params": {"echo": "a"}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "nao.existe"}),
        ]
    )
    proc = subprocess.run(
        [sys.executable, "-m", "wop_engine", "--headless"],
        input=lines,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    out = [json.loads(ln) for ln in proc.stdout.splitlines()]
    assert out[0]["result"]["echo"] == "a"
    assert out[1]["error"]["code"] == errors.METHOD_NOT_FOUND


def test_headless_accepts_bom_and_utf8(isolated_data_dir):
    """PowerShell 5.1 envia BOM; acentos devem ida e volta intactos."""
    payload = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "system.ping", "params": {"echo": "ção"}},
        ensure_ascii=False,
    )
    proc = subprocess.run(
        [sys.executable, "-m", "wop_engine", "--headless"],
        input=("﻿" + payload + "\r\n").encode("utf-8"),
        capture_output=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout.decode("utf-8"))["result"]["echo"] == "ção"
