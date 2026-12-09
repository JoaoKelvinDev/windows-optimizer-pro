"""Recomendações individualizadas (spec 8; Etapa 3D). Funções puras sobre os achados de uma análise.

Uma recomendação por achado acionável, com os campos da especificação: o que fazer, por quê,
evidências, benefício esperado (qualitativo), risco, efeito colateral, reversão, necessidade de
administrador, estado atual e pretendido, prioridade e COMO será feito (pelo aplicativo na Fase 4 ou
manualmente com as ferramentas do Windows). Nada aqui executa ações.

Achados só informativos (ex.: consumo pontual, arquivo grande) não geram recomendação.
"""

from __future__ import annotations

from typing import Any

GB = 1024**3

HOW_APP = "app"          # o aplicativo poderá executar, na Fase 4, com seleção e dupla confirmação
HOW_MANUAL = "manual"    # orientação: feito pelo usuário, com as ferramentas do Windows ou do fabricante
HOW_LABEL = {HOW_APP: "Pelo aplicativo, na Fase 4 (seleção + dupla confirmação)",
             HOW_MANUAL: "Manualmente, com as ferramentas do Windows ou do fabricante"}
PRIORITY_LABEL = {1: "alta", 2: "média", 3: "baixa"}


def _size(n: int | float | None) -> str:
    if not n:
        return "—"
    return f"{n / GB:.1f} GB".replace(".", ",") if n >= GB else f"{n / 1024**2:.0f} MB"


def rec(f: dict[str, Any], *, action: str, reason: str, benefit: str, side_effects: str, reversible: bool,
        reversal: str | None, requires_admin: bool, current: str, target: str, priority: int, how: str,
        screen: str | None = None, risk: str | None = None) -> dict[str, Any]:
    data = f.get("data") or f
    return {
        "finding_id": f.get("id"), "module": f["module"], "target_id": f["target_id"],
        "action": action, "reason": reason, "benefit": benefit, "side_effects": side_effects,
        "reversible": reversible, "reversal": reversal, "requires_admin": requires_admin,
        "priority": priority, "priority_label": PRIORITY_LABEL[priority],
        "risk": risk or f["risk"], "confidence": f["confidence"], "evidence": f["evidence"],
        "current_state": current, "target_state": target, "how": how, "how_label": HOW_LABEL[how],
        "screen": screen or data.get("screen"), "title": data.get("title"),
    }


def _data(f: dict[str, Any]) -> dict[str, Any]:
    return f.get("data") or f


# --------------------------------------------------------------------------- por módulo


def _startup(f: dict[str, Any]) -> dict[str, Any] | None:
    d = _data(f)
    name = d.get("name") or f["target_id"]
    machine = d.get("scope") == "machine" or d.get("source_kind") == "task"
    if d.get("signal") == "location_signature":
        return rec(
            f, action=f"Investigar a origem de {name}",
            reason="Local ou assinatura do arquivo não conferem com o esperado. Isso não prova que seja malicioso.",
            benefit="Confirmar se o item é legítimo antes de qualquer decisão.",
            side_effects="Nenhum: é só verificação (abra o local do arquivo, confira o fabricante e, se não reconhecer, faça uma "
                         "verificação com o antivírus).",
            reversible=True, reversal=None, requires_admin=False, current="Inicia com o Windows", target="Origem confirmada",
            priority=2, how=HOW_MANUAL)
    if d.get("signal") == "orphan":
        return rec(f, action=f"Desativar a entrada órfã {name}", reason="A entrada aponta para um arquivo que não existe mais.",
                   benefit="Organização: a entrada fica marcada como desativada. Não muda o desempenho (ela não executa nada).",
                   side_effects="Nenhum esperado. A entrada não é apagada.", reversible=True,
                   reversal=d.get("reversal") or "Reativar na tela Inicialização.",
                   requires_admin=machine, current="Entrada sem arquivo", target="Entrada desativada", priority=3, how=HOW_APP)
    if d.get("signal") == "startup_enabled":
        side = ("O programa não abrirá sozinho: notificações, sincronização ou recursos em segundo plano dele só "
                "funcionam depois que você o abrir. Não desinstala nada.")
        if f["classification"] == "Software de hardware":
            side += (" Por ser software do fabricante do hardware, teclas de atalho, controle de ventoinhas, iluminação ou "
                     "perfis de energia podem não funcionar até ele ser aberto.")
        elif f["classification"] == "Sem informações suficientes":
            side += " Não há informações suficientes sobre o programa: confira o que ele faz antes de decidir."
        return rec(f, action=f"Desativar a inicialização automática de {name}",
                   reason="O programa abre sozinho a cada início do Windows.",
                   benefit="Pode deixar o início do Windows mais rápido e liberar memória após o logon. O ganho não foi medido.",
                   side_effects=side,
                   reversible=True, reversal=d.get("reversal") or "Reativar na tela Inicialização.", requires_admin=machine,
                   current="Ativado", target="Desativado", priority=3, how=HOW_APP, risk=f["risk"])
    return None


