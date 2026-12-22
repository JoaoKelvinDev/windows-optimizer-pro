# Índice de saúde: metodologia v2

O índice resume, de 0 a 100, **o que a análise completa conseguiu verificar** no computador. Ele
não é uma nota arbitrária: começa em 100 e desconta pontos só por fatores verificáveis. Cada
desconto aparece na tela e no relatório com o motivo.

Código: `engine/wop_engine/analyzers/health.py`. A versão da metodologia é gravada com cada
índice (`methodology_version`), para que análises antigas continuem interpretáveis se as regras
mudarem.

## Faixas

| Índice | Faixa |
|---|---|
| 85 a 100 | Bom |
| 70 a 84 | Atenção leve |
| 50 a 69 | Atenção |
| abaixo de 50 | Crítico |

## Dimensões e descontos

Cada dimensão tem um teto. A soma dos descontos de uma dimensão nunca passa do teto dela, e os
tetos somam 100.

### Estabilidade: até 30 pontos

Base: eventos do Windows dos últimos 7 dias, lidos na etapa de desempenho.

| Fator | Desconto |
|---|---|
| Tela azul (BugCheck 1001) | 10 por ocorrência, até 20 |
| Erro de hardware não corrigido (WHEA 18) | 10 por ocorrência, até 20 |
| Erros de disco ou NTFS | 8; 12 a partir de 5 eventos |
| Desligamento inesperado (Kernel-Power 41 / EventLog 6008, um por desligamento) | 4 cada, até 12 |
| Aplicativo que travou ou parou de responder 3 ou mais vezes | 2 por aplicativo, até 6 |

### Desempenho: até 25 pontos

Base: gargalos da medição de 30 s feita no início da análise completa (Etapa 3C).

| Fator | Desconto |
|---|---|
| Gargalo de prioridade alta | 10 |
| Gargalo de prioridade média | 5 |
| Gargalo de prioridade baixa | 2 |
| Gargalo com confiança baixa | metade dos pontos acima |

Itens que atrasam a inicialização só descontam quando a **inicialização é lenta** (mediana de 90 s ou
mais no log oficial) e o item não é do próprio Windows. A prioridade é média com 5 s ou mais de atraso
médio por inicialização, e baixa abaixo disso. Nos outros casos eles aparecem só para conhecimento.

Conta só o que é gargalo: CPU sustentada, RAM sob pressão, disco ocupado, processo com CPU alta,
inicialização lenta, itens que atrasam a inicialização e modo de economia de energia. Constatações
"para conhecimento" não descontam. Eventos ficam só na Estabilidade e pouco espaço só no
Armazenamento, para nada ser contado duas vezes.

### Armazenamento: até 20 pontos

Base: espaço livre das unidades fixas.

| Fator | Desconto |
|---|---|
| Unidade do Windows com menos de 5% ou 2 GB livres | 20 |
| Unidade do Windows com menos de 10% ou 5 GB livres | 12 |
| Unidade do Windows com menos de 15% livres | 5 |
| Outra unidade com menos de 5% livres | 3 por unidade, até 6 |

### Integridade dos itens: até 15 pontos

Base: achados de Processos, Inicialização e Serviços.

| Fator | Desconto |
|---|---|
| Item com local ou assinatura que não conferem com o esperado | 5 cada |
| Serviço sem informações suficientes para classificar | 1 cada, até 5 |

Um item que "não confere" **não é prova de algo malicioso**: o desconto indica que vale
investigar.

### Manutenção: até 10 pontos

| Fator | Desconto |
|---|---|
| Entrada órfã na inicialização | 1 cada, até 3 |
| Serviço cujo arquivo não existe mais | 1 cada, até 3 |
| Espaço recuperável com baixo risco: 5 GB ou mais / 10 GB ou mais | 2 / 4 |

## Dimensões não avaliadas

Quando a etapa que alimenta uma dimensão falha ou não roda, a dimensão aparece como **não
avaliada**. Ela não desconta, e o índice é marcado como **parcial**, com a lista do que ficou de
fora. Exemplos: logs de eventos ilegíveis ou medição cancelada. Um índice parcial alto não deve ser
lido como "tudo bem" nas dimensões não avaliadas.

## O que o índice NÃO mede

- Velocidade ou qualidade do hardware: um computador antigo e estável pode ter índice 100.
- Temperatura: o Windows não a expõe de forma confiável sem drivers de terceiros.
- Proteção antivírus e atualizações de segurança.
- Atualização de drivers.
- Saúde física (SMART) dos discos.

## Histórico da metodologia

- **v2 (1.0.1)**: itens que atrasam a inicialização passam a seguir a regra acima. Na v1, cada um
  descontava pela soma dos atrasos de 30 dias, mesmo com início rápido e mesmo sendo do Windows. Como o
  log oficial só é lido com o aplicativo aberto como administrador, o índice caía só por esse motivo.
- **v1**: primeira versão.

A comparação de análises avisa quando as metodologias são diferentes.

## Limitações conhecidas

- A medição de desempenho da análise completa dura 30 s. Um pico passageiro (antivírus,
  atualização) pode gerar um gargalo; por isso medições curtas têm confiança menor e valem metade
  dos pontos.
- Eventos são contados por 7 dias: um problema já resolvido continua descontando até sair da
  janela.
- O índice reflete o momento da análise. Compare análises em dias diferentes antes de concluir
  tendências.
