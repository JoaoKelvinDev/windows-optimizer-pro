# WINDOWS OPTIMIZER PRO — Arquitetura (Etapa 0)

> Documento de referência técnica. Deriva de `WINDOWS_OPTIMIZER_PRO_especificacao.md` (seção 17, "Metodologia").
> Status: **Etapa 0 — aprovada para escrita em 01/12/2026**. Toda alteração estrutural deve atualizar este documento.

---

## 1. Análise dos requisitos (resumo)

O produto é um **diagnosticador local** com um **executor separado e travado**. A espinha dorsal não é a limpeza, e sim a garantia de que:

1. A análise é **somente leitura** (testável: snapshot antes/depois).
2. A execução só acontece com um **plano confirmado duas vezes**, cujo conteúdo é imutável e cujos alvos são **revalidados** imediatamente antes de agir.
3. Toda alteração tem **registro** (journal) e, quando possível, **backup/reversão**.
4. Tudo funciona **offline**; nada sai da máquina por padrão.

Consequência de projeto: o motor tem dois "mundos" separados no código — `collectors/analyzers/recommender` (leitura) e `executor/journal` (escrita). O mundo de leitura **não importa** o mundo de escrita (verificado por teste de importação).

## 2. Riscos e limitações técnicas do Windows

| Tema | Limitação | Tratamento |
|---|---|---|
| Privilégios | Serviços, inicialização global (HKLM), `C:\Windows\Temp`, tarefas agendadas do sistema exigem admin | App roda **sem admin**; operações que exigem admin abrem um *worker* elevado (UAC) só para aquele plano |
| Reutilização de PID | Um PID pode pertencer a outro processo entre análise e execução | Identidade = PID + `create_time` + caminho do executável; divergiu → cancela |
| Arquivos em uso | Temp/cache bloqueados por processos | Ignorar e reportar como "em uso"; nunca forçar |
| Processos protegidos (PPL) | Leitura de caminho/assinatura negada | Mostrar "não disponível"; classificar como protegido/desconhecido |
| Temperaturas | WMI `MSAcpi_ThermalZoneTemperature` é pouco confiável e exige admin | Mostrar só se houver leitura válida; caso contrário "não disponível" |
| Tipo de disco | `MSFT_PhysicalDisk.MediaType` pode vir "Unspecified" | Exibir "não identificável" |
| Startup Approved | Desativação nativa do Windows usa `...\Explorer\StartupApproved\Run` (binário) | Usar esse mecanismo (reversível, igual ao Gerenciador de Tarefas) em vez de apagar a chave `Run` |
| Apps Store (AppX) | Desinstalação via `Remove-AppxPackage` | Apenas abrir o fluxo oficial (Configurações) ou usar o método suportado, com dupla confirmação |
| Serviços protegidos | Alguns serviços negam mudança mesmo com admin (Defender, etc.) | Lista de bloqueio + tratar `ACCESS_DENIED` como falha explícita |
| Pontos de restauração | Podem estar desativados | Backup próprio por operação; ponto de restauração é opcional e extra |
| Antivírus | Executáveis PyInstaller podem gerar falso positivo | Build sem UPX, metadados de versão, documentar; assinatura de código fica fora do escopo inicial |

## 3. Arquitetura

