"""Etapa 4C: desativar/reativar itens da inicialização (reversível, nada é apagado).

Tudo em HKCU\\Software\\WOPTest (criado e removido pelo teste). As chaves reais de inicialização e as
tarefas reais do Agendador nunca são tocadas; o teste do Agendador usa uma tarefa própria temporária.
"""

from __future__ import annotations

import winreg

import pytest

from wop_engine.authorization import plans
from wop_engine.collectors import startup as col
from wop_engine.executor import base, runner, startup_ops
from wop_engine.executor.runner import RevertError

TEST = r"Software\WOPTest"
APPROVED = TEST + r"\Approved"
APPX = TEST + r"\AppModel"


def _delete_tree(root, path):
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    sub = winreg.EnumKey(k, 0)
                except OSError:
                    break
                _delete_tree(root, path + "\\" + sub)
        winreg.DeleteKey(root, path)
    except FileNotFoundError:
        pass


def _set(path, name, typ, value):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, typ, value)


def _get(path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except FileNotFoundError:
        return None


class World:
    """Itens falsos cujo ESTADO vem das chaves de teste, como o coletor real faria."""

    def __init__(self):
        self.tasks = {r"\Minha tarefa": True}
        self.analysis = {}

    def item(self, item_id):
        defs = {
            "reg:app": dict(source="run", scope="user", name="Meu App", key={"root": "HKCU", "path": APPROVED + r"\Run", "name": "Meu App"}),
            "folder:tool": dict(source="startup_folder", scope="user", name="Tool", key={"root": "HKCU", "path": APPROVED + r"\StartupFolder", "name": "Tool.lnk"}),
            "appx:fam:t1": dict(source="appx", scope="user", name="App da Loja", key={"root": "HKCU", "path": APPX + r"\fam\t1", "name": "State", "kind": "appx"}),
            "reg:machine": dict(source="run", scope="machine", name="Da máquina", key={"root": "HKCU", "path": APPROVED + r"\Run", "name": "M"}),
            "reg:fora": dict(source="run", scope="user", name="Fora", key={"root": "HKCU", "path": r"Software\Microsoft\Windows\CurrentVersion\Run", "name": "x"}),
            "reg:once": dict(source="runonce", scope="user", name="Uma vez", key=None),
            "task:\\Minha tarefa": dict(source="task", scope="user", name="Minha tarefa", key=None),
        }
        d = defs.get(item_id)
        if d is None:
            return None
        if d["source"] == "task":
            if item_id[5:] not in self.tasks:
                return None
            state = "enabled" if self.tasks[item_id[5:]] else "disabled"
        elif d["source"] == "runonce":
            state = "run_once"
        elif d["source"] == "appx":
            v = _get(d["key"]["path"], "State")
            state = "enabled" if v in (None, 2) else "disabled"
        else:
            st = col.approved_state(_get(d["key"]["path"], d["key"]["name"]))
            state = "enabled" if st is None else st[0]
        return {"id": item_id, "source": d["source"], "scope": d["scope"], "name": d["name"], "origin": "teste",
                "command": f'"C:\\x\\{d["name"]}.exe"', "exe": None, "exe_exists": False, "approved_key": d["key"],
                "task_path": item_id[5:] if d["source"] == "task" else None,
                "status": {"state": state, "label": state}}

    def analyze(self, item):
        a = {"category": "app", "category_label": "Aplicativo", "risk": "low", "publisher": "Editora",
             "recommendation": "Desativar costuma acelerar o início.",
             "change": {"allowed": item["source"] in ("run", "startup_folder", "appx", "task"), "reason": "Execução única."}}
        a.update(self.analysis.get(item["id"], {}))
        return a


@pytest.fixture
def world(monkeypatch):
    w = World()
    _delete_tree(winreg.HKEY_CURRENT_USER, TEST)
    _set(TEST + r"\Run", "Meu App", winreg.REG_SZ, r'"C:\x\Meu App.exe"')  # a entrada Run "real" do teste
    originals = {t: base.get(t) for t in ("startup.disable", "startup.enable")}
    for t in originals:
        base.unregister(t)
    ops = [startup_ops.StartupStateOp(e, finder=w.item, allowed_prefixes=(TEST + "\\",), analyze=w.analyze,
                                      task_get=lambda p: w.tasks.get(p), task_set=lambda p, v: w.tasks.__setitem__(p, v))
           for e in (False, True)]
    for op in ops:
        base.register(op)
    monkeypatch.setattr(plans, "is_admin", lambda: False)
    yield w
    for op in ops:
        base.unregister(op.type)
    for op in originals.values():
        if op is not None:
            base.register(op)
    _delete_tree(winreg.HKEY_CURRENT_USER, TEST)


def run(items, phrases=None):
    r = plans.create(items, source="startup")
    p = r["plan"]
    assert p is not None, r["rejected"]
    tok = plans.authorize(p["id"], p["content_hash"], phrases)["token"]
    runner.execute(p["id"], tok, background=False)
    return runner.status(p["id"])


def dis(i):
    return {"type": "startup.disable", "target": {"id": i}}


def ena(i):
    return {"type": "startup.enable", "target": {"id": i}}


def test_disable_uses_startup_approved_and_revert_restores_default(world):
    st = run([dis("reg:app")])
    op = st["items"][0]["operation"]
    assert op["result"] == "success"
    raw = _get(APPROVED + r"\Run", "Meu App")
    assert raw[0] == 0x03 and len(raw) == 12  # igual ao Gerenciador de Tarefas
    assert _get(TEST + r"\Run", "Meu App") is not None  # a entrada não foi apagada
    assert world.item("reg:app")["status"]["state"] == "disabled"
    runner.revert(op["id"])
    assert _get(APPROVED + r"\Run", "Meu App") is None  # voltou ao padrão (sem registro = ativado)
    assert world.item("reg:app")["status"]["state"] == "enabled"


def test_enable_then_revert_restores_exact_previous_bytes(world):
    old = bytes([0x03, 0, 0, 0]) + bytes(range(8))
    _set(APPROVED + r"\StartupFolder", "Tool.lnk", winreg.REG_BINARY, old)
    op = run([ena("folder:tool")])["items"][0]["operation"]
    assert op["result"] == "success" and _get(APPROVED + r"\StartupFolder", "Tool.lnk") == bytes([0x02]) + bytes(11)
    runner.revert(op["id"])
    assert _get(APPROVED + r"\StartupFolder", "Tool.lnk") == old


def test_store_app_state(world):
    op = run([dis("appx:fam:t1")])["items"][0]["operation"]
    assert op["result"] == "success" and _get(APPX + r"\fam\t1", "State") == 1
    assert run([ena("appx:fam:t1")])["items"][0]["operation"]["result"] == "success"
    assert _get(APPX + r"\fam\t1", "State") == 2
    with pytest.raises(RevertError):  # o estado já não é o que o "desativar" deixou
        runner.revert(op["id"])
    assert _get(APPX + r"\fam\t1", "State") == 2


def test_revert_blocked_when_changed_by_someone_else(world):
    op = run([dis("reg:app")])["items"][0]["operation"]
    _set(APPROVED + r"\Run", "Meu App", winreg.REG_BINARY, bytes([0x02]) + bytes(11))  # reativado pelo Gerenciador
    with pytest.raises(RevertError, match="alterado depois"):
        runner.revert(op["id"])
    assert _get(APPROVED + r"\Run", "Meu App") == bytes([0x02]) + bytes(11)


def test_task_disable_and_revert(world):
    op = run([dis("task:\\Minha tarefa")])["items"][0]["operation"]
    assert op["result"] == "success" and world.tasks["\\Minha tarefa"] is False
    runner.revert(op["id"])
    assert world.tasks["\\Minha tarefa"] is True


def test_rejections(world):
    world.analysis["reg:app"] = {"change": {"allowed": False, "reason": "Bloqueado: componente essencial, de segurança ou driver."}}
    _set(APPX + r"\fam\t1", "State", winreg.REG_DWORD, 1)
    r = plans.create([dis("reg:app"), dis("reg:fora"), dis("reg:once"), dis("appx:fam:t1"), ena("task:\\Minha tarefa"),
                      dis("nao:existe")], source="startup")
    assert r["plan"] is None
    reasons = [x["reason"] for x in r["rejected"]]
    assert "essencial" in reasons[0]
    assert "fora do permitido" in reasons[1]
    assert "Execução única" in reasons[2]
    assert reasons[3] == "Já está desativado."
    assert reasons[4] == "Já está ativado."
    assert "não existe" in reasons[5]
    assert _get(r"Software\Microsoft\Windows\CurrentVersion\Run", "x") is None


def test_changed_after_review_is_skipped(world):
    p = plans.create([dis("reg:app")], source="startup")["plan"]
    _set(APPROVED + r"\Run", "Meu App", winreg.REG_BINARY, bytes([0x03, 0, 0, 0]) + bytes(8))  # desativado por outro
    tok = plans.authorize(p["id"], p["content_hash"])["token"]
    runner.execute(p["id"], tok, background=False)
    op = runner.status(p["id"])["items"][0]["operation"]
    assert op["result"] == "skipped_blocked" and op["error"] == "Já está desativado."
    assert _get(APPROVED + r"\Run", "Meu App") == bytes([0x03, 0, 0, 0]) + bytes(8)


def test_same_state_but_different_value_is_skipped_as_changed(world):
    _set(APPROVED + r"\Run", "Meu App", winreg.REG_BINARY, bytes([0x02]) + bytes(11))
    p = plans.create([dis("reg:app")], source="startup")["plan"]
    _set(APPROVED + r"\Run", "Meu App", winreg.REG_BINARY, bytes([0x06]) + bytes(11))  # ainda "ativado", valor diferente
    tok = plans.authorize(p["id"], p["content_hash"])["token"]
    runner.execute(p["id"], tok, background=False)
    assert runner.status(p["id"])["items"][0]["operation"]["result"] == "skipped_changed"
    assert _get(APPROVED + r"\Run", "Meu App") == bytes([0x06]) + bytes(11)


def test_hardware_needs_typed_name(world):
    world.analysis["reg:app"] = {"category": "hardware", "risk": "high"}
    p = plans.create([dis("reg:app")], source="startup")["plan"]
    item = p["items"][0]
    assert item["risk"] == "high" and item["confirm_phrase"] == "Meu App"
    with pytest.raises(plans.AuthorizationError):
        plans.authorize(p["id"], p["content_hash"])
    assert plans.authorize(p["id"], p["content_hash"], {str(item["id"]): "meu app"})["token"]


def test_enable_unknown_is_moderate_and_review_text(world):
    world.analysis["reg:app"] = {"category": "unknown", "risk": "moderate"}
    _set(APPROVED + r"\Run", "Meu App", winreg.REG_BINARY, bytes([0x03]) + bytes(11))
    p = plans.create([ena("reg:app")], source="startup")["plan"]
    d = p["items"][0]["display"]
    assert p["items"][0]["risk"] == "moderate" and d["what"].startswith("Reativar") and "StartupApproved" not in d["what"]


def test_approved_bytes_format():
    assert startup_ops.approved_bytes(True) == bytes([2]) + bytes(11)
    off = startup_ops.approved_bytes(False)
    assert off[0] == 3 and col.approved_state(off)[0] == "disabled" and col.approved_state(off)[1] is not None


def test_task_owner_rule():
    me = {"jkzin", "pc\\jkzin", "s-1-5-21-1"}
    assert col.task_user_owned("Jkzin", 0, me)
    assert col.task_user_owned("S-1-5-21-1", 0, me)
    assert not col.task_user_owned("Jkzin", 1, me)        # executar com privilégios mais altos
    assert not col.task_user_owned(None, 0, me)            # tarefa de grupo (ex.: Usuários autenticados)
    assert not col.task_user_owned("SYSTEM", 0, me)


def test_app_registers_startup_types():
    startup_ops.register_all()
    assert {"startup.disable", "startup.enable"} <= set(base.registered())
    assert base.get("startup.disable").reversible


def test_real_task_scheduler_toggle():
    """Liga/desliga uma tarefa PRÓPRIA do teste (gatilho por horário), criada e removida aqui."""
    import pythoncom
    import win32com.client

    name = "WOPTest_4C"
    pythoncom.CoInitialize()
    try:
        svc = win32com.client.Dispatch("Schedule.Service")
        svc.Connect()
        root = svc.GetFolder("\\")
        d = svc.NewTask(0)
        d.RegistrationInfo.Description = "Teste do Windows Optimizer Pro (removida pelo próprio teste)"
        d.Settings.Enabled = True
        t = d.Triggers.Create(1)  # horário único, no futuro distante
        t.StartBoundary = "2099-01-01T00:00:00"
        a = d.Actions.Create(0)
        a.Path = "cmd.exe"
        a.Arguments = "/c exit"
        try:
            root.RegisterTaskDefinition(name, d, 6, None, None, 3)  # criar/atualizar, logon interativo
        except Exception as exc:
            pytest.skip(f"O Agendador não permitiu criar a tarefa de teste: {exc}")
        del t, a, d, root, svc
    finally:
        pythoncom.CoUninitialize()
    path = "\\" + name
    try:
        assert startup_ops.task_enabled(path) is True
        startup_ops.set_task_enabled(path, False)
        assert startup_ops.task_enabled(path) is False
        startup_ops.set_task_enabled(path, True)
        assert startup_ops.task_enabled(path) is True
    finally:
        pythoncom.CoInitialize()
        try:
            svc = win32com.client.Dispatch("Schedule.Service")
            svc.Connect()
            svc.GetFolder("\\").DeleteTask(name, 0)
            del svc
        finally:
            pythoncom.CoUninitialize()


def test_machine_item_runs_in_elevated_process(world, monkeypatch):
    """4D-2: item da máquina inteira entra no plano e é alterado pelo processo elevado (UAC simulado)."""
    import uac_sim

    launch = uac_sim.use(monkeypatch)
    r = plans.create([dis("reg:machine")], source="startup")
    it = r["plan"]["items"][0]
    assert it["requires_admin"] and "todos os usuários" in it["display"]["note"]
    tok = plans.authorize(r["plan"]["id"], r["plan"]["content_hash"])["token"]
    runner.execute(r["plan"]["id"], tok, background=False)
    op = runner.status(r["plan"]["id"])["items"][0]["operation"]
    assert op["result"] == "success" and launch.calls[0][0] == "plan"
    assert _get(APPROVED + r"\Run", "M")[0] == 0x03
    runner.revert(op["id"])
    assert launch.calls[-1][0] == "revert" and _get(APPROVED + r"\Run", "M") is None


def test_machine_item_uac_denied_changes_nothing(world, monkeypatch):
    import uac_sim

    uac_sim.use(monkeypatch, uac_sim.Launcher(accept=False))
    r = plans.create([dis("reg:machine"), dis("reg:app")], source="startup")
    tok = plans.authorize(r["plan"]["id"], r["plan"]["content_hash"])["token"]
    runner.execute(r["plan"]["id"], tok, background=False)
    res = {i["display"]["name"]: i["operation"]["result"] for i in runner.status(r["plan"]["id"])["items"]}
    assert res == {"Da máquina": "skipped_blocked", "Meu App": "success"}
    assert _get(APPROVED + r"\Run", "M") is None
