# Windows Optimizer Pro

Diagnóstico, limpeza e otimização **segura** do Windows 10/11. Nada é alterado sem seleção
explícita e dupla confirmação.

- Especificação: [`WINDOWS_OPTIMIZER_PRO_especificacao.md`](WINDOWS_OPTIMIZER_PRO_especificacao.md)
- Arquitetura e plano de etapas: [`ARCHITECTURE.md`](ARCHITECTURE.md)
- Limitações conhecidas: [`docs/LIMITACOES.md`](docs/LIMITACOES.md)

## Estado atual

- **Fase 1 (Fundação)** concluída: motor, banco local, logs, inventário de hardware/Windows e janela.
- **Etapa 2A** concluída: dashboard em tempo real (CPU, RAM, disco, processos, espaço livre),
  gráficos da sessão, alertas com evidências e intervalo de atualização configurável.
- **Etapa 2B** concluída: processos em execução (somente leitura) com consumo, caminho,
  assinatura digital, fabricante, serviços hospedados e classificação com evidências e nível de
  confiança; filtros, busca, ordenação e painel de detalhes. Nenhum processo é encerrado.
- **Etapa 2C** concluída: aplicativos instalados (Registro + Microsoft Store) com fabricante,
  versão, data, pasta, tamanho, tipo, serviços associados, forma oficial de desinstalar e
  recomendação. (Desinstalação pelo desinstalador oficial chegou na Etapa 4F-1.)
- **Etapa 2D** concluída: itens de inicialização (Registro Run/RunOnce e políticas, pastas de
  Inicialização, apps da Store e tarefas agendadas de logon/inicialização) com status real,
  fabricante, assinatura, classificação, risco, consumo atual e forma de reversão. Nada é
  desativado. O filtro "Com inicialização automática" da tela de Aplicativos passou a funcionar.
- **Etapa 2E** concluída: serviços do Windows com descrição, estado, tipo de inicialização,
  executável/DLL, fabricante, assinatura, conta, dependências e dependentes, consumo do processo
  e as 5 classes da especificação com justificativa. Nenhum serviço é iniciado, parado ou alterado.
- **Etapa 2F** concluída: armazenamento por unidade (capacidade, usado, livre), análise em segundo
  plano com progresso e cancelamento, mapa de ocupação navegável, categorias, tipos de arquivo,
  arquivos grandes, aplicativos mais pesados e pastas que mais cresceram entre análises.
  Nada é excluído; há só "Mostrar no Explorador". **Fase 2 (Diagnóstico) concluída.**
- **Etapa 3A** concluída: análise completa que executa todos os módulos de leitura com progresso e
  tratamento de erro por etapa (armazenamento opcional), grava análise, etapas e achados no banco
  local (20 últimas) e mostra o que merece atenção ou avaliação, com acesso à tela de cada módulo.
  O Dashboard passou a mostrar a última análise e as contagens de aplicativos e inicialização.
- **Etapa 3B** concluída: limpeza inteligente **somente como análise**. Regras curadas com caminho
  exato, critério, risco e recomendação (temporários, miniaturas, Lixeira, relatórios de erro, logs
  antigos, caches de navegadores, aplicativos e placa de vídeo, restos do Windows Update), totais
  por risco, pastas e maiores arquivos de cada categoria e "Abrir no Explorador". A análise
  completa ganhou a etapa "Limpeza" e o Dashboard mostra o espaço recuperável. Nada é apagado: a
  remoção chega na Fase 4, com prévia exata e dupla confirmação.
- **Etapa 3C** concluída: desempenho **somente como diagnóstico**. Medição de 30 s a 5 min (CPU,
  RAM, memória confirmada, disco, fila, paginação e processos que mais consomem), eventos do Windows
  dos últimos 7 dias, tempos de inicialização e energia/bateria. Cada gargalo traz problema,
  evidências, período, impacto estimado, causa provável, recomendação, prioridade e confiança. A
  análise completa começa com uma medição de 30 s.
- **Etapa 3D** concluída: recomendações individualizadas e **índice de saúde (0–100)**. Cada
  recomendação traz ação, motivo, evidências, benefício esperado (sem promessa de percentual), risco,
  efeito colateral, reversão, necessidade de administrador, estado atual e pretendido, prioridade e
  como será feita: pelo aplicativo na Fase 4 ou manualmente. O índice parte de 100 e desconta pontos
  por fatores verificáveis em 5 dimensões, com cada motivo exibido ("Como é calculado") e dimensões
  não avaliadas indicadas; metodologia em [docs/INDICE_SAUDE.md](docs/INDICE_SAUDE.md). A tela
  **Relatórios** mostra o relatório de cada análise e salva em HTML autocontido. O Dashboard mostra
  o índice, as recomendações pendentes e as 3 prioritárias. **Fase 3 (Análise) concluída.**
