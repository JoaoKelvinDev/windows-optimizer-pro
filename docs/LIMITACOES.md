# Limitações conhecidas

Registro das informações que o Windows ou o hardware nem sempre disponibilizam, e de como o
aplicativo se comporta nesses casos. Regra geral: **nunca inventar valor** — o campo aparece como
"não disponível" com o motivo e a fonte consultada.

## Informações do sistema (`system.info`, Etapa 1B)

| Dado | Fonte principal | Limitação | Comportamento |
|---|---|---|---|
| Nome do Windows | WMI `Win32_OperatingSystem.Caption` | O `ProductName` do Registro diz "Windows 10" no Windows 11 | Usa WMI; se falhar, deduz pela compilação (≥ 22000 = Windows 11) e indica a fonte |
| Compilação | Registro `CurrentBuild` + `UBR` | — | — |
| Processador | WMI `Win32_Processor` | WMI pode estar corrompida/desativada | Usa Registro (`ProcessorNameString`) e `psutil` |
| Placa-mãe / BIOS | WMI `Win32_BaseBoard`, `Win32_BIOS` | Fabricantes deixam textos genéricos ("To be filled by O.E.M.") | Tratado como "não disponível" |
| Módulos de RAM | WMI `Win32_PhysicalMemory` | Vazio em máquinas virtuais; fabricante às vezes vem como código JEDEC (ex.: `0x0B5E`) | Exibe o valor bruto informado, sem tentar adivinhar o fabricante |
| Tipo de disco | WMI `MSFT_PhysicalDisk` | `MediaType` pode vir "não especificado" (RAID, USB, VMs) | NVMe é identificado pelo barramento; caso contrário, "não identificável" |
| Memória de vídeo | Registro `HardwareInformation.qwMemorySize` | `Win32_VideoController.AdapterRAM` satura em 4 GB | Prefere o Registro; valor saturado da WMI não é exibido |
| Vídeo integrado | — | Usa memória compartilhada; "dedicada" pode ser pequena ou ausente | Mostra apenas o que o driver informa |
| Bateria | `psutil.sensors_battery` | Tempo restante não é estimado enquanto carrega | "Não estimado pelo Windows" |
| Temperaturas | WMI `MSAcpi_ThermalZoneTemperature` | Exige administrador; muitos firmwares não expõem ou retornam valores fixos | Só exibe leituras entre 5 °C e 110 °C; caso contrário "não disponível" |

## Dashboard em tempo real (`metrics.sample`, Etapa 2A)

| Métrica | Fonte | Observação |
|---|---|---|
| CPU | Variação de `psutil.cpu_times` entre leituras | Média de todos os processadores lógicos. Pode diferir alguns pontos do Gerenciador de Tarefas, que usa "% Utilidade do processador" (considera turbo/frequência). |
| RAM | `psutil.virtual_memory` | "Em uso" = total − disponível. |
| Disco (tempo ativo) | Contador `\PhysicalDisk(_Total)\% Idle Time` (PDH) | Mesmo princípio do Gerenciador de Tarefas. Se os contadores de desempenho estiverem desativados/corrompidos, aparece "indisponível" com o motivo. |
| Leitura/escrita | `psutil.disk_io_counters` | Soma de todos os discos. |

- Gráficos do dashboard mantidos **só em memória durante a sessão** (30 min). A persistência e a comparação
  entre sessões ficam para a Fase 5.
- Alertas exigem consumo **sustentado** (CPU/disco ≥ 90% por 30 s; RAM ≥ 90% por 60 s) e mostram
  as evidências; espaço livre gera alerta abaixo de 10% ou de 5 GB. Picos isolados não geram alerta.
- A coleta pausa quando a janela é minimizada. Medição nesta máquina (12 processadores lógicos,
  intervalo de 2 s): ~0,2% da CPU total com a janela aberta, ~0,01% minimizada; ~500 MB de RAM
  somando o processo Python e os processos do WebView2.
- Detalhe técnico: `psutil.cpu_percent(interval=None)` guarda estado por thread (psutil 7) e
  retornava 0 nas chamadas da interface; por isso a CPU é calculada pelo próprio amostrador.

## Processos (`processes.list`, Etapa 2B)

| Dado | Fonte | Limitação | Comportamento |
|---|---|---|---|
| Lista, PID, threads, memória | `NtQuerySystemInformation(SystemProcessInformation)` | — | Uma única chamada para todos os processos (~6 ms) |
| CPU por processo | Variação do tempo de CPU entre duas leituras | A primeira leitura não tem base de comparação | Aparece "—" até a segunda leitura (3 s depois). Valor em % do total de todos os núcleos |
| Caminho do executável | `psutil` | Sem administrador, o Windows nega o acesso a processos protegidos (ex.: `csrss.exe`, `MsMpEng.exe` em alguns casos) | Mostra "acesso negado pelo Windows" e classifica como "Protegido", nunca como seguro por nome |
| Assinatura digital | `Get-AuthenticodeSignature` (PowerShell), em lotes e em segundo plano | Verificar centenas de arquivos leva alguns segundos | Classificação marcada como **provisória** até a verificação terminar; resultado guardado em cache por arquivo (caminho + tamanho + data) |
| Fabricante / descrição | Recurso de versão do arquivo | Programas podem informar qualquer texto | Só é usado como evidência complementar, nunca para declarar o processo seguro |
| Serviços hospedados | Gerenciador de serviços (`psutil.win_service_iter`) | — | Lista os serviços de cada `svchost.exe` |

- **Classificação**: um processo só é considerado essencial do Windows com nome **+ local esperado +
  assinatura da Microsoft**. Nome de processo essencial fora do local esperado é marcado como
  "merece atenção". Isso não é prova de algo malicioso, e nome desconhecido também não é.
- **Consumo elevado** (≥ 25% da CPU total ou ≥ 10% da RAM, mínimo de 1,5 GB) é só um indicador:
  não significa que o processo seja desnecessário.
- A tela é **somente leitura**, sem botão de encerrar. O risco de encerrar e o motivo aparecem
  no painel de detalhes. O encerramento, quando permitido, fica para a Fase 4, com seleção e dupla
  confirmação. Processos essenciais, protegidos, do Windows e o próprio aplicativo nunca são
  oferecidos para encerramento.
