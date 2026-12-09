"""Etapa 4F-1: desinstalação pelo caminho oficial.

Regras com Registro e Windows falsos. O teste real (um programa instalado só para o teste) é feito à
parte, com o usuário informado; aqui nenhum programa é aberto nem removido.
"""

from __future__ import annotations

import pytest

from wop_engine.authorization import plans
from wop_engine.collectors import apps as col
from wop_engine.executor import base, runner, uninstall_ops

HKLM = r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
HKCU = r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"


def values(name, cmd, **over):
    return {"DisplayName": name, "UninstallString": cmd, "Publisher": over.pop("publisher", "Fab Ltda"),
            "DisplayVersion": "1.0", **over}


class World:
    def __init__(self):
        self.reg = {
            f"reg:{HKCU}:Tool": values("Tool", r'"C:\apps\tool\unins000.exe"', InstallLocation=r"C:\apps\tool"),
            f"reg:{HKLM}:Big": values("Big App", r"C:\Program Files\Big\uninstall.exe --mode ask"),
            f"reg:{HKLM}:{{11111111-2222-3333-4444-555555555555}}": values(
                "Microsoft Visual C++ 2015 Redistributable", "MsiExec.exe /I{11111111-2222-3333-4444-555555555555}",
                publisher="Microsoft Corporation", WindowsInstaller=1),
            f"reg:{HKCU}:Game": values("Game", "steam://uninstall/123"),
            f"reg:{HKCU}:Wall": values("Wall", r'"C:\steam\steam.exe" steam://uninstall/431960'),
            f"reg:{HKCU}:Quiet": values("Quiet", r'"C:\apps\q\un.exe" /S'),
            f"reg:{HKCU}:NoRm": values("NoRm", r"C:\apps\n\un.exe", NoRemove=1),
            f"reg:{HKCU}:Orphan": values("Orphan", r'"C:\gone\unins000.exe"'),
            f"reg:{HKCU}:WOP": values("Windows Optimizer Pro", r'"C:\apps\wop\unins000.exe"'),
        }
        self.files = {r"C:\steam\steam.exe", r"C:\apps\tool\unins000.exe", r"C:\Program Files\Big\uninstall.exe", r"C:\apps\q\un.exe",
                      r"C:\apps\n\un.exe", r"C:\apps\wop\unins000.exe"}
        self.dirs = {r"C:\apps\tool"}
        self.started, self.uris = [], []
        self.behaviour = "remove"   # remove | cancel | deny | child
        self.procs: set[int] = set()
        self.ticks = 0

    def find(self, app_id):
        v = self.reg.get(app_id)
        if v is None:
            return None
        root_label, _, key = app_id[4:].rpartition(":")
        scope = "machine" if root_label.startswith("HKLM") else "user"
        e = col.registry_entry(v, key=key, root_label=root_label, scope=scope, arch=None)
        return (e, v) if e else None

    # Shell falso
    def start(self, file, params, cwd):
        if self.behaviour == "deny":
            raise uninstall_ops.UacDenied()
        self.started.append((file, params))
        self.procs = {500}
        return 500

    def pid_of(self, handle):
        return handle

    def open_uri(self, uri):
        self.uris.append(uri)

    def descendants(self, pid):
        # "child": o desinstalador abre uma cópia (601) e sai logo
        return {601} if self.behaviour == "child" and pid == 500 else set()

    def alive(self, pids):
        self.ticks += 1
        if self.ticks >= 3:  # o desinstalador termina depois de alguns ciclos
            if self.behaviour in ("remove", "child"):
                for k in [k for k in self.reg if k.endswith(":Tool") or k.endswith(":Big") or "1111" in k]:
                    self.reg.pop(k)
            return set()
        if self.behaviour == "child" and self.ticks >= 2:
            return {601} & pids
        return pids


@pytest.fixture
def w(monkeypatch):
    world = World()
    original = base.get("app.uninstall")
    if original:
        base.unregister("app.uninstall")
    op = uninstall_ops.UninstallOp(finder=world.find, shell=world, sleep=lambda s: None,
                                   exists=lambda p: p in world.files, dir_exists=lambda p: p.lower() in {d.lower() for d in world.dirs})
    base.register(op)
    monkeypatch.setattr(plans, "is_admin", lambda: True)
    yield world
    base.unregister("app.uninstall")
    if original:
        base.register(original)


def item(key, root=HKCU, name=None):
    return {"type": "app.uninstall", "target": {"id": f"reg:{root}:{key}", "name": name or key}}


def run(items, phrases=None):
    r = plans.create(items, source="apps")
    p = r["plan"]
    assert p, r["rejected"]
    tok = plans.authorize(p["id"], p["content_hash"], phrases)["token"]
    runner.execute(p["id"], tok, background=False)
    return runner.status(p["id"])["items"][0]