- **Etapa 4A** concluída (só no motor, sem tela): base das operações controladas. Plano imutável na
  1ª confirmação, com fingerprint congelada de cada alvo e itens bloqueados ou fora do baixo risco (na
  seleção em massa) recusados pelo motor. Na 2ª confirmação, a autorização só vale para o hash
  exatamente exibido, com frase digitada nos itens de alto risco e token de uso único válido por
  5 min. Na execução, cada alvo é revalidado (se mudou, é pulado), o backup é gravado antes e a
  alteração depois, com reversão bloqueada quando o item foi mudado por outra fonte. A quarentena
  guarda SHA-256, não força arquivos em uso, não sobrescreve ao restaurar e retém por 7 dias. Nenhum
  tipo de operação real está ativo ainda: chegam a partir da 4B.
- **Etapa 4B** concluída: **limpeza com quarentena**, a primeira tela com a dupla confirmação. Na
  Limpeza você marca as categorias e "Revisar limpeza" monta a lista exata de arquivos daquele
  momento (1ª confirmação). A confirmação final mostra totais, avisos e o código do plano e exige
  marcar "Revisei a lista". Cada arquivo é conferido de novo antes de ser movido (mesmo tamanho e
  data, ainda dentro da pasta da regra, sem junção, sem programa usando); o que não passar fica no
  lugar e é contado. Os arquivos vão para a **quarentena** (7 dias), onde podem ser restaurados por
  grupo sem sobrescrever nada. O espaço só é liberado ao esvaziar a quarentena, que é outra operação
  com dupla confirmação; os itens vencidos geram aviso no Dashboard e nunca são apagados sozinhos.
  **Esvaziar a Lixeira** também é possível: é exclusão permanente, avisada na revisão. Categorias
  que exigem administrador ficaram bloqueadas até a 4D (liberadas na 4D-2).
- **Etapa 4C** concluída: **desativar e reativar itens da inicialização**, sem apagar nada. A tela
  Inicialização ganhou seleção ("Revisar alterações") e um botão no painel de detalhes, sempre com o
  mesmo fluxo de dupla confirmação. Registro (Run) e Pasta de Inicialização usam o mesmo valor do
  Gerenciador de Tarefas (`StartupApproved`); apps da Microsoft Store usam o estado da tarefa de
  inicialização; tarefas agendadas da sua conta são ligadas ou desligadas sem serem excluídas. Cada
  alteração guarda o valor anterior e pode ser revertida; a reversão é bloqueada se outro programa
  mudou o item depois. Software de hardware exige digitar o nome; itens essenciais, de segurança e
  drivers continuam bloqueados; itens da máquina inteira ficam para a 4D. As recomendações
  "pelo aplicativo" abrem a Inicialização com o item já marcado.
- **Etapa 4D-1** concluída: **processo de administrador (UAC) e serviços**. O aplicativo continua
  rodando sem administrador; itens que exigem administrador rodam depois dos demais, num processo
  separado aberto pelo Windows com o pedido do UAC, que lê o plano autorizado do banco com um código
  de uso único (sem arquivo intermediário) e termina em seguida. Recusar o UAC pula só esses itens.
  Na tela Serviços, o painel de detalhes permite mudar o tipo de inicialização, parar ou iniciar
  **um serviço por vez** (opcionais, de terceiros e órfãos cujo arquivo sumiu), com a mesma dupla
  confirmação; essenciais, importantes e desconhecidos continuam bloqueados. Parar é recusado se há
  serviços em execução que dependem dele; iniciar, se depende de serviços parados. Cada mudança
  guarda o tipo de inicialização e o estado anteriores e pode ser restaurada no próprio painel.
- **Etapa 4D-2** concluída: **itens de administrador da Limpeza e da Inicialização**. Temporários do
  Windows, despejos de tela azul e downloads antigos do Windows Update (mais de 10 dias, sem parar o
  serviço) vão para a quarentena pelo processo de administrador; sem administrador, entram só os
  arquivos que o aplicativo enxerga na revisão (a lista nunca é ampliada). Esses arquivos mantêm as
  permissões do Windows, então restaurar ou esvaziar também pede o UAC. O cache da Otimização de
  Entrega é medido e limpo pelo comando oficial do Windows (exclusão permanente, avisada). Na
  Inicialização, itens da máquina inteira (Registro HKLM, pasta comum e tarefas de grupo) podem ser
  desativados e reativados; tarefas em `\Microsoft`, RunOnce, política e itens de segurança continuam
  bloqueados.
