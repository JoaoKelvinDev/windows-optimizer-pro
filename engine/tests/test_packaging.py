"""Decisões do empacotamento (Etapas 6A/6B) que não podem ser desfeitas por engano numa edição futura.
Leitura estática dos arquivos: não gera nem instala nada."""

from __future__ import annotations

import re
from pathlib import Path

PACKAGING = Path(__file__).resolve().parents[2] / "packaging"


def _iss() -> str:
    return (PACKAGING / "installer.iss").read_text(encoding="utf-8-sig")


def test_installer_goes_to_program_files_as_admin():
    """O worker elevado é o próprio .exe: ele precisa ficar numa pasta que só o administrador altera."""
    iss = _iss()
    assert re.search(r"^PrivilegesRequired=admin$", iss, re.M)
    assert re.search(r"^DefaultDirName=\{autopf\}", iss, re.M)
    assert "PrivilegesRequiredOverridesAllowed" not in iss  # sem opção de instalar só para o usuário


def test_installer_opens_app_as_normal_user():
    run = re.search(r"^\[Run\](.*?)^\[", _iss(), re.M | re.S).group(1)
    assert "runasoriginaluser" in run


def test_uninstall_keeps_data_by_default():
    iss = _iss()
    code = iss[iss.index("procedure CurUninstallStepChanged"):]
    assert "not UninstallSilent()" in code       # desinstalação silenciosa nunca apaga dados
    assert "MB_DEFBUTTON2" in code                # a resposta padrão é "Não"
    assert "QUARENTENA" in code                   # o aviso fala da quarentena
    assert not re.search(r"^\[UninstallDelete\]", iss, re.M)


def test_installer_identity_is_stable():
    """Mudar o AppId quebraria a atualização por cima (instalaria um segundo app)."""
    assert "AppId={{0CEC3CDC-20B6-489F-80A0-EB1C0646BF2D}" in _iss()
    assert re.search(r"^UninstallDisplayName=\{#AppName\}$", _iss(), re.M)  # o app se reconhece pelo nome


def test_executable_runs_as_invoker_without_console():
    spec = (PACKAGING / "wop.spec").read_text(encoding="utf-8")
    assert "console=False" in spec and "uac_admin=False" in spec and "upx=False" in spec
