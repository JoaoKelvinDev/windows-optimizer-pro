from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from wop_engine.core import errors
from wop_engine.desktop import app
from wop_engine.desktop.bridge import Bridge


# ------------------------------------------------------------------ ponte (sem janela)

def public_members(obj) -> list[str]:
    return sorted(n for n in dir(obj) if not n.startswith("_"))


def test_bridge_exposes_only_call():
    """O pywebview expõe todo membro público: só `call` pode existir."""
    assert public_members(Bridge()) == ["call"]


def test_bridge_ok():
    assert Bridge().call("system.ping", {"echo": "x"}) == {"ok": True, "result": {"pong": True, "echo": "x"}}


def test_bridge_params_default_to_empty():
    assert Bridge().call("system.ping")["ok"] is True


@pytest.mark.parametrize(
    "method,params,code",
    [
        ("os.system", {"cmd": "dir"}, errors.METHOD_NOT_FOUND),
        ("system.ping", {"echo": 1}, errors.INVALID_PARAMS),
        ("system.ping", ["x"], errors.INVALID_PARAMS),
        (None, None, errors.INVALID_REQUEST),
        (123, None, errors.INVALID_REQUEST),
    ],
)
def test_bridge_rejections(method, params, code):
    resp = Bridge().call(method, params)
    assert resp["ok"] is False and resp["error"]["code"] == code


def test_ui_index_points_to_single_file_build():
    index = app.ui_index()
    html = index.read_text(encoding="utf-8")
    assert index.name == "index.html"
    # build em arquivo único: nenhum script/CSS externo nem URL remota
    assert 'src="http' not in html and 'href="http' not in html
    assert "<script" in html and "assets/" not in html


def test_visibility_script_only_accepts_known_states():
    assert "'hidden'" in app.visibility_script("hidden")
    with pytest.raises(ValueError):
        app.visibility_script("');alert(1);//")


# ------------------------------------------------------------------ janela real