- Atualiza a cada 3 s e pausa com a janela minimizada. Medição nesta máquina: ~65–130 ms por
  leitura de ~280 processos.

## Aplicativos instalados (`apps.list`, Etapa 2C)

| Dado | Fonte | Limitação | Comportamento |
|---|---|---|---|
| Programas tradicionais | Chaves `Uninstall` do Registro (64 bits, 32 bits e usuário atual) | Cada instalador preenche o que quer; muitos campos faltam | Campo ausente aparece como "não informado". Atualizações (KB), hotfixes, entradas filhas e itens marcados como `SystemComponent` ficam de fora, como em Configurações |
| Apps da Microsoft Store | `Get-AppxPackage` (usuário atual) + `AppxManifest.xml` | O nome vem como código (`ms-resource:`) | Traduzido por `SHLoadIndirectString`, a mesma API do Windows; sem tradução, mostra o identificador do pacote |
| Pacotes internos do Windows | `SignatureKind = System` com todos os apps `AppListEntry="none"` | Não são aplicativos que o usuário abre | Não aparecem na lista (o próprio Windows também os esconde); a tela informa quantos são |
| Data de instalação | `InstallDate` (Registro); pasta do pacote (Store) | Formatos variam (`20261128`, `2026-11-22`, carimbo Unix); muitos instaladores não informam | Datas inválidas ou futuras são descartadas. Na Store, é a data em que **esta versão** foi instalada |
| Pasta de instalação | `InstallLocation`; sem ela, a pasta do desinstalador do próprio app | Ausente em muitos instaladores | A origem é indicada. Desinstaladores em caches (`Package Cache`) ou em outro programa (ex.: `steam.exe`) não definem a pasta |
| Tamanho | `EstimatedSize` (informado pelo instalador); sem ele, soma da pasta em segundo plano | `EstimatedSize` pode estar desatualizado; pastas podem ter itens sem acesso | A origem é indicada. Pastas genéricas (raiz, Arquivos de Programas, pasta do Windows) e pastas compartilhadas por vários itens **não são medidas**, pois o número não seria do aplicativo |
| Serviços associados | Serviços do Windows (`psutil.win_service_iter`) | Só associa quando o executável do serviço está dentro da pasta do app | Apps sem pasta conhecida não têm associação |
| Inicialização automática | Itens da tela de Inicialização (Etapa 2D) | Só associa quando o executável fica dentro da pasta do app | O item pertence ao app de pasta mais específica (um jogo dentro de `steamapps` é do jogo, não do Steam). O filtro conta só entradas ativadas |
| Potencialmente não utilizados | — | Sem administrador, não há evidência confiável de uso de todos os apps | Fica para a Fase 3, apenas com evidências suficientes |

- **Classificação**: terceiros, Microsoft, componente do Windows, runtime/biblioteca, driver ou
  software de hardware, sempre com as evidências. Nenhum aplicativo é considerado
  desnecessário por ser antigo, grande ou de fabricante pouco conhecido. Várias versões do
  Visual C++ instaladas ao mesmo tempo é normal.
- **Desinstalação**: a tela mostra a forma oficial (MSI, desinstalador do fabricante, winget,
  launcher como Steam/Riot ou Configurações para apps da Store). Executar chegou na Etapa 4F-1 (ver
  seção "Desinstalar aplicativos"). O botão "Abrir Configurações › Aplicativos" só abre a tela oficial do Windows
  (`ms-settings:appsfeatures`, endereço fixo) e não desinstala nada.
- A lista é lida ao abrir a tela e no botão "Atualizar lista" (programas mudam pouco). Medição
  nesta máquina: ~1,6 s para ~95 aplicativos, a maior parte sendo a inicialização do PowerShell.

## Inicialização (`startup.list`, Etapa 2D)

| Fonte | Onde | Status lido de | Observação |
|---|---|---|---|
| Registro Run | HKCU e HKLM (64 e 32 bits) | `Explorer\StartupApproved\Run` / `Run32` (o mesmo do Gerenciador de Tarefas) | Sem registro em StartupApproved = ativado (padrão do Windows) |
| Registro RunOnce | HKCU e HKLM | — | Executa uma vez no próximo logon; o Windows remove sozinho |
| Políticas | `Policies\Explorer\Run` (HKCU e HKLM) | — | Definido por política de grupo; não alterável pelo aplicativo |
| Pastas de Inicialização | Usuário e todos os usuários | `StartupApproved\StartupFolder` | Atalhos `.lnk` têm o destino resolvido (IShellLink) |
| Apps da Microsoft Store | Manifesto (`windows.startupTask`) + repositório de pacotes do Registro | `AppModel\SystemAppData` (estado gravado pelo Windows); sem ele, o padrão do manifesto | Nome e pasta vêm do Registro, sem PowerShell |
| Tarefas agendadas | Agendador de Tarefas (COM), gatilhos "ao fazer logon" e "ao iniciar" | Tarefa ativada/desativada | As da pasta `\Microsoft` são do próprio Windows: só contadas, não listadas |

- **Classificação** (com evidências): aplicativo, software de hardware (fabricante identificado
  no arquivo ou na assinatura), driver (executável no `DriverStore`), segurança (nome conhecido
  **+ pasta do Windows + assinatura da Microsoft**), componente do Windows, entrada órfã (arquivo
  não existe mais) ou sem informações suficientes. Nome de componente de segurança fora do local
  esperado é marcado como "merece atenção", sem afirmar que seja malicioso.
- **Não alteráveis**: segurança, componentes do Windows, drivers, políticas e RunOnce. Os demais
  mostram como seria a desativação reversível na Fase 4 (StartupApproved, estado da tarefa da
  Store ou desativar a tarefa agendada, nunca apagar a entrada).
- **Impacto na inicialização**: o dado usado pelo Gerenciador de Tarefas exige administrador e
  não é estimado. A tela mostra "não medido" com o motivo. Como evidência real, mostra se o
  programa está **em execução agora** e quanta RAM/CPU usa (ele pode ter sido aberto de outra forma).
  A medição própria fica para a Fase 3 (Desempenho).