- **Etapa 4E** concluída: **fechar e encerrar processos**, um por vez, pelo painel da tela Processos.
  "Fechar…" pede ao programa para fechar como pelo X da janela e espera até 10 s; se ele não fechar,
  nada é forçado. "Encerrar à força…" é uma confirmação separada, com aviso de perda de dados não
  salvos. A revisão congela PID, horário de início e executável, e tudo é conferido de novo antes de
  agir (um PID reaproveitado por outro programa nunca é atingido). Essenciais, protegidos, componentes
  do Windows, desconhecidos, o próprio aplicativo e processos que hospedam serviços continuam
  bloqueados; estes últimos levam à tela Serviços. Processos de outra conta pedem o UAC. Não pode ser
  desfeito: o registro guarda caminho e linha de comando.
- **Etapa 4F-1** concluída: **desinstalação pelo desinstalador oficial**, um aplicativo por vez, pelo
  painel da tela Aplicativos. Nada é desinstalado em silêncio: o app abre o desinstalador do próprio
  programa (ou `MsiExec /X`, ou o lançador que o gerencia, como o Steam), você conduz as janelas dele,
  e o app acompanha até ele terminar e relê o Registro para dizer se o programa saiu. Apps da Store
  continuam pelo botão de Configurações; sem desinstalador, comando silencioso, desinstalador órfão e o
  próprio aplicativo são recusados. Programas para todos os usuários pedem o UAC; runtimes, drivers e
  itens da Microsoft/Windows são alto risco, com o nome digitado. Pastas que sobrarem só são avisadas,
  nunca apagadas. Não pode ser desfeito.
- **Etapa 4F-2** concluída (Fase 4 concluída): **Otimização inteligente**. Reúne as recomendações da
  última análise numa lista revisável, com o que será feito, por quê, evidências, benefício, risco,
  efeito colateral, reversão, necessidade de administrador e estado atual → pretendido. Cada item é
  conferido de novo ao abrir a tela. Três modalidades: **Segura** (baixo risco e reversível),
  **Personalizada** (baixo e moderado) e **Avançada** (inclui alto risco, com detalhes técnicos e nome
  digitado). Nada vem pré-selecionado; as escolhidas viram **um único plano** (limpeza + inicialização +
  serviços) com a mesma revisão, dupla confirmação, registro e reversão das outras telas. Entradas
  órfãs são desativadas (não apagadas). Orientações que o app não executa aparecem à parte.
- **Etapa 5A** concluída: **Histórico** de tudo o que o aplicativo alterou, com filtros (período,
  módulo, resultado, origem e busca), paginação e detalhes de cada operação: alvo, estado antes/depois,
  backup, erro, espaço estimado × medido e plano que a autorizou. **Desfazer…** usa a mesma reversão das
  outras telas (inicialização e serviços conferem antes se o item mudou; arquivos da limpeza voltam pela
  quarentena), sempre com confirmação. O resultado de cada plano tem o atalho "Ver no Histórico".
- **Etapa 5B** concluída: relatórios em **PDF** (A4, gerado pelo Microsoft Edge do próprio Windows, sem
  janela e sem instalar nada) além do HTML, e **comparação de duas análises**: índice antes → depois por
  dimensão, números (falhas de serviços, espaço livre, espaço recuperável, inicialização etc.), achados
  novos, que não aparecem mais e que continuam, e as alterações do aplicativo no período (do Histórico),
  sem afirmar causa. A comparação também pode ser salva em PDF ou HTML.
- **Etapa 5C** concluída: tela **Configurações** (intervalo do dashboard, duração padrão da medição de
  desempenho, incluir armazenamento na análise completa, retenção do histórico, pasta de dados e versão).
  A retenção vem em **"Sempre"**; com um prazo escolhido, só saem registros do próprio app que não podem
  mais ser desfeitos; se algo for sair, o app mostra antes quantos são e pede confirmação. Todas as telas foram conferidas
  na janela mínima (640×480) e com zoom de 125%, sem rolagem horizontal.
- **Etapa 6A** concluída: **executável** `WindowsOptimizerPro.exe` (versão 1.0.0, ~28 MB em pasta única,
  sem console, ícone próprio). Quem usa não precisa de Python nem Node.js. As operações de administrador
  abrem o próprio executável pelo UAC.