@pytest.mark.gui
def test_real_window(tmp_path: Path):
    out = tmp_path / "gui.json"
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("gui_smoke.py")), str(out)],
        capture_output=True, text=True, timeout=360,
    )
    assert out.exists(), f"sem resultado; stderr:\n{proc.stderr}"
    result = json.loads(out.read_text(encoding="utf-8"))
    assert "fatal" not in result, result
    assert result["keys"] == ["call"]                         # a página só enxerga `call`
    assert result["badCode"] == errors.METHOD_NOT_FOUND        # método não registrado é recusado
    assert result["badParamsCode"] == errors.INVALID_PARAMS
    assert result["navCount"] == 14
    assert result["h1"] == "Dashboard"
    assert result["hasCpuCard"] and not result["hasError"], result["text"]
    assert result["liveText"], result["text"]                 # leituras em tempo real chegando
    assert result["chartLines"] >= 2, result                  # gráficos de CPU e RAM desenhados
    assert proc.returncode == 0, proc.stderr
    # tela de Processos (2B)
    assert result["procH1"] == "Processos"
    assert not result["procError"], result["procText"]
    assert result["procRows"] >= 20 and result["procHasSystem"], result
    assert result["procPanel"], result["procText"]
    assert result["procKillButtons"] == 0  # painel do System (protegido): sem botões
    assert result["procLocked"], result["procText"]
    assert result["procAppActions"], result["procText"]
    # tela de Aplicativos instalados (2C)
    assert result["appsH1"] == "Aplicativos instalados"
    assert not result["appsError"], result["appsText"]
    assert result["appsRows"] >= 10, result["appsText"]
    assert result["appsPanel"], result["appsText"]
    assert result["appsUninstallButtons"] == 1  # 4F-1: "Desinstalar…" no painel do Git (não é clicado)
    # tela de Inicialização (2D)
    assert result["stH1"] == "Inicialização"
    assert not result["stError"], result["stText"]
    assert result["stRows"] >= 1, result["stText"]
    assert result["stPanel"], result["stText"]
    assert result["stChangeButtons"] <= 1  # 4C: só o "Desativar…/Reativar…" do item aberto
    if result["stBoxes"]:  # 4C: revisão aberta e fechada sem executar
        assert result["stDialogItems"] is None or result["stDialogItems"] >= 1, result
        assert result["stDialogClosed"] in (None, True), result
    assert result["stUnchanged"], "estados da inicialização mudaram sem execução"
    # tela de Serviços do Windows (2E)
    assert result["svH1"] == "Serviços do Windows"
    assert not result["svError"], result["svText"]
    assert result["svRows"] >= 100, result["svText"]
    assert result["svRpcEssential"], result["svText"]
    assert result["svPanel"], result["svText"]
    assert result["svChangeButtons"] == 0  # RpcSs é essencial: sem botões
    assert result["svLocked"], result["svText"]
    assert result["svThirdControls"], result["svText"]
    # tela de Drivers (D-1)
    assert result["drH1"] == "Drivers"
    assert not result["drError"] and result["drChecked"], result["drText"]
    assert result["drInstallButtons"] == 0  # a tela só avisa e abre as telas oficiais
    assert result["drBadTarget"] == errors.INVALID_PARAMS
    assert result["drRuntimesTab"], result["drText"]  # D-3
    assert result["drUpdatesTab"] and result["drCheckState"] == "idle"  # D-2: abrir a aba não consulta a internet
    # tela de Armazenamento (2F)
    assert result["stoH1"] == "Armazenamento"
    assert not result["stoError"], result["stoText"]
    assert result["stoVolumes"] >= 1 and result["stoAnalyzeButton"], result["stoText"]
    assert result["stoDeleteButtons"] == 0
    assert result["stoScanState"] == "done" and result["stoScanFiles"] >= 1, result
    assert result["stoFolderItems"] >= 1
    assert result["stoRevealBadCode"] == errors.INVALID_PARAMS  # só caminhos vindos da análise
    # Análise completa (3A)
    assert result["anH1"] == "Análise completa" and result["anStarted"]
    assert result["anResult"], result["anResultText"]
    assert "Falhou" not in result["anResultText"].split("Etapas")[0], result["anResultText"]
    assert result["anHistory"] >= 1
    assert result["anActionButtons"] == 0
    # Limpeza (3B): resultado gravado pela análise completa, reanálise pela tela, nada para apagar
    assert result["clH1"] == "Limpeza inteligente", result
    assert result["clHadSaved"] and result["clRescanned"], result["clText"]
    assert result["clResumo"] and "Recuperável no total" in result["clResumo"], result["clText"]
    assert not result["clError"], result["clText"]
    assert result["clDeleteButtons"] == 0
    assert result["clRevealBadCode"] == errors.INVALID_PARAMS
    # Limpeza com quarentena (4B): revisão aberta e fechada sem executar; quarentena continua vazia
    assert result["clQuarantine"] and "Quarentena" in result["clQuarantine"], result["clText"]
    if result["clCheckboxes"]:
        assert result["clDialogItems"] is None or result["clDialogItems"] >= 1, result
        assert result["clDialogClosed"] in (None, True), result
    assert result["clQuarantineFiles"] == 0
    # Desempenho (3C): relatório da medição feita na análise completa, eventos, inicialização e energia
    assert result["pfH1"] == "Desempenho", result
    assert not result["pfError"], result["pfText"]
    assert result["pfSummary"] and "feita na análise completa" in result["pfSummary"], result["pfText"]
    for region in ("Gargalos", "Detalhes da medição", "Inicialização", "Eventos do sistema", "Energia"):
        assert region in result["pfSections"], (region, result["pfSections"])
    assert result["pfMeasureButton"] and result["pfActionButtons"] == 0
    # Relatórios e Dashboard com índice de saúde (3D)
    assert result["rpH1"] == "Relatórios" and not result["rpError"], result["rpText"]
    assert result["rpHealth"] and "Como é calculado" not in result["rpHealth"] and "metodologia v2" in result["rpHealth"], result["rpHealth"]
    assert result["rpRecs"] >= 0 and result["rpSaveButton"] and result["rpActionButtons"] == 0, result["rpText"]
    assert result["rpPdfButton"] and result["rpCompareArea"], result["rpText"]  # 5B
    assert result["dbHealth"] and "Recomendações pendentes:" in result["dbHealth"] and "Como é calculado" in result["dbHealth"], result["dbHealth"]
    # Otimização inteligente (4F-2): recomendações da análise; nada pré-selecionado; revisão aberta e fechada sem executar
    assert result["opH1"] == "Otimização inteligente" and not result["opError"], result["opText"]
    assert not result["opNoAnalysis"] and result["opTabs"] == ["Segura", "Personalizada", "Avançada"], result
    assert result["opCheckedAtStart"] == 0, result
    if result["opCheckboxes"]:
        assert result["opDialogItems"] is None or result["opDialogItems"] >= 1, result
        assert result["opDialogClosed"] in (None, True), result
    # Histórico (5A): nada foi executado pelas sondas; tela e consulta respondem sem erro
    assert result["hiH1"] == "Histórico" and not result["hiError"], result["hiText"]
    assert result["hiModuleChips"] == 6 and result["hiTotal"] == 0, result
    assert "Nenhuma alteração" in result["hiText"], result["hiText"]
    # 5C: Configurações e compatibilidade de tela (janela mínima e zoom de 125%)
    lay = result["layout"]
    assert "fatal" not in lay, lay
    assert lay["settingsH1"] == "Configurações" and not lay["settingsError"], lay["settingsText"]
    assert lay["settingsRegions"] == ["Geral", "Histórico", "Dados do aplicativo", "Sobre"], lay["settingsRegions"]
    assert len(lay["normal"]) == 14 and all(x["h1"] for x in lay["normal"]), lay["normal"]
    # o zoom real do WebView2 reduz a largura em pixels CSS (prova de que a 2ª medição foi mesmo com zoom)
    assert lay["width"] <= app.MIN_SIZE[0], lay["width"]  # a medição foi mesmo com a janela no tamanho mínimo
    assert len(lay["zoomed"]) == 14 and lay["zoomedWidth"] < lay["width"] * 0.9, (lay["width"], lay["zoomedWidth"])
    wide = [x for x in lay["normal"] + lay["zoomed"] if x["overflow"] > 1]
    assert not wide, (lay["width"], wide)


