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

- Histórico mantido **só em memória durante a sessão** (30 min). A persistência e a comparação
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

### Privacidade
Não são coletados: números de série, nome do computador, nome de usuário, endereços de rede.

### Desempenho
A primeira coleta após ligar o computador leva ~2–3 s (inicialização da WMI); as seguintes, ~0,3 s.
Por isso a interface deve executá-la fora da thread da janela (Etapa 1C).
