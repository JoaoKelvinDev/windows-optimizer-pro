"""Teste de fumaça da janela real (executado em subprocesso por test_desktop.py).

Abre o aplicativo de produção (ui/dist), espera o dashboard renderizar com dados reais
do motor, inspeciona a ponte pelo lado JavaScript, grava o resultado em JSON e fecha.
Uso: python gui_smoke.py <arquivo_saida.json>
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time

from wop_engine.core.logging_setup import setup_logging
from wop_engine.desktop import app

PROBE = r"""
Promise.race([
new Promise((resolve) => setTimeout(() => resolve(JSON.stringify({ fatal: "sonda parada há 280 s na etapa: " + (window.__wopStep || "início") })), 280000)),
(async () => { try {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  for (let i = 0; i < 100 && !(window.pywebview && window.pywebview.api); i++) await wait(100);
  const api = window.pywebview.api;
  const keys = Object.keys(api).filter((k) => typeof api[k] === "function").sort();
  const bad = await api.call("os.system", { cmd: "dir" });
  const badParams = await api.call("system.ping", { echo: 1 });
  for (let i = 0; i < 150 && !document.body.textContent.includes("Processador"); i++) await wait(100);
  // espera ao menos 2 leituras ao vivo (intervalo padrão de 2 s) para haver uma linha no gráfico
  for (let i = 0; i < 100 && document.querySelectorAll('figure path[fill="none"]').length < 2; i++) await wait(100);
  const dash = {
    liveText: document.body.textContent.includes("Ao vivo"),
    chartLines: document.querySelectorAll('figure path[fill="none"]').length,
    keys,
    title: document.title,
    h1: document.querySelector("h1") && document.querySelector("h1").textContent,
    navCount: document.querySelectorAll("nav li").length,
    hasCpuCard: document.body.textContent.includes("Processador"),
    hasError: !!document.querySelector('[role="alert"]'),
    badCode: bad.error && bad.error.code,
    badParamsCode: badParams.error && badParams.error.code,
    text: document.body.innerText.slice(0, 4000),
  };
  window.__wopStep = "Tela de Processos (2B): dados reais, pai";
  // Tela de Processos (2B): dados reais, painel de detalhes e nenhum botão de encerrar.
  const navBtn = [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Processos");
  navBtn.click();
  for (let i = 0; i < 150 && document.querySelectorAll("tbody tr").length < 5; i++) await wait(100);
  const rows = document.querySelectorAll("tbody tr");
  const t0 = performance.now();
  for (let i = 0; i < 60 && performance.now() - t0 < 3500; i++) await wait(100);
  // a lista se atualiza a cada 3 s: procura a linha de novo e repete o clique se o painel não abrir
  for (let attempt = 0; attempt < 3 && !document.querySelector("aside"); attempt++) {
    const sysRow = [...document.querySelectorAll("tbody tr")].find((r) => r.querySelector("td") && r.querySelector("td").textContent.startsWith("System")) || document.querySelector("tbody tr");
    if (sysRow) sysRow.click();
    for (let i = 0; i < 20 && !document.querySelector("aside"); i++) await wait(100);
  }
  const aside = document.querySelector("aside");
  const allButtons = [...document.querySelectorAll("main button")].map((b) => b.textContent + " " + (b.getAttribute("aria-label") || ""));
  const proc = {
    procH1: document.querySelector("h1") && document.querySelector("h1").textContent,
    procRows: document.querySelectorAll("tbody tr").length,
    procHasSystem: [...document.querySelectorAll("tbody tr td:first-child")].some((td) => td.textContent.startsWith("System")),
    procPanel: !!aside && aside.textContent.includes("Por que esta classificação"),
    procKillButtons: allButtons.filter((t) => /encerrar|finalizar|matar/i.test(t)).length,
    procLocked: !!aside && /essencial ou protegido/.test(aside.textContent),
    procError: !!document.querySelector('[role="alert"]'),
    procText: document.body.textContent.slice(0, 3000),
  };
  window.__wopStep = "4E: um aplicativo do usuário mostra 'Enc";
  // 4E: um aplicativo do usuário mostra "Encerrar à força" (nada é executado: o botão não é clicado)
  // (python.exe é o próprio aplicativo neste teste, e o próprio aplicativo fica bloqueado)
  const userProcRow = [...document.querySelectorAll("tbody tr")].find((r) => r.textContent.includes("Aplicativo do usuário") && !/^pythonw?\.exe/i.test(r.textContent));
  if (userProcRow) userProcRow.click();
  await wait(300);
  const userProcAside = document.querySelector("aside");
  proc.procAppActions = !userProcRow || (!!userProcAside && [...userProcAside.querySelectorAll("button")].some((b) => b.textContent.trim() === "Encerrar à força…"));
  window.__wopStep = "Tela de Aplicativos instalados (2C): dad";
  // Tela de Aplicativos instalados (2C): dados reais e painel; 4F-1: um botão "Desinstalar" no painel (não é clicado).
  [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Aplicativos instalados").click();
  const h1Is = (t) => document.querySelector("h1") && document.querySelector("h1").textContent === t;
  for (let i = 0; i < 50 && !h1Is("Aplicativos instalados"); i++) await wait(100);
  for (let i = 0; i < 300 && document.querySelectorAll("tbody tr").length < 5; i++) await wait(100);
  const appRows = [...document.querySelectorAll("tbody tr")];
  const gitRow = appRows.find((r) => r.textContent.startsWith("Git")) || appRows[0];
  if (gitRow) gitRow.click();
  for (let i = 0; i < 30 && !document.querySelector("aside"); i++) await wait(100);
  const appAside = document.querySelector("aside");
  const appButtons = [...document.querySelectorAll("main button")].map((b) => b.textContent + " " + (b.getAttribute("aria-label") || ""));
  const apps = {
    appsH1: document.querySelector("h1") && document.querySelector("h1").textContent,
    appsRows: appRows.length,
    appsPanel: !!appAside && appAside.textContent.includes("Forma oficial de desinstalar"),
    appsUninstallButtons: appButtons.filter((t) => /^\s*(desinstalar|remover)/i.test(t)).length,
    appsSettingsButton: appButtons.some((t) => t.includes("Abrir Configurações")),
    appsError: !!document.querySelector('[role="alert"]'),
    appsText: document.body.textContent.slice(0, 3000),
  };
  window.__wopStep = "Tela de Inicialização (2D): dados reais,";
  // Tela de Inicialização (2D): dados reais, painel e nenhum botão de desativar.
  [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Inicialização").click();
  for (let i = 0; i < 50 && !h1Is("Inicialização"); i++) await wait(100);
  for (let i = 0; i < 300 && document.querySelectorAll("tbody tr").length < 1; i++) await wait(100);
  const stRows = [...document.querySelectorAll("tbody tr")];
  if (stRows[0]) stRows[0].click();
  for (let i = 0; i < 30 && !document.querySelector("aside"); i++) await wait(100);
  const stAside = document.querySelector("aside");
  const stButtons = [...document.querySelectorAll("main button")].map((b) => b.textContent + " " + (b.getAttribute("aria-label") || ""));
  window.__wopStep = "4C: marca um item, abre a revisão e FECH";
  // 4C: marca um item, abre a revisão e FECHA sem executar; os estados não podem mudar.
  const stState = async () => {
    const r = await api.call("startup.list", {});
    return r.ok ? JSON.stringify(r.result.items.map((i) => [i.id, i.status.state, i.status.since])) : null;
  };
  const stBefore = await stState();
  const stBoxes = [...document.querySelectorAll('tbody input[type="checkbox"]')];
  let stDialogItems = null, stDialogClosed = null;
  if (stBoxes.length) {
    stBoxes[0].click();
    await wait(200);
    const rev = [...document.querySelectorAll("main button")].find((b) => b.textContent.trim() === "Revisar alterações");
    if (rev) {
      rev.click();
      for (let i = 0; i < 100 && !document.querySelector('[role="dialog"]'); i++) await wait(100);
      const dlg = document.querySelector('[role="dialog"]');
      stDialogItems = dlg ? dlg.querySelectorAll("li").length : null;
      const close = dlg && dlg.querySelector('button[aria-label="Fechar sem executar"]');
      if (close) close.click();
      for (let i = 0; i < 50 && document.querySelector('[role="dialog"]'); i++) await wait(100);
      stDialogClosed = !document.querySelector('[role="dialog"]');
    }
    stBoxes[0].click();
  }
  const stAfter = await stState();
  const st = {
    stBoxes: stBoxes.length,
    stDialogItems,
    stDialogClosed,
    stUnchanged: stBefore !== null && stBefore === stAfter,
    stH1: document.querySelector("h1") && document.querySelector("h1").textContent,
    stRows: stRows.length,
    stPanel: !!stAside && stAside.textContent.includes("Risco de desativar"),
    stChangeButtons: stButtons.filter((t) => /^\s*(desativar|ativar|remover|excluir)/i.test(t)).length,
    stError: !!document.querySelector('[role="alert"]'),
    stText: document.body.textContent.slice(0, 3000),
  };
  window.__wopStep = "Tela de Serviços (2E): dados reais, pain";
  // Tela de Serviços (2E): dados reais, painel com dependências e nenhum botão de alterar.
  [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Serviços do Windows").click();
  for (let i = 0; i < 50 && !h1Is("Serviços do Windows"); i++) await wait(100);
  for (let i = 0; i < 300 && document.querySelectorAll("tbody tr").length < 20; i++) await wait(100);
  const svRows = [...document.querySelectorAll("tbody tr")];
  const rpcRow = svRows.find((r) => r.textContent.includes("RpcSs")) || svRows[0];
  if (rpcRow) rpcRow.click();
  for (let i = 0; i < 30 && !document.querySelector("aside"); i++) await wait(100);
  const svAside = document.querySelector("aside");
  const svButtons = [...document.querySelectorAll("main button")].map((b) => b.textContent + " " + (b.getAttribute("aria-label") || ""));
  const sv = {
    svH1: document.querySelector("h1") && document.querySelector("h1").textContent,
    svRows: svRows.length,
    svRpcEssential: !!rpcRow && rpcRow.textContent.includes("Essencial"),
    svPanel: !!svAside && svAside.textContent.includes("Serviços que dependem dele"),
    svChangeButtons: svButtons.filter((t) => /^\s*(iniciar|parar|interromper|desativar|ativar|alterar|reiniciar)/i.test(t)).length,
    svLocked: !!svAside && /Essencial do Windows/.test((svAside.querySelector('[aria-label="Alterar serviço"]') || {}).textContent || ""),
    svError: !!document.querySelector('[role="alert"]'),
    svText: document.body.textContent.slice(0, 3000),
  };
  window.__wopStep = "4D-1: um serviço de terceiros mostra os ";
  // 4D-1: um serviço de terceiros mostra os controles (nada é executado aqui)
  const thirdRow = [...document.querySelectorAll("tbody tr")].find((r) => r.textContent.includes("De terceiros"));
  if (thirdRow) thirdRow.click();
  await wait(300);
  const thirdAside = document.querySelector("aside");
  sv.svThirdControls = !thirdRow || (!!thirdAside && (!!thirdAside.querySelector('select[aria-label="Novo tipo de inicialização"]')
    || /por usuário|não permitiu|mudando de estado/.test(thirdAside.textContent)));
  window.__wopStep = "Tela de Drivers (D-1)";
  // Tela de Drivers (D-1): dados reais; só avisa (nenhum botão de instalar) e recusa destino desconhecido.
  [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Drivers").click();
  for (let i = 0; i < 50 && !h1Is("Drivers"); i++) await wait(100);
  for (let i = 0; i < 200 && !document.querySelector('[aria-label="Resumo"]') && !document.querySelector('[role="alert"]'); i++) await wait(100);
  const drBad = await window.pywebview.api.call("drivers.open", { target: "https://exemplo.com" });
  const drText1 = document.querySelector("main").textContent;
  [...document.querySelectorAll('[role="tab"]')].find((b) => b.textContent.trim() === "Desatualizados").click();
  for (let i = 0; i < 50 && !/Usa a internet/.test(document.querySelector("main").textContent); i++) await wait(100);
  const drCheck = await window.pywebview.api.call("drivers.check_status", {});
  const drUpdatesText = document.querySelector("main").textContent;
  [...document.querySelectorAll('[role="tab"]')].find((b) => b.textContent.trim() === "Componentes de programas").click();
  for (let i = 0; i < 100 && !/Instalados \([0-9]+\)/.test(document.querySelector("main").textContent); i++) await wait(100);
  const dr = {
    drRuntimesTab: /Instalados \([0-9]+\)/.test(document.querySelector("main").textContent),
    drUpdatesTab: /Usa a internet/.test(drUpdatesText),
    drCheckState: drCheck.ok ? drCheck.result.state : "erro",
    drH1: document.querySelector("h1") && document.querySelector("h1").textContent,
    drChecked: /[0-9]+ dispositivos verificados/.test(drText1),
    drInstallButtons: [...document.querySelectorAll("main button")].filter((b) => /instalar|baixar/i.test(b.textContent)).length,
    drBadTarget: drBad.error && drBad.error.code,
    drError: !!document.querySelector('[role="alert"]'),
    drText: document.body.textContent.slice(0, 3000),
  };
  window.__wopStep = "Tela de Armazenamento (2F): unidades rea";
  // Tela de Armazenamento (2F): unidades reais; a análise completa do disco leva minutos, então a
  // varredura é testada pela ponte real numa pasta pequena (__SCAN_ROOT__).
  [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Armazenamento").click();
  for (let i = 0; i < 50 && !h1Is("Armazenamento"); i++) await wait(100);
  for (let i = 0; i < 100 && !document.querySelector('section[aria-label="Unidades"] button'); i++) await wait(100);
  for (let i = 0; i < 100 && ![...document.querySelectorAll("main button")].some((b) => /Analisar/.test(b.textContent)); i++) await wait(100);
  const stoVolumes = document.querySelectorAll('section[aria-label="Unidades"] button').length;
  const stoAnalyzeButton = [...document.querySelectorAll("main button")].some((b) => /Analisar (unidade|de novo)/.test(b.textContent));
  const stoDeleteButtons = [...document.querySelectorAll("main button")].filter((b) => /excluir|apagar|remover|mover|limpar/i.test(b.textContent)).length;
  const root = __SCAN_ROOT__;
  await api.call("storage.scan_start", { root });
  let status = { state: "running" };
  for (let i = 0; i < 300 && status.state === "running"; i++) { await wait(100); status = (await api.call("storage.scan_status", { root })).result; }
  const folderResp = await api.call("storage.folder", { root, path: root });
  const revealBad = await api.call("storage.reveal", { path: "C:\\Windows\\System32\\cmd.exe" });
  return JSON.stringify({
    ...dash,
    ...proc,
    ...apps,
    ...st,
    ...sv, ...dr,
    stoH1: document.querySelector("h1") && document.querySelector("h1").textContent,
    stoVolumes,
    stoAnalyzeButton,
    stoDeleteButtons,
    stoError: !!document.querySelector('[role="alert"]'),
    stoText: document.body.textContent.slice(0, 2000),
    stoScanState: status.state,
    stoScanFiles: status.files,
    stoFolderItems: folderResp.ok ? folderResp.result.items.length : -1,
    stoRevealBadCode: revealBad.error && revealBad.error.code,
    ...(await analysisProbe()),
    ...(await cleanupProbe()),
    ...(await perfProbe()),
    ...(await reportsProbe()),
    ...(await optimizeProbe()),
    ...(await historyProbe()),
  });

  // Histórico (5A): nenhuma sonda executou planos, então a lista vem vazia; filtros e a consulta direta respondem.
  async function historyProbe() {
    window.__wopStep = "historyProbe";
    [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Histórico").click();
    for (let i = 0; i < 50 && !h1Is("Histórico"); i++) await wait(100);
    for (let i = 0; i < 100 && !/registradas|Nenhuma alteração/.test(document.body.textContent); i++) await wait(100);
    const svc = [...document.querySelectorAll('[aria-label="Filtrar por módulo"] button')].find((b) => b.textContent.trim() === "Serviços");
    if (svc) svc.click();
    await wait(400);
    const direct = await api.call("history.list", { filters: { module: "services" } });
    return {
      hiH1: document.querySelector("h1") && document.querySelector("h1").textContent,
      hiText: document.body.textContent.slice(0, 1500),
      hiModuleChips: document.querySelectorAll('[aria-label="Filtrar por módulo"] button').length,
      hiError: !!document.querySelector('[role="alert"]'),
      hiTotal: direct.ok ? direct.result.total : null,
    };
  }

  // Otimização inteligente (4F-2): recomendações da análise que acabou de rodar; abre a revisão e FECHA sem executar.
  async function optimizeProbe() {
    window.__wopStep = "optimizeProbe";
    [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Otimização inteligente").click();
    for (let i = 0; i < 50 && !h1Is("Otimização inteligente"); i++) await wait(100);
    for (let i = 0; i < 300 && !document.querySelector('[role="tablist"]') && !/Faça uma análise completa/.test(document.body.textContent); i++) await wait(100);
    const tabs = [...document.querySelectorAll('[role="tab"]')].map((t) => t.textContent.replace(/\d+$/, "").trim());
    const listEl = () => document.querySelector('ul[aria-label="Ações recomendadas"]');
    let boxes = listEl() ? [...listEl().querySelectorAll('input[type="checkbox"]')] : [];
    const checkedAtStart = boxes.filter((b) => b.checked).length;
    if (!boxes.length) {  // nenhuma segura nesta máquina: tenta a Personalizada
      const custom = [...document.querySelectorAll('[role="tab"]')].find((t) => /Personalizada/.test(t.textContent));
      if (custom) { custom.click(); await wait(300); }
      boxes = listEl() ? [...listEl().querySelectorAll('input[type="checkbox"]')] : [];
    }
    let dialogItems = null, dialogClosed = null;
    if (boxes.length) {
      boxes[0].click();
      await wait(200);
      const rev = [...document.querySelectorAll("main button")].find((b) => /^Revisar \d+ ação/.test(b.textContent.trim()));
      if (rev) {
        rev.click();
        for (let i = 0; i < 300 && !document.querySelector('[role="dialog"]') && !document.querySelector('main ul[role="status"]'); i++) await wait(100);
        const dlg = document.querySelector('[role="dialog"]');
        dialogItems = dlg ? dlg.querySelectorAll("li").length : null; // null: nada pôde ser feito agora (aviso na tela)
        const close = dlg && dlg.querySelector('button[aria-label="Fechar sem executar"]');
        if (close) close.click();
        for (let i = 0; i < 50 && document.querySelector('[role="dialog"]'); i++) await wait(100);
        dialogClosed = !document.querySelector('[role="dialog"]');
      }
    }
    return {
      opH1: document.querySelector("h1") && document.querySelector("h1").textContent,
      opTabs: tabs,
      opCheckboxes: boxes.length,
      opCheckedAtStart: checkedAtStart,
      opDialogItems: dialogItems,
      opDialogClosed: dialogClosed,
      opNoAnalysis: /Faça uma análise completa/.test(document.body.textContent),
      opError: !!document.querySelector('[role="alert"]'),
      opText: document.body.textContent.slice(0, 2500),
    };
  }

  window.__wopStep = "Relatórios (3D): relatório da análise qu";
  // Relatórios (3D): relatório da análise que acabou de rodar; depois o Dashboard com o índice.
  async function reportsProbe() {
    window.__wopStep = "reportsProbe";
    [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Relatórios").click();
    for (let i = 0; i < 50 && !h1Is("Relatórios"); i++) await wait(100);
    for (let i = 0; i < 100 && !document.querySelector('article[aria-label="Relatório"] section[aria-label="Recomendações"]'); i++) await wait(100);
    const art = document.querySelector('article[aria-label="Relatório"]');
    const health = art && art.querySelector('section[aria-label="Índice de saúde"]');
    const recs = art && art.querySelector('section[aria-label="Recomendações"]');
    const out = {
      rpH1: document.querySelector("h1") && document.querySelector("h1").textContent,
      rpHealth: health ? health.textContent.slice(0, 1500) : null,
      rpRecs: recs ? recs.querySelectorAll("li dl").length : -1,
      rpRecsText: recs ? recs.textContent.slice(0, 1500) : null,
      rpSaveButton: [...document.querySelectorAll("main button")].some((b) => /Salvar relatório \(HTML\)/.test(b.textContent)),
      rpPdfButton: [...document.querySelectorAll("main button")].some((b) => /Salvar relatório \(PDF\)/.test(b.textContent)),
      rpCompareArea: !!(art && (art.querySelector("select") || /pode ser comparada|outra análise com índice/.test(art.textContent))),
      rpActionButtons: [...document.querySelectorAll("main button")].filter((b) => /^\s*(desativar|remover|limpar|esvaziar|executar|aplicar|otimizar)/i.test(b.textContent)).length,
      rpError: !!document.querySelector('[role="alert"]'),
      rpText: document.body.textContent.slice(0, 2500),
    };
    [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Dashboard").click();
    for (let i = 0; i < 100 && !/Recomendações pendentes: \d/.test((document.querySelector('section[aria-label="Saúde e recomendações"]') || {}).textContent || ""); i++) await wait(100);
    const box = document.querySelector('section[aria-label="Saúde e recomendações"]');
    out.dbHealth = box ? box.textContent.slice(0, 1200) : null;
    return out;
  }

  // Análise completa (3A): iniciada pela própria tela, sem armazenamento; espera o resultado.
  async function analysisProbe() {
    window.__wopStep = "analysisProbe";
    [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Análise completa").click();
    for (let i = 0; i < 50 && !h1Is("Análise completa"); i++) await wait(100);
    let startBtn = null;
    for (let i = 0; i < 50 && !startBtn; i++) {
      startBtn = [...document.querySelectorAll("main button")].find((b) => /Iniciar análise completa/.test(b.textContent));
      if (!startBtn) await wait(100);
    }
    if (startBtn) startBtn.click();
    window.__wopStep = "analysisProbe: aguardando resultado (h1=" + (document.querySelector("h1") || {}).textContent + ")";
    const t0 = performance.now();
    for (let i = 0; i < 1500 && !document.querySelector('section[aria-label="Resultado da análise"]'); i++) await wait(100);
    const result = document.querySelector('section[aria-label="Resultado da análise"]');
    return {
      anH1: document.querySelector("h1") && document.querySelector("h1").textContent,
      anStarted: !!startBtn,
      anSeconds: Math.round((performance.now() - t0) / 1000),
      anResult: !!result,
      anResultText: result ? result.textContent.slice(0, 600) : document.body.textContent.slice(0, 1500),
      anHistory: document.querySelectorAll('section[aria-label="Análises anteriores"] li').length,
      anActionButtons: [...document.querySelectorAll("main button")].filter((b) => /limpar|excluir|encerrar|desativar|desinstalar|corrigir|otimizar/i.test(b.textContent)).length,
    };
  }

  // Desempenho (3C): a análise completa já gravou uma medição de 30 s; a tela mostra o relatório.
  async function perfProbe() {
    window.__wopStep = "perfProbe";
    [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Desempenho").click();
    for (let i = 0; i < 50 && !h1Is("Desempenho"); i++) await wait(100);
    for (let i = 0; i < 100 && !document.querySelector('section[aria-label="Gargalos"]'); i++) await wait(100);
    const summary = document.querySelector('section[aria-label="Resumo da medição"]');
    return {
      pfH1: document.querySelector("h1") && document.querySelector("h1").textContent,
      pfSummary: summary ? summary.textContent : null,
      pfSections: [...document.querySelectorAll("main section[aria-label]")].map((x) => x.getAttribute("aria-label")),
      pfMeasureButton: [...document.querySelectorAll("main button")].some((b) => /Medir agora/.test(b.textContent)),
      pfActionButtons: [...document.querySelectorAll("main button")].filter((b) => /otimizar|corrigir|encerrar|desativar|alterar/i.test(b.textContent)).length,
      pfError: !!document.querySelector('[role="alert"]'),
      pfText: document.body.textContent.slice(0, 2500),
    };
  }

  window.__wopStep = "Limpeza (3B): a análise completa já grav";
  // Limpeza (3B): a análise completa já gravou um resultado; a tela mostra e reanalisa sob pedido.
  async function cleanupProbe() {
    window.__wopStep = "cleanupProbe";
    [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Limpeza inteligente").click();
    for (let i = 0; i < 50 && !h1Is("Limpeza inteligente"); i++) await wait(100);
    for (let i = 0; i < 100 && !document.querySelector('section[aria-label="Resumo"]'); i++) await wait(100);
    const hadSaved = !!document.querySelector('section[aria-label="Resumo"]');
    const again = [...document.querySelectorAll("main button")].find((b) => /Analisar (de novo|agora)/.test(b.textContent));
    if (again) again.click();
    for (let i = 0; i < 20 && !document.querySelector('section[aria-label="Análise em andamento"]'); i++) await wait(50);
    for (let i = 0; i < 1200 && document.querySelector('section[aria-label="Análise em andamento"]'); i++) await wait(100);
    for (let i = 0; i < 50 && !document.querySelector('section[aria-label="Resumo"]'); i++) await wait(100);
    const resumo = document.querySelector('section[aria-label="Resumo"]');
    const revealBad = await api.call("cleanup.reveal", { path: "C:\\Windows\\System32\\cmd.exe" });
    const deleteButtons = [...document.querySelectorAll("main button")].filter((b) => /apagar|excluir|remover|limpar|esvaziar/i.test(b.textContent)).length;
    // 4B: seleciona uma categoria, abre a revisão (lista exata) e FECHA sem executar.
    for (let i = 0; i < 50 && !document.querySelector('section[aria-label="Quarentena"]'); i++) await wait(100);
    const quarantine = document.querySelector('section[aria-label="Quarentena"]');
    const boxes = [...document.querySelectorAll('main input[type="checkbox"]')];
    let dialogItems = null, dialogClosed = null;
    if (boxes.length) {
      boxes[0].click();
      await wait(200);
      const rev = [...document.querySelectorAll("main button")].find((b) => b.textContent.trim() === "Revisar limpeza");
      if (rev) {
        rev.click();
        for (let i = 0; i < 100 && !document.querySelector('[role="dialog"]'); i++) await wait(100);
        const dlg = document.querySelector('[role="dialog"]');
        dialogItems = dlg ? dlg.querySelectorAll("li").length : null; // null: "nada a limpar agora"
        const close = dlg && dlg.querySelector('button[aria-label="Fechar sem executar"]');
        if (close) close.click();
        for (let i = 0; i < 50 && document.querySelector('[role="dialog"]'); i++) await wait(100);
        dialogClosed = !document.querySelector('[role="dialog"]');
      }
      boxes[0].click();
    }
    const q = await api.call("quarantine.summary", {});
    return {
      clCheckboxes: boxes.length,
      clQuarantine: quarantine ? quarantine.textContent.slice(0, 300) : null,
      clDialogItems: dialogItems,
      clDialogClosed: dialogClosed,
      clQuarantineFiles: q.ok ? q.result.files : null,
      clH1: document.querySelector("h1") && document.querySelector("h1").textContent,
      clHadSaved: hadSaved,
      clRescanned: !!again,
      clResumo: resumo ? resumo.textContent : null,
      clSections: [...document.querySelectorAll("main section[aria-label]")].map((x) => x.getAttribute("aria-label")),
      clDeleteButtons: deleteButtons,
      clError: !!document.querySelector('[role="alert"]'),
      clText: document.body.textContent.slice(0, 2000),
      clRevealBadCode: revealBad.error && revealBad.error.code,
    };
  }
} catch (e) { return JSON.stringify({ fatal: "erro na sonda JavaScript: " + e + " " + (e && e.stack || "") }); }
})()])
"""
# Compatibilidade de tela (5C): com a janela no tamanho mínimo, abre cada tela e mede se algo passa da largura
# (rolagem horizontal da página). O Python roda a sonda duas vezes: zoom 100% e zoom real de 125% do WebView2
# (o mesmo do Ctrl+roda, que muda os pontos de quebra do CSS; `body.style.zoom` não muda e dava falso positivo).
LAYOUT_PROBE = r"""
(async () => { try {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const names = [...document.querySelectorAll('nav[aria-label="Módulos"] li button')].map((b) => b.textContent.trim());
  const out = [];
  for (const name of names) {
    [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === name).click();
    for (let i = 0; i < 30 && !((document.querySelector("main h1") || {}).textContent || "").length; i++) await wait(100);
    await wait(1200);
    const main = document.querySelector("main");
    const overflow = Math.max(main.scrollWidth - main.clientWidth, document.documentElement.scrollWidth - document.documentElement.clientWidth);
    // quem passa da borda: os elementos mais internos cuja borda direita sai da área visível
    let culprits = [];
    if (overflow > 1) {
      const right = main.getBoundingClientRect().left + main.clientWidth;
      const out_ = [...main.querySelectorAll("*")].filter((el) => el.getBoundingClientRect().right > right + 1);
      culprits = out_.filter((el) => !out_.some((o) => o !== el && el.contains(o))).slice(0, 6)
        .map((el) => `${el.tagName.toLowerCase()}.${String(el.className).slice(0, 80)} «${(el.textContent || "").trim().slice(0, 40)}» w=${Math.round(el.getBoundingClientRect().width)}`);
    }
    out.push({ name, h1: (document.querySelector("main h1") || {}).textContent || null, overflow, culprits });
  }
  [...document.querySelectorAll("nav button")].find((b) => b.textContent.trim() === "Configurações").click();
  await wait(1500);
  return JSON.stringify({ width: window.innerWidth, height: window.innerHeight, pages: out,
                          settingsH1: (document.querySelector("main h1") || {}).textContent,
                          settingsRegions: [...document.querySelectorAll("main section")].map((x) => x.getAttribute("aria-label")),
                          settingsError: !!document.querySelector('[role="alert"]'), settingsText: document.body.textContent.slice(0, 1500) });
} catch (e) { return JSON.stringify({ fatal: "sonda de layout: " + e }); } })()
"""


def set_zoom(window, factor: float) -> None:
    """Zoom real do WebView2 (ZoomFactor), na thread da janela."""
    from System import Func, Type  # pythonnet, já carregado pelo pywebview

    form = window.native

    def _apply():
        form.webview.ZoomFactor = factor
        return None

    form.Invoke(Func[Type](_apply))


def run_layout(window) -> dict:
    def once() -> dict:
        # a janela pode ter mudado de tamanho (ex.: maximizada) desde a última medição: volta ao mínimo sempre
        window.restore()
        window.resize(*app.MIN_SIZE)  # o mínimo da janela (min_size)
        time.sleep(1.5)
        box: list = []
        done = threading.Event()
        window.evaluate_js(LAYOUT_PROBE, lambda value: (box.append(value), done.set()))
        if done.wait(120) and isinstance(box[0], str):
            return json.loads(box[0])
        return {"fatal": "sonda de layout não respondeu em 120 s"}

    normal = once()
    if "fatal" in normal:
        return normal
    set_zoom(window, 1.25)
    time.sleep(1)
    try:
        zoomed = once()
    finally:
        set_zoom(window, 1.0)
    if "fatal" in zoomed:
        return zoomed
    pages = normal.pop("pages")
    return {**normal, "normal": pages, "zoomed": zoomed["pages"], "zoomedWidth": zoomed["width"]}


SCAN_ROOT = os.path.dirname(os.path.abspath(app.__file__))  # pasta pequena e sempre presente
PROBE = PROBE.replace("__SCAN_ROOT__", json.dumps(SCAN_ROOT))


def probe(window, out_path: str) -> None:
    result: dict = {}
    try:
        if not window.events.loaded.wait(30):
            result = {"fatal": "janela não carregou em 30 s"}
        else:
            # Para Promises, o pywebview entrega o valor resolvido ao callback.
            # O Windows pode abrir a janela de teste MINIMIZADA (proteção contra roubo de foco quando outra
            # janela está em primeiro plano); minimizada, o WebView2 congela a página. Restaura uma vez.
            time.sleep(1)
            window.restore()
            time.sleep(1)
            done = threading.Event()
            box: list = []
            window.evaluate_js(PROBE, lambda value: (box.append(value), done.set()))
            if not done.wait(300):
                step: list = []
                got = threading.Event()
                # o callback do evaluate_js só é chamado para Promises
                window.evaluate_js("Promise.resolve(window.__wopStep || 'início')", lambda v: (step.append(v), got.set()))
                got.wait(5)
                result = {"fatal": f"a sonda JavaScript não respondeu em 300 s (última etapa: {step[0] if step else '?'})"}
            else:
                raw = box[0]
                result = json.loads(raw) if isinstance(raw, str) else {"fatal": f"retorno inesperado: {raw!r}"}
                if "fatal" not in result:
                    result["layout"] = run_layout(window)
    except Exception as exc:  # o teste precisa do motivo, não de um travamento
        result = {"fatal": f"{type(exc).__name__}: {exc}"}
    finally:
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
        time.sleep(0.5)
        window.destroy()


if __name__ == "__main__":
    setup_logging()
    app.run(on_start=lambda w: probe(w, sys.argv[1]))