def test_gui_probe_is_valid_javascript(tmp_path: Path):
    """Um erro de sintaxe na sonda não gera erro: ela só não responde, e o teste da janela espera 5 min."""
    import shutil

    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js não encontrado")
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        import gui_smoke
    finally:
        sys.path.pop(0)
    for name in ("PROBE", "LAYOUT_PROBE"):
        js = tmp_path / f"{name}.js"
        js.write_text(getattr(gui_smoke, name), encoding="utf-8")
        proc = subprocess.run([node, "--check", str(js)], capture_output=True, text=True, timeout=60)
        assert proc.returncode == 0, (name, proc.stderr)


@pytest.mark.parametrize("area, size, minimum", [
    ((1920, 1032), (1280, 820), (640, 480)),  # cabe o tamanho ideal
    ((1536, 816), (1280, 792), (640, 480)),   # 1920×1080 com escala de 125%: antes o rodapé ficava atrás da barra
    ((1093, 566), (1069, 542), (640, 480)),   # notebook 1366×768 com 125%
    ((600, 400), (600, 400), (600, 400)),     # tela menor que o mínimo
    (None, (1280, 820), (640, 480)),          # sem a informação do Windows
])
def test_window_never_opens_larger_than_the_screen(area, size, minimum):
    from wop_engine.desktop import app

    assert app.window_sizes(area) == (size, minimum)


def test_work_area_is_readable():
    from wop_engine.desktop import app

    area = app.work_area()
    assert area is None or min(area) > 0