def _services(f: dict[str, Any]) -> dict[str, Any] | None:
    d = _data(f)
    name = d.get("display_name") or f["target_id"]
    if d.get("signal") == "location_signature":
        return rec(f, action=f"Investigar o serviço {name}",
                   reason="Nome, local ou assinatura do serviço não conferem com o esperado. Isso não prova que seja malicioso.",
                   benefit="Confirmar se o serviço é legítimo antes de qualquer decisão.",
                   side_effects="Nenhum: é só verificação.", reversible=True, reversal=None, requires_admin=False,
                   current=f"{d.get('state') or '—'}, início {d.get('start_type') or '—'}", target="Origem confirmada",
                   priority=2, how=HOW_MANUAL)
    if d.get("signal") == "missing_file":
        return rec(f, action=f"Revisar o serviço sem arquivo {name}",
                   reason="O arquivo do serviço não existe mais; normalmente é resto de um programa desinstalado.",
                   benefit="Evita tentativas de início que falham e mensagens de erro no log. Não muda o desempenho.",
                   side_effects="Se o programa dono for reinstalado, ele recria o serviço.",
                   reversible=True, reversal="Restaurar o tipo de inicialização anterior (registrado antes da alteração).",
                   requires_admin=True, current=f"Início {d.get('start_type') or '—'}", target="Desativado", priority=3, how=HOW_APP)
    if d.get("signal") == "unknown":
        return rec(f, action=f"Não alterar o serviço {name} sem investigar",
                   reason="Não há informações suficientes para saber o impacto de mudá-lo.",
                   benefit="Evita quebrar algum programa ou recurso do Windows.",
                   side_effects="Nenhum.", reversible=True, reversal=None, requires_admin=False,
                   current=f"{d.get('state') or '—'}, início {d.get('start_type') or '—'}", target="Sem alteração", priority=3,
                   how=HOW_MANUAL)
    return None


def _processes(f: dict[str, Any]) -> dict[str, Any] | None:
    d = _data(f)
    if d.get("signal") != "location_signature":
        return None
    return rec(f, action=f"Investigar o processo {f['target_id'].split(':')[0]}",
               reason="Nome, local ou assinatura do executável não conferem com o esperado. Isso não prova que seja malicioso.",
               benefit="Confirmar se o processo é legítimo.",
               side_effects="Nenhum: é só verificação (confira o local do arquivo e o fabricante; se não reconhecer, faça uma "
                            "verificação com o antivírus).",
               reversible=True, reversal=None, requires_admin=False, current="Em execução", target="Origem confirmada",
               priority=2, how=HOW_MANUAL)