- **Etapa 6B** concluída: **instalador** `WindowsOptimizerPro-Setup-<versão>.exe` (~13,5 MB, Inno Setup) em
  Arquivos de Programas, com atalho no Menu Iniciar e opcional na Área de Trabalho, atualização por cima e
  desinstalação que mantém os dados por padrão. Ver [docs/INSTALACAO.md](docs/INSTALACAO.md).
- **Marca JK Systems**: ícone com o monograma JK (executável, atalhos, Menu Iniciar, instalador), logo na
  barra lateral e em Configurações › Sobre, cabeçalho dos relatórios PDF/HTML e telas do instalador.
  Imagens geradas a partir de `packaging\brand\jk-systems-logo.png` por `packaging\brand\make_brand.ps1`.
- **Versão 1.0.1**: índice de saúde com metodologia v2. Itens que atrasam a inicialização só descontam
  quando ela é de fato lenta e o item não é do Windows
  (ver [docs/INDICE_SAUDE.md](docs/INDICE_SAUDE.md)).
- **Etapa D-1** concluída: tela **Drivers**. Lista só os dispositivos com driver faltando, com problema, que
  precisam reiniciar ou desativados, com o que pode dar errado nos programas e o que fazer. Só avisa: abre o
  Windows Update, o Gerenciador de Dispositivos ou o site oficial, sem baixar nem instalar nada.
- **Etapa D-2** concluída: aba **Desatualizados** na tela Drivers. Ao clicar em "Verificar atualizações", pergunta ao
  Windows Update quais drivers têm versão mais nova e mostra instalada → disponível. Não baixa nem instala nada.
- **Etapa D-3** concluída: aba **Componentes de programas** na tela Drivers. Confere Visual C++, .NET, DirectX e recursos
  de mídia, mostra a mensagem de erro que o programa exibe quando falta um deles e abre a página oficial.
- **Versão 1.1.0**: tela Drivers completa (D-1 a D-3).
- **Versão 1.1.1**: interface adaptável. A janela não abre mais maior que a área útil da tela, o menu vira ícones em janelas
  estreitas, os detalhes abrem por cima da tabela e as barras de ação ficam sempre visíveis.

Todos os módulos da barra lateral estão ativos, **sem dados simulados nem botões fictícios**.

## Desenvolvimento

Requisitos: Windows 10/11 64 bits, Python 3.12+, Node.js 20+ (o WebView2 já vem no Windows).

```powershell
# Motor
cd engine
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# Interface
cd ..\ui
npm install
npm run build          # gera ui/dist/index.html (arquivo único)

# Abrir o aplicativo
cd ..\engine
.\.venv\Scripts\python.exe -m wop_engine
```

Opções: `--dev` (usa `npm run dev` da pasta `ui`, com recarga automática), `--debug` (DevTools),
`--headless` (JSON-RPC por stdin/stdout, sem janela), `--self-check <arquivo> [--window]` (autoteste que
não altera nada: confere o pacote e os métodos de leitura; com `--window` abre e fecha a janela real),
`--data-dir <pasta>` (outra pasta de dados, para testes).

### Gerar o executável

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1      # -SkipUi para não recompilar a interface
```

Compila a interface, empacota com PyInstaller (`packaging\wop.spec`) em
`packaging\dist\WindowsOptimizerPro\` e roda o autoteste do executável numa pasta de dados temporária.
O ícone (`packaging\wop.ico`) é montado por `packaging\make_icon.py` com os quadros que
`packaging\brand\make_brand.ps1` gera a partir do logo (rode os dois só se o logo mudar). Com `-Installer`, gera também o
instalador (Inno Setup 6, `packaging\installer.iss`) em `packaging\Output\`; ver
[docs/INSTALACAO.md](docs/INSTALACAO.md).

## Testes

```powershell
cd engine; .\.venv\Scripts\python.exe -m pytest -q                          # motor
cd engine; .\.venv\Scripts\python.exe -m pytest -q -m gui -o addopts=""     # abre a janela real (não use o PC durante o teste)
cd engine; .\.venv\Scripts\python.exe -m pytest -q -m frozen               # executável (depois do build; abre a janela)
cd ui; npm test                                                               # interface
```

Dados locais: `%LOCALAPPDATA%\WindowsOptimizerPro` (banco `wop.db` e `logs\`). Nada é enviado para a internet, exceto a busca de drivers
no Windows Update, feita só quando você clica em "Verificar atualizações".
