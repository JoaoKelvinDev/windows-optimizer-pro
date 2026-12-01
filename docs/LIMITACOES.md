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

### Privacidade
Não são coletados: números de série, nome do computador, nome de usuário, endereços de rede.

### Desempenho
A primeira coleta após ligar o computador leva ~2–3 s (inicialização da WMI); as seguintes, ~0,3 s.
Por isso a interface deve executá-la fora da thread da janela (Etapa 1C).