- Assinaturas usam o mesmo verificador (e cache) da tela de Processos. Medição nesta máquina:
  ~1,2 s para ler 23 itens (a maior parte é o Agendador de Tarefas).

## Serviços do Windows (`services.list`, Etapa 2E)

| Dado | Fonte | Limitação | Comportamento |
|---|---|---|---|
| Lista, estado, PID | Gerenciador de Controle de Serviços (SCM), só com direitos de consulta | — | ~300 serviços em ~0,5 s. Drivers de kernel ficam de fora (decisão da Etapa 2E) |
| Tipo de inicialização, executável, conta, dependências | `QueryServiceConfig` | O Windows pode negar acesso a serviços protegidos (1 nesta máquina) | Campo "não disponível"; a classe usa a base curada ou fica "Importante" |
| Descrição, atraso na inicialização | `QueryServiceConfig2` | Alguns serviços não têm descrição | Mostra só o que o Windows informa (já traduzido) |
| Disparado por gatilho | Subchave `TriggerInfo` no Registro | — | Indicado junto ao tipo de inicialização |
| DLL do serviço | `Parameters\ServiceDll` no Registro | Serviços em `svchost.exe` não têm executável próprio | A DLL é usada para identificar fabricante e assinatura |
| Dependentes | Calculados invertendo as dependências de todos os serviços | Dependências de **grupo** (`+Grupo`) não apontam um serviço | Mostradas como "Grupo de serviços" |
| Memória/CPU | Processo do serviço (mesmo coletor da tela de Processos) | Vários serviços dividem o mesmo `svchost.exe` | O valor é do processo inteiro, com quantos serviços o dividem |

- **5 classes (spec 5.1)**: essencial, importante, opcional, de terceiros, desconhecido.
  A base curada `knowledge/windows_services.json` (~150 serviços) dá classe e função em
  português, mas **só vale com assinatura da Microsoft** (Windows ou Microsoft Corporation, exceto a
  de compatibilidade de hardware, que a Microsoft dá a fabricantes). Serviço do Windows fora da
  base é tratado como **importante** (na dúvida, não recomendado modificar).
- **Assinatura não confirmável**: alguns arquivos legítimos do Windows (ex.: drivers de impressão)
  são assinados por catálogo de driver, que a verificação não alcança. Se o nome está na base e o
  arquivo fica na pasta do Windows (onde só administradores gravam), a classe da base é mantida
  com **confiança baixa** e o motivo é mostrado. Nome de serviço do Windows **fora** da pasta do
  Windows e sem assinatura da Microsoft é marcado como "merece atenção".
- **Restrições (spec 5.3)**: segurança, rede, armazenamento, atualização e recuperação nunca são
  "opcionais" (verificado em teste). Nenhuma recomendação sugere desativar para reduzir a
  quantidade de serviços; opcionais explicam **quando** o recurso é necessário.
- Alterar tipo de inicialização, iniciar/parar e restaurar ficam para a Fase 4, registrando o
  estado anterior. Nesta etapa não existe nenhum método de escrita (verificado em teste).

## Drivers (`drivers.list`, `drivers.open`, Etapa D-1)

| Dado | Fonte | Limitação | Comportamento |
|---|---|---|---|
| Dispositivos e problemas | `Win32_PnPEntity` (o mesmo código do Gerenciador de Dispositivos), sem administrador | O Windows só marca o que ele percebe como problema | Sem código de erro, o dispositivo não aparece |
| Placa de vídeo sem driver do fabricante | Serviço `BasicDisplay` numa placa real | O Windows não marca erro nesse caso | Aparece como "Faltando" |
| Versão instalada | `Win32_PnPSignedDriver` | Consulta mais lenta | Só é feita quando há algo a detalhar |
| Tipo do dispositivo | Classe do Windows; sem ela, IDs do hardware | Alguns aparelhos não se identificam | "Dispositivo não identificado" |

- **O que pode dar errado** vem da base curada `knowledge/drivers.json`, por tipo de dispositivo. São
  possibilidades ("podem"), não erros já observados neste computador.
- Esta parte é local, sem internet.
- **Não instala nada**: os botões abrem o Windows Update, o Gerenciador de Dispositivos ou a página oficial de
  uma lista fixa. A interface envia só a chave do destino, nunca um endereço.
- **Firmware (BIOS/UEFI)**: gravidade baixa e orientação de não forçar a instalação.
- Os drivers não entram na análise completa nem no índice de saúde.

### Desatualizados (`drivers.check_start`, `drivers.check_status`, Etapa D-2)

- **Fonte**: busca oficial do Windows Update, sem administrador. É a **única consulta do aplicativo que usa a
  internet** e só começa com um clique. O Windows informa à Microsoft os componentes do computador, como em
  qualquer busca dele. O módulo não cria o baixador nem o instalador do Windows Update (verificado em teste).
- **"Desatualizado"** exige versão mais nova confirmada. Driver antigo não é tratado como desatualizado só pela
  idade. Se versão e data discordam, ou se é um complemento do fabricante, fica em "Outras ofertas", sem conclusão.
- **Datas simbólicas**: Intel e Microsoft gravam 1968 ou 2006 em drivers genéricos; essas datas são ignoradas.
- **A versão disponível vem do título** da atualização: o Windows Update não a informa num campo próprio.
- **O Windows Update pode estar atrás do fabricante**, principalmente em placas de vídeo. As placas sem oferta
  aparecem em "Confira também", com a versão instalada e o link oficial. O aplicativo não consulta esses sites.
- Componentes do mesmo fornecedor, versão e data aparecem como um pacote só. O tamanho é o máximo informado.
- A busca levou 11 a 15 s nesta máquina e **não pode ser cancelada**; dá para usar outras telas enquanto isso. O
  resultado fica na memória até fechar o aplicativo.

### Componentes de programas (`drivers.runtimes`, Etapa D-3)

- Confere as DLLs em `System32` e `SysWOW64` e as versões do .NET e do Visual C++ no Registro e em
  `Arquivos de Programas\dotnet`. A lista fica em `knowledge/runtimes.json`. Local, sem internet e sem administrador.
- **Só vira aviso** o que quase todo computador precisa: Visual C++ 2015 ou mais novo, .NET Framework 4.8 e recursos de
  mídia. O resto aparece como "só se um programa pedir".