```
┌──────────────────────── Processo único: wop.exe (sem admin) ────────────────────────┐
│  Janela pywebview (WebView2 do sistema)                                              │
│  React + TS + Vite + Tailwind ──window.pywebview.api.call(method, params)──┐         │
│                     ◄── eventos (progresso, métricas) via evaluate_js ─────┤         │
│                                                                            ▼         │
│  bridge (api pública mínima: call/cancel) ─► rpc (registro de métodos, validação)    │
│    rpc ─► collectors (leitura) ─► analyzers ─► recommender                           │
│       └─► authorization (planos, confirmação, token) ─► executor ─► journal          │
│                                                            │                         │
│                                      precisa admin? ──────►│ worker elevado (UAC)    │
│                                                            │ wop.exe --elevated-worker│
│ core: config, paths, logging, db (SQLite), errors          │ revalida e executa      │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

### 3.1 Comunicação
- A janela é aberta pelo próprio Python com **pywebview** usando o **WebView2** já presente no Windows 10/11. Não há servidor HTTP nem porta TCP: a UI é carregada de arquivos locais e fala com o Python pela ponte JS↔Python do pywebview → sem superfície de rede, funciona offline.
- A ponte expõe **um único objeto** com **um único método público**: `call(method, params)` (verificado por teste, inclusive pelo lado JavaScript na janela real). `call` despacha para o registro de métodos do `rpc`, que valida nome e parâmetros (formato JSON-RPC 2.0 internamente). Nenhum outro atributo Python é acessível pela UI.
- O pywebview executa cada chamada da UI numa thread própria: a janela não trava enquanto o motor trabalha.
- Previsto para quando houver varreduras longas (Fases 2–3): método `cancel(job_id)`, progresso e métricas em tempo real enviados à UI via `window.evaluate_js` disparando `CustomEvent`s. Não implementado na Fase 1 para não haver função sem uso.
- Em desenvolvimento, a UI roda no Vite (`npm run dev`) e o pywebview aponta para `http://localhost:5173` (apenas no modo dev); em produção, carrega o build estático empacotado.

### 3.2 Elevação
- O app roda com o usuário comum.
- Quando um plano confirmado contém itens que exigem admin, o motor executa primeiro os itens comuns e depois inicia `wop.exe --elevated-worker plan <id> <código> --data-dir <pasta>` via `ShellExecuteEx runas` (sem janela). Em desenvolvimento: `pythonw -m wop_engine ...`.
- **Decisão da Etapa 4D-1 (substitui o arquivo assinado com HMAC):** o plano **não sai do banco**. O código na linha de comando é aleatório (64 hex), de uso único e vale 10 min; no banco (`elevation_tokens`, migração 0009) fica só o seu hash, amarrado ao tipo (`plan`/`revert`) e ao id. Não há chave secreta para guardar e nenhum arquivo intermediário que possa ser trocado.
- O worker confere que está elevado, consome o código (invalida), confere que o plano está `executing` e que o conteúdo gravado bate com o hash autorizado, e executa **apenas** os itens de administrador ainda não executados, com o mesmo `ItemRunner` do app (revalidação, backup antes, journal). Grava o resumo e encerra. Não fica residente e só conhece os tipos de operação que existem no código.
- UAC recusado (erro 1223) → os itens de admin ficam `skipped_blocked` ("permissão negada"); o resto do plano não é afetado. Cancelar marca `cancel_requested` no banco; o worker confere entre um item e outro.
- Reverter uma operação que exigiu admin abre um worker `revert <operation_id>` do mesmo jeito. Se o próprio app já roda como administrador, tudo roda no processo do app.

## 4. Tecnologias escolhidas e justificativa

| Camada | Escolha | Por quê |
|---|---|---|
| Motor | Python 3.13 + `psutil` + `pywin32` (WMI/COM, Registro, SCM) + PowerShell pontual | Melhor cobertura das APIs de diagnóstico do Windows com menos código; `psutil` é leve e robusto |
| Interface | React 18 + TypeScript + Vite + Tailwind CSS | Pedido na spec; ecossistema de gráficos/tabelas maduro |
| Gráficos | Recharts (ou uPlot para tempo real, se Recharts pesar) | Leve, declarativo |
| Desktop | **pywebview** (backend EdgeChromium/WebView2) | Ver 4.1 |
| Banco | SQLite (módulo `sqlite3` da stdlib) com migrações versionadas | Local, sem servidor |
| PDF | `reportlab` | Puro Python, offline |
| Empacotamento | PyInstaller (`--onedir`, UI estática embutida) + instalador Inno Setup | Usuário final não precisa de Python nem Node |
| Testes | `pytest` (motor), `vitest` (UI), checklist manual em Windows 10 e 11 | |

### 4.1 Tauri × Electron × pywebview