def test_vendor_uninstaller_opens_visible_and_confirms_removal(w):
    it = run([item("Tool")])
    assert it["risk"] == "moderate" and not it["requires_admin"] and "desinstalador do fabricante" in it["display"]["what"]
    assert w.started == [(r"C:\apps\tool\unins000.exe", "")]
    op = it["operation"]
    assert op["result"] == "success" and op["state_after"]["installed"] is False
    assert "não foi apagada" in op["state_after"]["note"]  # a pasta continua: só avisa


def test_machine_app_requires_admin_and_keeps_its_arguments(w):
    it = run([item("Big", HKLM, "Big App")])
    assert it["requires_admin"] and w.started == [(r"C:\Program Files\Big\uninstall.exe", "--mode ask")]
    assert it["operation"]["result"] == "success"


def test_msi_uses_windows_installer_remove_and_runtime_needs_typed_name(w):
    key = "{11111111-2222-3333-4444-555555555555}"
    p = plans.create([item(key, HKLM)], source="apps")["plan"]
    it = p["items"][0]
    assert it["risk"] == "high" and it["confirm_phrase"] == "Microsoft Visual C++ 2015 Redistributable"
    with pytest.raises(plans.AuthorizationError):
        plans.authorize(p["id"], p["content_hash"])
    tok = plans.authorize(p["id"], p["content_hash"], {str(it["id"]): it["confirm_phrase"]})["token"]
    runner.execute(p["id"], tok, background=False)
    assert w.started == [("msiexec.exe", f"/X{key}")]  # /X (remover), nunca o /I registrado


def test_uninstaller_that_relaunches_itself_is_followed(w):
    w.behaviour = "child"
    op = run([item("Tool")])["operation"]
    assert op["result"] == "success" and w.ticks >= 3


def test_cancelled_uninstaller_is_reported_as_still_installed(w):
    w.behaviour = "cancel"
    op = run([item("Tool")])["operation"]
    assert op["result"] == "failed" and "continua instalado" in op["error"]


def test_uac_denied(w):
    w.behaviour = "deny"
    op = run([item("Tool")])["operation"]
    assert op["result"] == "failed" and "UAC" in op["error"] and w.started == []


def test_launcher_uri_opens_the_launcher(w):
    op = run([item("Game")])["operation"]
    assert w.uris == ["steam://uninstall/123"] and op["state_after"]["installed"] is None


def test_launcher_exe_is_handed_off_without_verdict(w):
    op = run([item("Wall")])["operation"]
    assert w.started == [(r"C:\steam\steam.exe", "steam://uninstall/431960")]
    assert op["result"] == "success" and op["state_after"]["installed"] is None and "Steam" in op["state_after"]["note"]


def test_rejections(w):
    r = plans.create([item("Quiet"), item("NoRm"), item("Orphan"), item("WOP"),
                      {"type": "app.uninstall", "target": {"id": "appx:Some.App_1.0_x64__abc", "name": "Store"}},
                      item("Missing"), {"type": "app.uninstall", "target": {"id": 5}}], source="apps")
    assert r["plan"] is None
    reasons = [x["reason"] for x in r["rejected"]]
    assert "silêncio" in reasons[0]
    assert "não permite" in reasons[1]
    assert "não existe mais" in reasons[2]
    assert "próprio Windows Optimizer Pro" in reasons[3]
    assert "Configurações" in reasons[4]
    assert "não existe" in reasons[5] and "não existe" in reasons[6]
    assert w.started == [] and w.uris == []


def test_changed_entry_after_review_is_skipped(w):
    p = plans.create([item("Tool")], source="apps")["plan"]
    w.reg[f"reg:{HKCU}:Tool"]["UninstallString"] = r'"C:\apps\tool\outro.exe"'
    w.files.add(r"C:\apps\tool\outro.exe")
    tok = plans.authorize(p["id"], p["content_hash"])["token"]
    runner.execute(p["id"], tok, background=False)
    assert runner.status(p["id"])["items"][0]["operation"]["result"] == "skipped_changed" and w.started == []


def test_not_reversible(w):
    op = run([item("Tool")])["operation"]
    with pytest.raises(runner.RevertError, match="não pode ser desfeita"):
        runner.revert(op["id"])


def test_find_registry_app_and_split_command():
    assert col.find_registry_app("reg:HKCU\\X:") is None and col.find_registry_app("appx:x") is None
    assert col.split_command(r'"C:\a b\u.exe" /x') == (r"C:\a b\u.exe", "/x")
    assert col.split_command(r"C:\a b\u.exe --mode ask") == (r"C:\a b\u.exe", "--mode ask")