- **Não sabe quais componentes cada programa instalado exige**: isso só aparece na mensagem de erro do programa.
- Não verifica se as DLLs estão íntegras nem se há versão mais nova. Visual C++ 2005 e 2008 não são conferidos.

## Armazenamento (`storage.*`, Etapa 2F)

| Aspecto | Como funciona | Limitação | Comportamento |
|---|---|---|---|
| Varredura | `os.scandir`, iniciada pelo usuário, em segundo plano com `THREAD_MODE_BACKGROUND` (prioridade baixa de disco e CPU) | Disco inteiro leva de 1 a 3 min (1,75 milhão de arquivos nesta máquina: 106 s sozinha, 142 s com outra carga) | Progresso estimado pelo espaço usado; pode ser cancelada; só uma análise por vez |
| Permissões | Sem administrador | Pastas como `System Volume Information` são negadas (141 itens nesta máquina) | Puladas e contadas; nada tenta contornar o Windows |
| Pontos de junção / links de pasta | Não são seguidos | — | Evita contar duas vezes e ciclos; a quantidade é informada |
| Arquivos só na nuvem (OneDrive sob demanda) | Atributos de recall/offline | Não ocupam disco | Não são somados; a quantidade é informada |
| Tamanho | Tamanho lógico do arquivo | Difere do espaço alocado em arquivos compactados ou esparsos; links físicos contam uma vez por caminho | Nesta máquina a soma ficou a 0,03% do espaço usado informado pelo Windows |
| Memória | Árvore de pastas em memória durante a sessão | Centenas de milhares de pastas | Pastas menores que 1 MB são agrupadas como "itens menores"; até 60 subpastas por nível, o resto agrupado |
| Categorias | Por caminho, só na raiz de uma unidade | Jogos instalados fora de "Arquivos de Programas" (ex.: `C:\Riot Games`) caem em "Outras pastas" | O painel "Aplicativos mais pesados" usa os tamanhos da Etapa 2C |
| Tipos de arquivo | Pela extensão | Arquivos sem extensão (ex.: objetos do Git, modelos do Ollama) | Ficam em "Outros tipos" |
| Crescimento de pastas | Cada análise concluída salva no banco local as pastas com 500 MB ou mais (até 6 níveis); guarda as 10 últimas por unidade | Precisa de duas análises da mesma unidade | Mostra pastas que cresceram 100 MB ou mais, preferindo a subpasta mais específica |
| Mostrar no Explorador | `explorer.exe /select,"caminho"` | — | Só aceita caminhos que vieram da própria análise; não exclui, move nem altera nada |

## Análise completa (`scan.*`, Etapa 3A)

| Etapa | O que faz | Observação |
|---|---|---|
| Desempenho | Medição de 30 s, eventos, inicialização e energia (Etapa 3C) | Roda primeiro, antes das etapas que usam CPU e disco, para medir o uso normal |
| Sistema e hardware | Inventário (Etapa 1B) e espaço livre das unidades | Seção do inventário indisponível deixa a etapa "parcial" |
| Processos, Aplicativos, Inicialização, Serviços | Mesmos coletores das telas da Fase 2, com nova leitura | Aplicativos fica "parcial" se o PowerShell (Store), os serviços ou a inicialização falharem |
| Assinaturas digitais | Espera a verificação iniciada pelas etapas anteriores, até 2 min | Na primeira análise da sessão leva ~25 s; depois o cache torna quase instantâneo. Se passar do limite, a etapa fica "parcial" e as classificações seguem provisórias |
| Limpeza | Análise de limpeza (Etapa 3B) | Poucos segundos; gera achados de espaço recuperável |
| Armazenamento (opcional) | Varredura completa do disco do Windows (Etapa 2F) | 1 a 3 min a mais; desligada por padrão |
| Consolidação dos achados | Gera os achados com as classificações finais | — |

- **Uma etapa com falha não interrompe as outras**: a análise termina "parcial" e mostra o erro de
  cada etapa. Cancelar marca as etapas restantes como "puladas".
- **Achados** seguem um modelo único (módulo, alvo, classificação, risco de agir, confiança,
  evidências) e só incluem o que **merece atenção** (local/assinatura não conferem, sem
  informações), **pode ser avaliado** (entradas órfãs, serviços sem arquivo, itens de terceiros
  ativos na inicialização) ou é **para conhecimento** (consumo elevado no momento da análise,
  arquivos com 1 GB ou mais). As listas completas continuam nas telas de cada módulo.
- Consumo elevado é uma leitura pontual: a análise de gargalos ao longo do tempo chega na Etapa 3C.
- O banco guarda as 20 análises mais recentes (etapas e achados das antigas saem junto).

## Limpeza inteligente (`cleanup.*`, Etapa 3B — somente análise)

- **Nada é apagado nesta etapa.** A tela mostra o que poderia ser recuperado; a remoção (com prévia
  dos itens exatos, dupla confirmação e quarentena quando possível) é da Fase 4.
- **Só caminhos curados** (`knowledge/cleanup_rules.json`) são analisados. Não há busca por
  extensão, nome ou tamanho fora deles. Um teste garante que nenhuma regra aponta para a pasta do
  usuário fora de `AppData` nem para Documentos, Downloads, Área de Trabalho, Imagens, Vídeos,
  Músicas ou OneDrive.
- **Idade mínima** (temporários e relatórios: 24 h; logs: 30 dias; Windows Update: 10 dias) usa a
  data mais recente entre criação e modificação. Um arquivo extraído agora com data antiga (comum em
  instaladores) não conta como antigo. Arquivos em uso não são detectados aqui: a remoção na Fase 4
  ignora o que estiver bloqueado.
- **Sem administrador**, o Windows não deixa ler o cache da Otimização de Entrega e parte de
  `C:\Windows\Temp`, Minidump e Windows Update. Essas pastas aparecem como "sem acesso" e não
  entram no total.
- **Lixeira**: tamanho e quantidade vêm da API do Windows (`SHQueryRecycleBin`), por unidade fixa;
  os itens não são listados.