| Critério | Tauri 2 | Electron | pywebview |
|---|---|---|---|
| Integração Windows | Rust + sidecar Python | Node + sidecar Python | Python direto (mesmo processo do motor) |
| RAM/CPU | ~30–60 MB (WebView2) | ~150 MB+ (Chromium embutido) | ~30–60 MB (WebView2) |
| Segurança | Capabilities; sem Node no renderer | Hardening manual | Sem Node no renderer; ponte expõe só um objeto; sem porta de rede |
| Empacotamento | NSIS ~10 MB + motor | ~100 MB + motor | PyInstaller + Inno Setup |
| Comunicação com motor | Sidecar + relay stdio | `child_process` | Chamada direta via ponte JS↔Python |
| Toolchain de desenvolvimento | Rust + VS Build Tools (~5–6 GB) | Só Node | **Nada além de Python e Node, já instalados** |
| Maturidade | Alta | Muito alta | Média (projeto ativo, menos usado) |

**Decisão: pywebview** (aprovada pelo usuário em 01/12/2026, substituindo a escolha inicial de Tauri 2). Justificativa: mesmo consumo do Tauri (ambos usam WebView2), arquitetura mais simples (um processo, sem relay), nenhuma toolchain extra. Risco aceito: menor maturidade — mitigado mantendo a UI desacoplada (`lib/rpc.ts` é a única camada que conhece a ponte), o que permite migrar para Tauri depois sem reescrever telas nem motor.

## 5. Organização de pastas

```
WINDOWS OPTIMIZER PRO/
├─ WINDOWS_OPTIMIZER_PRO_especificacao.md
├─ ARCHITECTURE.md
├─ docs/                      metodologia de saúde, limitações, guia de uso, checklist manual
├─ engine/                    motor Python
│  ├─ pyproject.toml
│  ├─ wop_engine/
│  │  ├─ __main__.py          entrada: abre a janela, --headless (testes/CLI) ou --elevated-worker
│  │  ├─ desktop/             janela pywebview, ponte JS↔Python, envio de eventos
│  │  ├─ rpc/                 registro de métodos, validação de parâmetros, despacho
│  │  ├─ core/                config, paths, logging, errors, db + migrations/
│  │  ├─ collectors/          SOMENTE LEITURA: system, hardware, processes, apps,
│  │  │                       startup, services, storage, cleanup_scan, events, power
│  │  ├─ knowledge/           bases curadas e versionadas (JSON): processos protegidos,
│  │  │                       catálogo de serviços, regras de limpeza
│  │  ├─ analyzers/           classificação, risco, gargalos, índice de saúde
│  │  ├─ recommender/         gera recomendações com evidência, risco, confiança
│  │  ├─ authorization/       fingerprint de alvos, planos, confirmação, tokens
│  │  ├─ executor/            um executor por tipo de operação (cleanup, startup,
│  │  │                       services, processes, uninstall, power)
│  │  ├─ journal/             registro de operações, backup, quarentena, reversão
│  │  ├─ reports/             relatórios e exportação PDF
│  │  └─ ai/                  apenas interface (desativada); sem acesso ao executor
│  └─ tests/
└─ ui/                        React + Vite (build estático embutido no executável)
   └─ src/                    pages/ (14 telas da sidebar), components/, lib/rpc.ts
```

## 6. Módulos e responsabilidades

| Módulo | Responsabilidade | Escreve no sistema? |
|---|---|---|
| `collectors.*` | Coletar dados reais; marcar campos indisponíveis como `null` + motivo | **Não** |
| `knowledge` | Listas curadas (ex.: processos críticos do Windows, serviços essenciais) | Não |
| `analyzers.*` | Classificar (essencial / terceiro / usuário / desconhecido), atribuir risco e confiança | Não |
| `recommender` | Montar recomendações: o quê, por quê, evidência, benefício, risco, efeito colateral, reversibilidade, requisito de admin | Não |
| `authorization` | Construir plano a partir da seleção, congelar fingerprints, emitir token após 2ª confirmação | Só no SQLite |
| `executor.*` | Revalidar cada alvo e executar **somente** itens do plano | **Sim** |
| `journal` | Backup antes, registro depois, quarentena, reversão com verificação de estado atual | Sim (área própria) |
| `reports` | Relatórios, comparação antes/depois, PDF | Só arquivos exportados pelo usuário |
| `ai` | Interface para análise/explicação futura; recebe relatório, devolve texto. Não chama executor | Não |

Regra verificada por teste: nenhum módulo de leitura importa `executor` ou `journal`.

## 7. Banco de dados (SQLite)