def _cleanup(f: dict[str, Any]) -> dict[str, Any] | None:
    d = _data(f)
    size = _size(d.get("bytes"))
    if f["target_id"] == "low_risk":
        return rec(f, action=f"Remover arquivos de baixo risco ({size})",
                   reason="Temporários, miniaturas, relatórios de erro e caches que o Windows recria.",
                   benefit=f"Libera cerca de {size} (estimativa; o espaço real é medido depois da remoção).",
                   side_effects="Miniaturas e alguns caches são recriados aos poucos. Arquivos em uso são ignorados.",
                   reversible=True, reversal="Quarentena quando possível, com prazo para restaurar.", requires_admin=False,
                   current=f"{size} ocupados", target="Arquivos removidos", priority=2, how=HOW_APP, screen="cleanup")
    if f["target_id"] == "recycle_bin":
        return rec(f, action=f"Esvaziar a Lixeira ({size}) depois de conferir o conteúdo",
                   reason="Itens que você já excluiu continuam ocupando espaço.", benefit=f"Libera cerca de {size} (estimativa).",
                   side_effects="Os itens deixam de poder ser restaurados.", reversible=False, reversal=None, requires_admin=False,
                   current=f"{size} na Lixeira", target="Lixeira vazia", priority=3, how=HOW_APP, screen="cleanup")
    if d.get("kind") == "opportunity":
        return rec(f, action=f"Avaliar a limpeza: {d.get('title', '').split(':', 1)[-1].strip()}",
                   reason=d.get("detail") or "Cache que pode ser recriado.",
                   benefit=f"Libera cerca de {size} (estimativa).",
                   side_effects="Cache é recriado com o uso: o primeiro carregamento depois da remoção pode ser mais lento.",
                   reversible=True, reversal="Quarentena quando possível.", requires_admin=False,
                   current=f"{size} ocupados", target="Cache removido", priority=3, how=HOW_APP, screen="cleanup", risk="moderate")
    if d.get("kind") == "info":
        return rec(f, action=f"Se não precisar mais: {d.get('title')}", reason=d.get("detail") or "",
                   benefit=f"Libera cerca de {size} (estimativa).",
                   side_effects="Remove a possibilidade de voltar à versão anterior do Windows.", reversible=False, reversal=None,
                   requires_admin=True, current="Presente", target="Removido pelas ferramentas do Windows", priority=3, how=HOW_MANUAL,
                   screen="cleanup")
    return None


def _system(f: dict[str, Any]) -> dict[str, Any] | None:
    if f["target_type"] != "volume":
        return None
    return rec(f, action=f"Liberar espaço em {f['target_id']}", reason=_data(f).get("detail") or "Pouco espaço livre.",
               benefit="Evita falhas de atualização e de gravação de arquivos temporários.",
               side_effects="Depende do que for removido: comece pela Limpeza de baixo risco.", reversible=True,
               reversal="Depende da ação escolhida.", requires_admin=False, current="Pouco espaço livre", target="Espaço livre acima de 15%",
               priority=1, how=HOW_MANUAL, screen="cleanup")


def _performance(f: dict[str, Any]) -> dict[str, Any] | None:
    d = _data(f)
    if d.get("kind") != "attention":
        return None
    return rec(f, action=d.get("recommendation") or d.get("title"), reason=d.get("detail") or d.get("title"),
               benefit="Reduzir o gargalo observado. O ganho não foi medido; meça de novo depois.",
               side_effects=f"Possível causa: {d.get('cause')}" if d.get("cause") else "—",
               reversible=True, reversal=None, requires_admin=False, current=d.get("title") or "—", target="Gargalo resolvido",
               priority=int(d.get("priority") or 2), how=HOW_MANUAL)


BUILDERS = {"startup": _startup, "services": _services, "processes": _processes, "cleanup": _cleanup,
            "system": _system, "performance": _performance}


def build(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Recomendações para os achados, ordenadas por prioridade (alta primeiro)."""
    out = []
    for f in findings:
        builder = BUILDERS.get(f["module"])
        r = builder(f) if builder else None
        if r is not None:
            out.append(r)
    return sorted(out, key=lambda r: (r["priority"], r["how"] != HOW_APP, r["module"]))