- **Caches de navegadores e aplicativos**: só as pastas de cache (Cache, Code Cache, GPUCache,
  sombreadores; `cache2` no Firefox). Perfis, senhas, histórico, cookies e logins ficam fora. Edge,
  Chrome e Brave: perfis `Default` e `Profile *`. Teams: só o novo Teams (pacote MSTeams).
- **Informativo, fora do total**: `Windows.old` e `$WINDOWS.~BT/~WS` (só pelas ferramentas do
  Windows); WinSxS **não é medido**, porque somar os arquivos contaria várias vezes os mesmos links
  físicos.
- Não segue junções nem links, não soma arquivos só na nuvem, e uma pasta coberta por duas regras
  conta uma vez. O tamanho é o lógico do arquivo.
- "Restos de aplicativos desinstalados" ficam para depois da 3D: só podem ser listados quando a
  origem e a segurança forem comprovadas.
- O banco guarda as 10 análises mais recentes, com o resultado completo. "Abrir" e "Mostrar" só
  aceitam caminhos que apareceram numa análise.

## Desempenho (`perf.*`, Etapa 3C — somente diagnóstico)

- **Medição**: amostras a cada 2 s por 30 s, 1, 2 ou 5 min (padrão 2 min), com cancelamento. A
  medição continua no motor com a janela minimizada. Uma medição por vez; a análise completa faz a
  sua de 30 s antes das outras etapas.
- **Fontes**: CPU por `psutil.cpu_times`; RAM por `psutil.virtual_memory`; memória confirmada por
  `GetPerformanceInfo`; disco e paginação por contadores PDH (nomes em inglês, funcionam em qualquer
  idioma); processos por `NtQuerySystemInformation`. A E/S por processo inclui disco, rede e
  dispositivos, porque o Windows não separa esses valores sem rastreamento ETW.
- **Conclusões prudentes**:
  - RAM alta sozinha é "para conhecimento". "Sob pressão" exige também memória confirmada alta ou
    leitura intensa de páginas do disco.
  - Disco ocupado ganha confiança alta só com fila alta ou HDD.
  - Erros de disco e WHEA "podem indicar", nunca "o disco está com defeito".
  - Não há percentual de ganho prometido: o impacto é alto, médio ou baixo.
  - A confiança cai em medições curtas (menos de 1 min ou 30 amostras).
- **Memória crescendo** compara a memória privada do mesmo processo no início e no fim, a partir
  de 1 min de medição. Não distingue cache normal de vazamento, por isso a confiança é baixa.
- **Inicialização**: o log oficial (Diagnostics-Performance, com tempos e itens que atrasaram)
  **exige administrador**. Sem ele, o tempo é estimado pelo log do Sistema, do início do Windows
  (Kernel-General 12) ao logon (Winlogon 7001). Essa estimativa inclui o tempo na tela de bloqueio,
  tem confiança baixa e só vira alerta com mediana acima de 2 min.
- **Itens que atrasam a inicialização** (log oficial): só viram alerta se a inicialização for lenta
  (mediana de 90 s ou mais) e o item não for do Windows; a prioridade usa o atraso médio por
  inicialização. Senão, ficam para conhecimento e não descontam do índice de saúde (metodologia v2).
- **Eventos** (7 dias):
  - categorias lidas: desligamentos inesperados (41 e 6008 do mesmo desligamento contam uma vez),
    telas azuis, erros de disco e NTFS, WHEA, serviços que falharam e aplicativos que travaram;
  - serviços por usuário (ex.: `BcastDVRUserService_c9e73`) são agrupados pelo nome base;
  - outros erros do log (DCOM, TPM etc.) não são interpretados.
- **Energia**: plano e modo via `powrprof`; capacidade e ciclos da bateria via WMI `root\wmi`
  (`BatteryFullChargedCapacity`, `BatteryStaticData`, `BatteryCycleCount`). Alguns firmwares informam
  a capacidade atual igual à de projeto, com desgaste 0% mesmo após muitos ciclos.
- **Temperatura** não é avaliada: o Windows não expõe leituras confiáveis sem drivers de terceiros.
- O banco guarda as 10 medições mais recentes, com amostras, processos, eventos e gargalos.

## Recomendações, índice de saúde e relatório (`report.*`, Etapa 3D)

- **Recomendações** saem só de achados acionáveis da análise completa. Achados "para conhecimento"
  (consumo pontual, RAM alta sem pressão) não viram recomendação. Nada é executado: as marcadas
  "pelo aplicativo" dependem da Fase 4, com seleção e dupla confirmação.
- O **benefício** é qualitativo. Desativar itens da inicialização "pode" acelerar o início; o ganho
  não é medido antes da ação. O espaço liberado é sempre uma estimativa.
- Itens com local ou assinatura que não conferem recebem **"Investigar"**, nunca "remover": um
  desses sinais sozinho não prova que algo é malicioso.
- **Índice de saúde v1**: regras, pesos e limites em [INDICE_SAUDE.md](INDICE_SAUDE.md). Ele
  depende da análise completa: sem análise não há índice, e dimensões cujas etapas falharam ficam
  "não avaliadas" (índice parcial). Não mede hardware, temperatura, antivírus, drivers nem SMART.
- Os eventos contam por 7 dias, então um problema já resolvido continua descontando até sair da
  janela. A medição de 30 s da análise completa tem confiança menor, e gargalos de confiança baixa
  valem metade dos pontos.
- Análises feitas antes da 3D não têm índice nem recomendações. O relatório informa isso em vez de
  recalcular com dados incompletos.
- **Relatório HTML**: um único arquivo, sem scripts e sem recursos externos, gravado só no local
  escolhido na janela "Salvar como" do Windows. Cancelar não grava nada. Nomes de programas e
  caminhos são escapados. PDF e comparação entre análises: Etapa 5B (seção no fim); o histórico de
  operações está na tela Histórico (5A).

## Operações controladas: base (`plan.*`, `operation.revert`, `quarantine.*`, Etapa 4A)

- Tipos registrados até agora: os da 4B (limpeza). Qualquer outro tipo é recusado por `plan.create`
  com "ainda não está disponível".
- (Até a 4D-1) Itens que exigem administrador eram recusados ao criar o plano; desde a 4D-1 entra o processo
  elevado (UAC). Se o privilégio sumir entre a autorização e a execução, o item é pulado.