Local: `%LOCALAPPDATA%\WindowsOptimizerPro\wop.db`. Migrações numeradas em `core/migrations/NNNN_*.sql`; tabela `schema_version`.

| Tabela | Conteúdo principal |
|---|---|
| `settings` | chave/valor (intervalo de atualização, tema, opção de IA, etc.) |
| `scans` | id, início, fim, status, versão do motor, resumo do sistema (JSON), erros parciais |
| `scan_modules` | scan_id, módulo, status, duração, erro |
| `findings` | scan_id, módulo, tipo de alvo, identificador, dados (JSON), classificação, risco, confiança, evidências (JSON) |
| `recommendations` | finding_id, ação proposta, motivo, benefício, efeito colateral, reversível, exige admin, prioridade |
| `metric_samples` | timestamp, cpu, ram, disco (histórico da sessão; retenção configurável) |
| `plans` | id, criado_em, status (`draft`→`reviewed`→`authorized`→`executing`→`done`/`cancelled`/`partial`), hash do conteúdo, token_hash, expira_em |
| `plan_items` | plan_id, recommendation_id, tipo de operação, alvo, **fingerprint congelado** (JSON), risco, frase de confirmação exigida |
| `operations` | plan_item_id, início, fim, resultado (`success`/`failed`/`skipped_changed`/`skipped_blocked`/`cancelled`), estado antes/depois (JSON), erro, bytes medidos |
| `backups` | operation_id, tipo (registro/serviço/energia/arquivo), conteúdo original (JSON), restaurado_em |
| `quarantine_items` | operation_id, caminho original, caminho na quarentena, tamanho, hash SHA-256, mtime, atributos, restaurado_em |

Quarentena física: `%LOCALAPPDATA%\WindowsOptimizerPro\quarantine\<plan_id>\`.
Logs: `%LOCALAPPDATA%\WindowsOptimizerPro\logs\` (arquivo rotativo, sem dados pessoais além de caminhos necessários).

## 8. Sistema de permissões

- Cada tipo de operação declara `requires_admin` (estático) e o executor ainda verifica o token atual do processo.
- A UI mostra, antes da 2ª confirmação, quais itens exigirão o UAC.
- Itens que exigem admin e itens comuns do mesmo plano são executados separadamente (worker elevado só recebe os seus).
- Itens em listas de bloqueio (`knowledge`) **não podem entrar em plano**: o `authorization` rejeita, mesmo que a UI tente.

## 9. Dupla confirmação (seção 18 da spec)

```
análise ─► findings/recomendações (nada é executado)
   │
   ▼ usuário marca itens (marcar ≠ autorizar)
[1ª confirmação]  plan.create(seleção)       → plano DRAFT, fingerprints congelados,
                                               itens bloqueados rejeitados com motivo
   │
   ▼ tela de revisão final mostra EXATAMENTE plan.get(id)
[2ª confirmação]  plan.authorize(id, hash, frases?) → valida hash exibido == hash do plano,
                                               frases de alto risco, emite token
                                               (uso único, expira em 5 min)
   │
   ▼
plan.execute(id, token) → para cada item: revalida fingerprint
                           ├─ igual → backup → executa → registra
                           └─ diferente/ausente → `skipped_changed`, informa o usuário