- A revisão vale 30 min: depois disso o plano expira e é preciso revisar de novo, porque as
  fingerprints ficariam velhas. O token de execução vale 5 min e só pode ser usado uma vez.
- "Alvo mudou" é decidido pela fingerprint do tipo de operação (para arquivos: tamanho e data de
  modificação). Uma mudança que não altera esses campos não é detectada.
- Quarentena:
  - na mesma unidade a quarentena é uma renomeação; em outra unidade o arquivo é copiado, conferido
    por SHA-256 e só então removido;
  - arquivos em uso não são movidos;
  - ao vencer os 7 dias o aplicativo só avisa: esvaziar é uma operação com dupla confirmação;
  - restaurar nunca sobrescreve: com conflito, restaura com "(restaurado)" no nome só se você pedir.
- Uma execução por vez. Cancelar interrompe antes do próximo item, nunca no meio de um.
- Teste de somente leitura (`pytest -m system`): a análise completa real não muda uma pasta
  sentinela em %TEMP%, as chaves Run/StartupApproved do usuário nem o tipo de inicialização de
  nenhum serviço.

## Limpeza com quarentena (`plan.create_cleanup`, `quarantine.*`, Etapa 4B)

- A lista de arquivos é **congelada no plano** (caminho relativo, tamanho e data). Arquivos que
  surgirem depois da revisão nunca entram; os que mudaram, sumiram ou estão em uso ficam no lugar e
  aparecem contados no resultado.
- No máximo 20.000 arquivos por pasta num plano; o restante fica para a próxima limpeza (a revisão
  avisa).
- "Em uso" é detectado abrindo o arquivo sem compartilhamento, com acesso de escrita e exclusão.
  Isso também pega DLL/EXE carregados, que o Windows deixaria renomear. Entre a verificação e a
  renomeação há uma janela de milissegundos em que outro programa poderia abrir o arquivo.
- **O espaço não é liberado ao mover para a quarentena**: ela fica na mesma unidade
  (`%LOCALAPPDATA%\WindowsOptimizerPro\quarantine`). O espaço só volta ao esvaziar a quarentena.
- Mover calcula o SHA-256 de cada arquivo: a execução real em `%TEMP%` levou ~38 s para 4.087
  arquivos (333 MB). Caches grandes (ex.: DXCache da NVIDIA, ~11 GB) devem levar minutos.
- Restaurar recria as subpastas que tiverem sido apagadas. Os arquivos voltam com a data original,
  mas a data de criação pode mudar quando a quarentena estiver em outra unidade (cópia).
- A Lixeira é esvaziada pela API do Windows (`SHEmptyRecycleBin`), por unidade, sem passar pela
  quarentena. Se a Lixeira mudou (tamanho ou quantidade) depois da revisão, nada é feito.
- Categorias que exigem administrador (Temporários do Windows, Minidump, Windows Update, Otimização
  de Entrega) pedem o UAC desde a 4D-2. Categorias informativas (Windows.old, restos de
  instalação, WinSxS) nunca entram em plano.

## Inicialização: desativar e reativar (`startup.disable`/`startup.enable`, Etapa 4C)

- O app altera só o estado do item, nunca a entrada: o valor em `Run`, o atalho da pasta de
  Inicialização, o pacote da Store e a tarefa agendada continuam existindo.
- `StartupApproved`: 0x02 + zeros = ativado; 0x03 + data (FILETIME) = desativado, igual ao
  Gerenciador de Tarefas. Reverter um "desativar" feito num item sem registro apaga o valor (volta ao
  padrão do Windows, que é ativado).
- Apps da Store: o app grava `State` (1 = desativado pelo usuário, 2 = ativado) em
  `AppModel\SystemAppData`. Alguns apps leem o próprio estado só no próximo logon.