```

Garantias:
- "Selecionar todos de baixo risco" é uma operação de **seleção** apenas e filtra no motor (não na UI) para impedir itens moderados/altos/desconhecidos/protegidos.
- O plano é **imutável** após `create`; qualquer mudança gera um novo plano.
- O hash do plano mostrado na tela é enviado na autorização: se a UI exibiu algo diferente do que está no banco, a autorização falha.
- O executor nunca expande a lista (ex.: novos arquivos que surgiram numa pasta temp não entram).
- Na UI, o botão **CONFIRMAR E EXECUTAR** não é o botão padrão (Enter não o aciona) e fica separado de **VOLTAR / CANCELAR**.

### Fingerprints por tipo de alvo
| Alvo | Fingerprint |
|---|---|
| Arquivo | caminho normalizado, tamanho, mtime, atributos; regra de limpeza que o selecionou |
| Processo | PID, `create_time`, caminho do executável, nome |
| Serviço | nome, estado, tipo de inicialização, caminho do binário |
| Inicialização | origem (chave/pasta/tarefa), nome, comando, estado StartupApproved |
| App instalado | chave de desinstalação, nome, versão, `UninstallString` |

## 10. Backup, quarentena e reversão

- **Antes** de cada operação: grava `backups` com o estado original. Se o backup falhar → operação não executa.
- Arquivos: quarentena por padrão (mover preservando metadados + SHA-256). Exclusão permanente só para categorias em que a quarentena não faz sentido (ex.: Lixeira) e isso é dito na revisão final.
- **Reversão** verifica o estado atual: se o alvo foi alterado depois por outra fonte (ex.: serviço com tipo de inicialização diferente do que gravamos como "depois"), a reversão é bloqueada e explicada, para não sobrescrever mudanças posteriores.
- Restaurar da quarentena verifica conflito (arquivo já existe no destino) e pergunta.
- Limpeza da quarentena (expiração) é ela mesma uma operação com dupla confirmação.

## 11. Estratégia de testes

**Motor (pytest)**
- Unitários de classificação, risco e recomendação com entradas de *fixture* (fixtures são dados de teste, nunca usados no app).
- **Teste de somente leitura:** roda a análise completa e compara snapshot de: árvore de um diretório sentinela, chaves `Run`/`StartupApproved` do HKCU, tipos de inicialização de serviços → nada pode mudar.
- **Testes do executor em sandbox real:** diretório temporário criado pelo teste, chave de registro `HKCU\Software\WOPTest`, processo filho criado pelo teste. Verifica: executa só o autorizado, revalidação detecta mudança, PID reutilizado é bloqueado, reversão restaura.
- Testes da autorização: plano sem token, token expirado, token reutilizado, hash divergente, item bloqueado, seleção em massa incluindo item moderado → todos rejeitados.
- Teste de arquitetura: módulos de leitura não importam escrita.

**Interface (vitest + Testing Library)**
- Selecionar/abrir detalhes/fechar janela não chamam `plan.execute`.
- Enter na revisão final não executa.

**Manual**
- Checklist em `docs/CHECKLIST_MANUAL.md` para Windows 10 e Windows 11, com e sem admin.

## 12. Plano de etapas (aprovação a cada subetapa)

| Fase | Subetapa | Entrega |
|---|---|---|
| 0 | 0 | Este documento + git local |
| 1 Fundação | 1A | Motor: venv, esqueleto, registro de métodos RPC, logs, SQLite + migrações, testes |
| | 1B | Coletor de hardware/Windows (seção 3.1) com "não disponível" honesto + testes |
| | 1C | UI React + janela pywebview: sidebar das 13 telas, ponte com o motor, tela de informações do sistema |
| 2 Diagnóstico | 2A–2F | Dashboard em tempo real; Processos; Apps instalados; Inicialização; Serviços; Armazenamento (todos leitura) |
| 3 Recomendações | 3A–3D | Risco/confiança; scan de limpeza; gargalos de desempenho; índice de saúde documentado; relatório de análise |
| 4 Operações | 4A–4F | Autorização + dupla confirmação; journal/backup/quarentena; limpeza; inicialização; serviços; processos; desinstalação via oficial; Otimização inteligente (4F-2: `rpc/methods_optimize.py` liga recomendações a operações e cria um plano único; pode importar só `executor.base` e `executor.cleanup_ops`, nunca runner/journal — verificado por teste) |
| 5 Relatórios | 5A–5C | Histórico, PDF, comparação antes/depois, polimento |
| D Drivers | D-1 a D-3 | Drivers faltando ou com problema; desatualizados pelo Windows Update (só ao clicar); componentes de programas. Só avisa, nunca instala |
| 6 Empacotamento | 6A–6B | 6A: `packaging\build.ps1` → PyInstaller (`wop.spec`, pasta única, sem console, versão no recurso do .exe) + `--self-check` (autoteste sem alterar nada; `pytest -m frozen`). 6B: `packaging\installer.iss` (Inno Setup 6; `build.ps1 -Installer`), Arquivos de Programas com admin, app aberto como usuário comum, desinstalar mantém dados por padrão; docs/INSTALACAO.md |

Nenhuma operação de escrita (Fase 4) começa antes de o modelo de autorização e os testes de somente leitura estarem aprovados.