- Tarefas agendadas da sua conta são alteradas sem administrador. Tarefas de grupo (ex.: "Usuários
  autenticados"), de outras contas ou com privilégios mais altos pedem o UAC (desde a 4D-2).
- Itens da máquina inteira (HKLM, pasta de Inicialização de todos os usuários) também pedem o UAC
  (4D-2). RunOnce e itens de política nunca entram em plano.
- Se o item já está no estado pedido na hora de executar, ele é pulado como "bloqueado: já está
  desativado/ativado". Se o valor mudou sem mudar o estado, é pulado como "mudou".
- O efeito só aparece no próximo logon. Programas que já estão abertos continuam abertos.

## Processo de administrador e serviços (`service.*`, `operation.recent`, Etapa 4D-1)

- O pedido do UAC aparece uma vez por execução de plano (depois dos itens comuns) e uma vez por
  reversão de item de administrador. Se o Windows estiver configurado para não pedir (UAC desligado
  numa conta administradora), o processo roda sem perguntar; numa conta comum, o Windows pede a senha
  de um administrador.
- O código de uso único vale 10 minutos: se o pedido do UAC ficar aberto mais que isso, o processo
  elevado recusa o código e os itens terminam como "falhou", sem alteração.
- Enquanto o pedido do UAC está aberto, a tela mostra "Aguardando sua permissão no Windows…". Cancelar
  nesse momento só tem efeito depois que o UAC for respondido (o processo elevado vê o pedido de
  cancelamento antes do primeiro item).
- Serviços: um por vez, pelo painel de detalhes. Serviços por usuário (ex.: `CDPUserSvc_xxxx`) não são
  alterados (o Windows os recria a cada logon a partir do modelo). Drivers não aparecem na lista.
- Desativar um serviço em execução também o para. Parar sem desativar não impede que ele volte no
  próximo reinício ou quando um programa (ou gatilho) o iniciar.
- Parar e iniciar esperam até 30 s pela resposta do serviço; depois disso o item é marcado como
  falhou (o serviço pode terminar de parar/iniciar sozinho depois).
- A restauração devolve o tipo de inicialização e o estado (em execução/parado) de antes. É bloqueada
  se o serviço foi mudado depois por outra fonte (você, o Windows Update ou outro programa).

## Itens de administrador da Limpeza e da Inicialização (Etapa 4D-2)

- Sem administrador, o aplicativo só enxerga parte de `C:\Windows\Temp` e de
  `SoftwareDistribution\Download`. O plano leva só os arquivos vistos na revisão; o restante não entra
  (a lista nunca é ampliada no processo elevado). Abrindo o aplicativo como administrador, a análise vê
  tudo.
- Arquivos de pastas protegidas vão para a quarentena com as permissões originais do Windows. Por isso
  restaurar ou excluir definitivamente esses grupos também abre o processo de administrador (UAC).
- Downloads do Windows Update: só arquivos com mais de 10 dias e que não estejam em uso; o serviço de
  atualização não é parado. Uma atualização pendente pode precisar baixá-los de novo.
- Otimização de Entrega: o tamanho vem do próprio Windows (`Get-DeliveryOptimizationPerfSnap`) e a
  limpeza usa `Delete-DeliveryOptimizationCache`. É permanente; arquivos fixados ou em uso pelo serviço
  podem continuar no cache.
- Inicialização da máquina inteira: o estado fica em `HKLM\...\Explorer\StartupApproved` e vale para
  todos os usuários. Tarefas de grupo ou de outras contas são ligadas e desligadas pelo Agendador; as
  da pasta `\Microsoft` nunca são listadas nem alteradas.
- Se o UAC do Windows estiver em "elevar sem perguntar" (conta administradora), o processo elevado
  abre sem nenhuma janela de confirmação; a dupla confirmação do aplicativo continua valendo.

### Privacidade
Não são coletados: números de série, nome do computador, nome de usuário, endereços de rede.

### Desempenho
A primeira coleta após ligar o computador leva ~2–3 s (inicialização da WMI); as seguintes, ~0,3 s.
Por isso a interface deve executá-la fora da thread da janela (Etapa 1C).

## Fechar e encerrar processos (`process.close`/`process.terminate`, Etapa 4E)

- "Fechar" envia o pedido de fechamento (WM_CLOSE) só para as janelas principais visíveis do
  processo. Programas que perguntam "salvar?" esperam sua resposta na janela deles; se não fecharem
  em 10 s, o item termina como "falhou" e nada é forçado. Processos sem janela só podem ser
  encerrados à força.
- "Encerrar à força" usa TerminateProcess: o programa não tem chance de salvar nem de fechar arquivos.
  Só aquele processo é encerrado; processos filhos continuam.
- Processos que hospedam serviços (ex.: svchost) não são encerrados aqui: pare o serviço na tela
  Serviços, que confere dependências.
- Desconhecidos (sem assinatura nem fabricante) continuam bloqueados até investigação, mais restrito
  do que "alto risco com nome digitado".
- Não pode ser desfeito. O registro guarda caminho, linha de comando e pasta de trabalho, quando o
  Windows permite lê-los, para abrir o programa de novo.

## Desinstalar aplicativos (`app.uninstall`, Etapa 4F-1)

- O app só **abre** o desinstalador registrado pelo próprio programa (`UninstallString`), o Windows
  Installer (`MsiExec /X{código}`) ou o lançador que o gerencia. Quem conduz as janelas e decide é
  você; cancelar na janela do desinstalador deixa o programa instalado e o item termina como "falhou".
- Comandos registrados que desinstalam em silêncio (`/S`, `/quiet`, `/qn`, `/verysilent`…) são
  recusados: o app nunca remove nada sem janela.
- A entrada do Registro é lida de novo antes de agir; se nome, versão, fabricante ou comando mudaram
  desde a revisão, nada é feito.
- O acompanhamento segue o processo do desinstalador e os que ele abre, por até 1 hora. Desinstaladores
  que repassam o pedido a outro programa e saem na hora (lançadores como Steam/Riot, links `steam://`)
  não podem ser acompanhados: o resultado diz "não foi possível confirmar daqui" e a confirmação fica
  pela tela Aplicativos.
- Apps da Microsoft Store não são desinstalados aqui: o botão abre Configurações › Aplicativos.
- Pastas e configurações que o desinstalador deixar para trás **não são apagadas**; o resultado só
  mostra a pasta que sobrou.
- Não pode ser desfeito. O registro guarda nome, versão, fabricante, chave do Registro e comando usado.

## Otimização inteligente (`optimize.list`/`optimize.create`, Etapa 4F-2)

- Usa as recomendações da **última análise completa**. Cada item é conferido de novo ao abrir a tela
  (mesma revisão do plano), mas oportunidades novas só aparecem depois de uma nova análise. Análises
  com mais de 7 dias mostram um aviso.
- O app só executa o que já tem operação própria: limpeza (quarentena/Lixeira), desativar itens de
  inicialização (inclusive entradas órfãs, que são desativadas e não apagadas) e desativar serviços sem
  arquivo. Investigações, ajustes de energia, espaço em disco e o restante são orientações manuais.
- A limpeza monta a lista exata de arquivos só na revisão; na lista da tela aparecem a estimativa da
  análise e as categorias envolvidas. "Remover arquivos de baixo risco" inclui os Temporários do
  usuário (`%TEMP%`), com idade mínima de 24 h e arquivos em uso ignorados.
- A modalidade é decidida pelo risco de **agora**: Segura = baixo risco e reversível; Personalizada =
  baixo e moderado; Avançada = também alto risco. Em Segura a seleção é marcada como "em massa", e o
  motor recusa qualquer item que não seja de baixo risco.
- "Já feita antes" vem do registro de operações com sucesso ligadas à recomendação. Limpezas podem
  voltar a aparecer como prontas, porque novos arquivos se acumulam.

## Histórico (`history.list`/`history.get`, Etapa 5A)

- Mostra as **operações registradas pelo executor** (itens de plano processados: concluídos, com falha,
  pulados ou cancelados). Planos criados e nunca executados não aparecem. Mudanças feitas fora do
  aplicativo não são registradas.
- A consulta não altera nada. `history.get` só lê o estado atual do item (inicialização e serviços) para
  dizer se ainda dá para desfazer; se o item mudou depois da operação, **Desfazer** fica bloqueado para não
  sobrescrever essa mudança.
- Podem ser desfeitos: desativar/reativar inicialização e tipo/parar/iniciar serviço (uma única vez,
  pelo backup) e arquivos ainda na quarentena. Não podem: desinstalação, fechar/encerrar processo,
  esvaziar a Lixeira, cache da Otimização de Entrega e esvaziar a quarentena.
- O "espaço medido" é o que o executor contou ao mover/excluir; o "estimado" vem da revisão do plano.
  Nas limpezas, arquivos alterados ou em uso entre a revisão e a execução fazem os dois diferirem.
- Datas filtradas em UTC (o mesmo formato gravado). Retenção: ver "Configurações" (Etapa 5C).

## PDF e comparação de análises (`report.export`, `report.compare`, `report.export_comparison`, Etapa 5B)

- O PDF é impresso pelo **Microsoft Edge** já instalado no Windows (`--headless`, perfil próprio numa pasta
  temporária, apagada no fim; o Edge do usuário não é tocado). Sem Edge, o app avisa e sugere o HTML: não
  troca de formato sozinho. Limite de 60 s. O PDF só é copiado para o destino depois de conferido.
- Página A4 retrato, sem cabeçalho/rodapé do navegador. O conteúdo é o mesmo do HTML.
- Só são comparadas análises **com índice de saúde** (feitas a partir da 3D). A mais antiga é o "antes".
- Achados são casados por módulo + tipo + alvo. Um achado cujo texto mudou (ex.: tamanho do cache) continua
  sendo o mesmo; um alvo renomeado aparece como "novo" e "não aparece mais".
- Os números vêm dos resumos gravados em cada etapa. O **tempo de inicialização não é guardado** nesses
  resumos, por isso não entra na comparação. Etapas que não terminaram em uma das análises não são comparadas
  (aviso na tela). CPU, RAM e processos são medições momentâneas de 30 s.
- Mudança de versão da metodologia do índice ou índice parcial geram aviso: a diferença pode vir da regra.
- A comparação **não afirma causa**. As alterações do aplicativo no período vêm do Histórico e aparecem lado
  a lado só na tela (o arquivo exportado remete à tela Histórico).
- Melhoria junto da 5B: cancelar um plano com itens de administrador agora avisa o processo elevado na hora
  (antes o aviso podia atrasar até 0,3 s e deixar o item seguinte começar).

## Configurações e compatibilidade de tela (`settings.*`, `history.retention_*`, `app.*`, Etapa 5C)

- Cada configuração aceita só os valores da lista (tipo exato: `true` não vale como `1`). Um valor gravado
  inválido volta ao padrão ao ler.
- **Retenção do histórico**: padrão "Sempre" (nada é apagado). Com 30/90/180/365 dias, ao abrir o app são
  removidos só os registros de **planos inteiros** terminados, mais antigos que o prazo, em que **nenhuma**
  operação ainda pode ser desfeita (nada na quarentena, nenhum backup reversível pendente). Planos em
  andamento nunca saem. Só o banco do app é alterado; nada no Windows é tocado. Ao trocar o prazo, se algo
  for sair, a tela mostra quantos planos/operações e pede confirmação.
- Relatórios de análises e medições têm limites próprios (20 análises, 10 medições/limpezas por tipo) e não
  dependem dessa retenção.
- "Abrir pasta de dados" só abre `%LOCALAPPDATA%\WindowsOptimizerPro` no Explorador.
- Compatibilidade de tela conferida pelo teste da janela real: as 14 telas na janela mínima (960×640) e com
  zoom real de 125% do WebView2 (Ctrl + roda do mouse), sem rolagem horizontal. Escalas do Windows acima de
  125% com a janela mínima não foram testadas; textos muito longos (nomes de pacotes) quebram no meio.

## Executável (Etapa 6A)

- Pasta única (`--onedir`) com ~28 MB; não é um `.exe` solitário. Um executável de arquivo único seria
  descompactado numa pasta temporária a cada abertura (mais lento, e antivírus costumam desconfiar).
- **Sem assinatura de código**: sem certificado, o Windows SmartScreen pode avisar "editor desconhecido" e
  o UAC mostra "Editor: Desconhecido" nas operações de administrador.
- Sem UPX (compactação), para não disparar antivírus.
- O app abre como usuário comum. O processo de cada operação de administrador é o próprio
  `WindowsOptimizerPro.exe` (`--elevated-worker`), por isso ele deve ficar numa pasta que só o
  administrador altera (Arquivos de Programas, pelo instalador da 6B).
- Teste real feito: abertura (janela em ~0,8 s; ~81 MB de memória própria, ~284 MB com o WebView2),
  autoteste com janela, e o modo de processo elevado do executável aberto pelo UAC, que recusou um código
  inválido sem fazer nada. **Uma operação de administrador completa (mudar e desfazer) pela interface do
  executável não foi feita**: o mesmo código já foi testado assim na versão de desenvolvimento (4D-1/4D-2).
- Requer o WebView2 Runtime (já vem no Windows 11 e nas versões atualizadas do Windows 10).

## Instalador (Etapa 6B)

- Instalação **só para todos os usuários**, em Arquivos de Programas, com administrador (decisão de segurança:
  ver INSTALACAO.md). Não há opção de instalar só para o usuário atual.
- Os dados ficam em `%LOCALAPPDATA%` **de cada usuário**. Ao desinstalar, a pergunta "apagar os dados" só
  vale para o usuário que está desinstalando; se o UAC pedir a senha de **outra** conta de administrador, a
  pasta considerada é a dessa conta (os dados do usuário comum ficam).
- Sem assinatura de código: SmartScreen e UAC mostram "editor desconhecido".
- WebView2: só verificado (registro `EdgeUpdate\Clients\{F3017226-…}`); se faltar, o app não abre até ele ser
  instalado.
- Testado neste PC (Windows 11): instalação silenciosa, atualização por cima com o app aberto (fechado pelo
  Gerenciador de Reinicialização, sem reiniciar o Windows), desinstalação silenciosa (pasta, atalho e
  registro removidos; dados intactos), reinstalação, app instalado se reconhecendo e recusando a própria
  desinstalação, e permissões da pasta (usuários comuns só leem e executam). **Não testados**: as telas do
  instalador clicadas à mão (inclusive a pergunta de apagar os dados), o aviso de WebView2 ausente e o
  Windows 10.
