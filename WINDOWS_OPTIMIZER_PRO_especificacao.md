# WINDOWS OPTIMIZER PRO
## Especificação técnica e prompt de desenvolvimento — Diagnóstico, limpeza e otimização segura do Windows

> **Objetivo:** desenvolver uma aplicação desktop profissional para Windows 10 e Windows 11, capaz de analisar o computador, identificar oportunidades de otimização e executar somente as operações explicitamente autorizadas pelo usuário.
>
> **Regra inegociável:** analisar não significa autorizar. O software jamais poderá apagar, desinstalar, encerrar, desativar ou modificar qualquer elemento automaticamente após encontrá-lo. Operações destrutivas ou que alterem configurações exigem seleção explícita e dupla confirmação.

---

# 1. OBJETIVO DO PROJETO

Desenvolver um software executável para Windows que realize uma análise abrangente do computador ou notebook, identifique possíveis gargalos de desempenho, processos em segundo plano, aplicativos instalados, programas de inicialização, serviços, arquivos temporários e ocupação do armazenamento.

Todos os resultados deverão ser apresentados em um painel centralizado, com explicações, evidências, níveis de risco e recomendações individualizadas.

O produto não deve ser apenas um script de limpeza. Deve ser uma aplicação desktop completa, com módulos independentes, diagnóstico real, interface profissional, histórico, relatórios e mecanismos de segurança e reversão.

O software deverá funcionar em diferentes configurações de computadores, respeitando as particularidades de cada instalação do Windows.

## Princípios fundamentais

1. **Diagnóstico antes de qualquer ação:** a análise não modifica o sistema.
2. **Controle do usuário:** nenhuma operação é executada sem autorização explícita.
3. **Dupla confirmação:** toda operação de exclusão ou alteração relevante exige duas etapas de confirmação.
4. **Segurança por padrão:** na dúvida, não modificar.
5. **Reversibilidade:** registrar configurações originais e permitir desfazer alterações sempre que tecnicamente possível.
6. **Evidência:** toda recomendação deve apresentar o motivo e os dados que a sustentam.
7. **Transparência:** mostrar exatamente o que será alterado antes da execução.
8. **Privacidade:** funcionalidades principais locais e offline, sem enviar dados do computador para servidores externos.

---

# 2. DASHBOARD PRINCIPAL

Criar um dashboard profissional que apresente uma visão geral da saúde e do desempenho do computador.

## 2.1 Indicadores principais

- Saúde geral do sistema, com metodologia de cálculo explicada.
- Uso atual da CPU.
- Uso atual da memória RAM.
- Memória RAM disponível.
- Utilização do armazenamento.
- Espaço livre por unidade.
- Quantidade de processos ativos.
- Quantidade de aplicativos instalados.
- Quantidade de programas configurados para iniciar com o Windows.
- Quantidade de arquivos temporários encontrados.
- Espaço potencialmente recuperável, sempre identificado como estimativa.
- Quantidade de recomendações pendentes.
- Alertas de possíveis problemas.

## 2.2 Elementos visuais

- Gráficos de CPU, RAM e disco em tempo real.
- Histórico de utilização dos recursos durante a sessão.
- Indicadores visuais de consumo elevado.
- Cards com resumo de diagnóstico.
- Recomendações prioritárias.
- Data e horário da última análise.
- Botão **Analisar computador**.
- Atalho para visualizar o relatório completo.

A atualização deverá ocorrer em intervalos configuráveis, sem gerar consumo excessivo de recursos.

O indicador de saúde não poderá apresentar uma pontuação arbitrária. Sua metodologia, fatores considerados e limitações deverão ser documentados.

---

# 3. ANÁLISE COMPLETA DO SISTEMA

Criar um módulo que realize uma varredura abrangente do Windows. A análise deverá ser somente de leitura, sem apagar arquivos, encerrar processos ou alterar configurações.

A análise será dividida em etapas, com progresso individual e tratamento de erros.

## 3.1 Informações de hardware e sistema

Identificar, quando disponível:

- Processador (modelo, fabricante, núcleos e threads).
- Placa-mãe e fabricante.
- Memória RAM total, disponível e em uso.
- Módulos de memória, quando acessíveis.
- Modelo das unidades de armazenamento.
- Capacidade total, utilizada e livre por unidade.
- Tipo de armazenamento (SSD, HDD ou NVMe), quando identificável.
- Placa de vídeo e memória dedicada, quando disponível.
- Versão e edição do Windows.
- Número da compilação.
- Arquitetura do sistema (64 bits ou outra).
- Tempo de atividade do sistema.
- Informações de bateria e estado de energia em notebooks, quando disponíveis.
- Temperaturas e sensores somente quando houver suporte confiável do hardware e de drivers.

Não inventar informações quando o Windows ou o hardware não disponibilizar determinado dado. Mostrar “não disponível” e registrar a limitação.

## 3.2 Processos em execução

Analisar os processos ativos e apresentar:

- Nome do processo.
- PID.
- Caminho do executável, quando acessível.
- Consumo de CPU.
- Consumo de RAM.
- Usuário proprietário, quando disponível e necessário.
- Tempo de execução, quando disponível.
- Fabricante e assinatura digital, quando identificáveis.
- Aplicativo relacionado, quando possível.
- Classificação e nível de criticidade.
- Recomendação.
- Possibilidade de encerramento, quando tecnicamente seguro.

Classificar os processos em:

- Processos essenciais ou protegidos do Windows.
- Processos de terceiros.
- Aplicativos do usuário.
- Processos em segundo plano.
- Processos com consumo elevado.
- Processos desconhecidos ou sem informações suficientes.

Regras:

- Consumo elevado não significa que um processo seja desnecessário.
- Nome desconhecido não significa que o processo seja malicioso.
- Não classificar um processo como seguro apenas pelo nome.
- Não encerrar processos críticos do Windows.
- Não encerrar processos desconhecidos automaticamente.
- Para processos de terceiros, apresentar contexto e solicitar autorização antes de encerrar.
- Verificar novamente PID, caminho e identidade do processo imediatamente antes da execução, evitando encerrar um processo diferente por reutilização de PID.

## 3.3 Aplicativos instalados

Identificar os programas instalados por fontes apropriadas do Windows, incluindo registros de desinstalação e pacotes disponíveis.

Apresentar:

- Nome.
- Fabricante.
- Versão.
- Data de instalação, quando disponível.
- Caminho de instalação.
- Tamanho estimado, quando calculável.
- Tipo de aplicativo.
- Método de desinstalação disponível.
- Recomendação.

Criar filtros:

- Todos os aplicativos.
- Aplicativos de terceiros.
- Aplicativos do Windows.
- Aplicativos com inicialização automática.
- Aplicativos com serviços associados.
- Aplicativos de maior tamanho.
- Aplicativos potencialmente não utilizados, somente quando houver evidências suficientes.

A ferramenta deverá permitir abrir o desinstalador oficial ou o mecanismo de desinstalação suportado pelo Windows.

Não desinstalar programas silenciosamente. Não considerar um aplicativo desnecessário apenas por ser antigo, grande ou pouco conhecido.

---

# 4. GERENCIAMENTO DE INICIALIZAÇÃO

Criar uma área específica para identificar programas e tarefas que iniciam automaticamente com o Windows.

Analisar, conforme permissões:

- Entradas de inicialização do usuário.
- Entradas de inicialização globais.
- Chaves de Registro `Run` e `RunOnce`.
- Pastas de inicialização.
- Tarefas agendadas relevantes.
- Mecanismos de inicialização de aplicativos suportados pelo Windows.

Apresentar:

- Nome do item.
- Caminho ou comando.
- Fabricante, quando identificável.
- Origem da entrada.
- Status atual.
- Impacto estimado na inicialização, quando houver dados.
- Nível de risco.
- Recomendação.
- Possibilidade de reversão.

Permitir:

- Desativar uma entrada selecionada.
- Reativar uma entrada anteriormente desativada.
- Consultar detalhes.
- Criar backup da configuração original.
- Consultar histórico de alterações.

Preferir desativação reversível em vez de exclusão permanente da entrada.

Não alterar entradas essenciais do Windows, de segurança, drivers ou componentes necessários ao funcionamento do sistema.

---

# 5. GERENCIAMENTO DE SERVIÇOS DO WINDOWS

Criar um módulo para analisar os serviços instalados no sistema.

Apresentar:

- Nome do serviço.
- Nome de exibição.
- Descrição.
- Estado atual.
- Tipo de inicialização.
- Caminho do executável associado.
- Fabricante ou origem, quando identificável.
- Dependências e serviços dependentes.
- Conta de execução, quando relevante.
- Nível de criticidade.
- Recomendação e justificativa.

## 5.1 Classificação dos serviços

1. **Essenciais:** não devem ser modificados.
2. **Importantes:** exigem análise específica e conhecimento do impacto.
3. **Opcionais:** podem ser avaliados conforme o perfil e a utilização do computador.
4. **De terceiros:** instalados por softwares externos; avaliar conforme a necessidade do aplicativo.
5. **Desconhecidos:** exigem investigação antes de qualquer alteração.

## 5.2 Operações permitidas

- Consultar informações detalhadas.
- Consultar dependências.
- Alterar o tipo de inicialização, quando permitido.
- Iniciar ou interromper serviços selecionados, quando apropriado.
- Restaurar a configuração anterior.

## 5.3 Restrições

- Não desativar serviços essenciais do Windows.
- Não desativar serviços de segurança, rede, armazenamento, atualização, recuperação ou componentes necessários ao funcionamento do sistema sem uma justificativa técnica específica e autorização adequada.
- Não utilizar listas genéricas de serviços para desativação indiscriminada.
- Não recomendar desativação apenas para reduzir a quantidade de serviços em execução.
- Avaliar dependências, edição do Windows, recursos instalados e uso real do computador.
- Se houver incerteza sobre o impacto, classificar como “não recomendado modificar”.

Toda alteração deverá registrar o estado e o tipo de inicialização anteriores, permitindo restauração quando possível.

---

# 6. LIMPEZA INTELIGENTE DE ARQUIVOS

Criar um módulo para localizar arquivos que possam ocupar espaço desnecessariamente.

Analisar, conforme permissões e regras específicas:

- Arquivos temporários do usuário.
- Diretórios temporários do Windows.
- Cache de aplicativos.
- Miniaturas em cache.
- Lixeira.
- Arquivos de log antigos.
- Relatórios de erros antigos.
- Arquivos temporários de atualização que o Windows permita remover.
- Resíduos identificáveis de aplicativos desinstalados, somente quando sua origem e segurança puderem ser verificadas.

Para cada categoria, apresentar:

- Categoria.
- Caminho completo.
- Quantidade de arquivos.
- Espaço ocupado.
- Espaço potencialmente recuperável.
- Data dos arquivos, quando relevante.
- Critério usado para identificar os arquivos.
- Nível de risco.
- Recomendação.

Classificar as operações:

- **Baixo risco:** arquivos temporários comprovadamente descartáveis e identificados por critérios confiáveis.
- **Risco moderado:** cache ou dados que podem ser recriados, mas cuja remoção pode exigir novo carregamento, login ou configuração.
- **Alto risco:** arquivos cuja finalidade, propriedade ou impacto não podem ser determinados com segurança.

## 6.1 Itens que não devem ser apagados automaticamente

Nunca tratar como lixo, por padrão:

- Documentos pessoais.
- Fotografias.
- Vídeos.
- Arquivos de trabalho.
- Arquivos de projetos e código.
- Bancos de dados locais.
- Arquivos de configuração de aplicativos.
- Downloads do usuário.
- Arquivos desconhecidos.
- Componentes essenciais do Windows.
- Arquivos necessários para recuperação do sistema.
- Dados de aplicativos cuja remoção possa causar perda de sessão, configurações ou informações.

Não utilizar exclusões genéricas por extensão, nome de arquivo ou tamanho.

Antes de qualquer limpeza, apresentar uma prévia dos itens exatos que serão afetados.

## 6.2 Quarentena

Quando tecnicamente possível, oferecer quarentena em vez de exclusão permanente.

A quarentena deverá:

- Preservar o caminho original.
- Registrar data e horário.
- Registrar os metadados necessários.
- Permitir restaurar o arquivo ao local original.
- Verificar conflitos antes da restauração.
- Informar quando a quarentena não for apropriada.

Não mover arquivos essenciais do Windows ou arquivos em uso de maneira forçada. Se a quarentena não for segura, não executar a operação.

---

# 7. ANÁLISE DE DESEMPENHO

Criar um módulo que identifique possíveis gargalos do computador.

Analisar:

- CPU constantemente sobrecarregada.
- Memória RAM insuficiente ou sob pressão.
- Aplicativos consumindo recursos excessivos.
- Disco com utilização elevada.
- Pouco espaço disponível.
- Processos com comportamento anormal.
- Tempo de inicialização elevado.
- Aplicativos desnecessários na inicialização, quando houver evidências.
- Consumo de energia e impacto na bateria, quando disponível.
- Eventos ou erros relevantes do sistema, quando acessíveis.

Gerar um relatório com:

- Problema identificado.
- Evidências coletadas.
- Período observado.
- Impacto estimado.
- Possível causa.
- Recomendação.
- Prioridade.
- Nível de confiança da conclusão.

Não afirmar que um componente está defeituoso com base apenas em um indicador isolado.

Não prometer percentuais de ganho de desempenho sem medições que sustentem a estimativa.

---

# 8. OTIMIZAÇÃO INTELIGENTE CONTROLADA

Criar uma funcionalidade central chamada **Otimização Inteligente**.

Ela deverá reunir as recomendações dos demais módulos e organizar as ações em uma lista revisável.

Exemplos:

- Limpar arquivos temporários seguros.
- Esvaziar a Lixeira após confirmação.
- Desativar a inicialização automática de aplicativos selecionados.
- Encerrar aplicativos de terceiros selecionados.
- Revisar serviços opcionais.
- Identificar aplicativos que podem ser desinstalados.
- Liberar espaço de armazenamento.
- Sugerir ajustes de energia compatíveis com o perfil do computador.

Cada ação deverá apresentar:

- O que será feito.
- Por que será feito.
- Evidências que justificam a recomendação.
- Benefício esperado.
- Risco.
- Efeito colateral possível.
- Possibilidade de reversão.
- Requisitos administrativos.
- Estado atual e estado pretendido.

## 8.1 Modalidades

**1. Otimização segura**

Apresenta operações classificadas como baixo risco. Mesmo nessa modalidade, o usuário deverá selecionar e confirmar as ações. “Segura” não significa execução automática.

**2. Otimização personalizada**

O usuário escolhe individualmente as operações que deseja executar.

**3. Otimização avançada**

Apresenta configurações adicionais para usuários experientes, com explicações técnicas, avaliação de dependências e confirmações reforçadas.

Nenhuma modalidade poderá ignorar as regras de autorização, dupla confirmação e registro.

---

# 9. GERENCIAMENTO DE ARMAZENAMENTO

Criar um módulo visual para analisar o espaço ocupado em cada unidade.

Apresentar:

- Capacidade total.
- Espaço utilizado.
- Espaço disponível.
- Distribuição por categorias.
- Pastas que mais ocupam espaço.
- Aplicativos mais pesados.
- Arquivos grandes.
- Diretórios com crescimento elevado, quando houver histórico.
- Tipos de arquivo predominantes.

Criar visualização gráfica de ocupação, semelhante a um analisador de armazenamento.

Permitir navegar pelas pastas e identificar onde estão concentrados os arquivos.

Respeitar permissões de acesso e não tentar contornar restrições do Windows.

Não excluir arquivos diretamente pela análise de armazenamento. Qualquer remoção deverá seguir o fluxo de seleção e dupla confirmação.

---

# 10. RELATÓRIOS E HISTÓRICO

Criar um sistema de relatórios contendo:

- Informações gerais do computador.
- Data e horário da análise.
- Diagnóstico inicial.
- Problemas encontrados.
- Evidências.
- Recomendações.
- Níveis de risco e confiança.
- Ações selecionadas.
- Ações executadas.
- Ações canceladas ou ignoradas.
- Espaço recuperado, medido após a operação.
- Serviços modificados.
- Programas desativados na inicialização.
- Resultado de cada operação.
- Erros encontrados.
- Possibilidades de reversão.

Permitir:

- Consultar histórico dentro do aplicativo.
- Filtrar por data, módulo e tipo de operação.
- Exportar relatórios em PDF.
- Comparar diagnósticos anteriores e posteriores.
- Consultar detalhes de cada alteração.

Distinguir claramente espaço estimado antes da limpeza e espaço efetivamente recuperado depois dela.

---

# 11. SISTEMA DE SEGURANÇA E RESTAURAÇÃO

Este módulo é obrigatório.

Antes de realizar alterações importantes:

- Registrar a configuração original.
- Criar backup das entradas modificadas.
- Registrar data e horário.
- Registrar o tipo de operação.
- Registrar o alvo exato.
- Registrar o estado anterior e o estado posterior.
- Registrar o resultado da operação.
- Disponibilizar reversão individual sempre que tecnicamente possível.

Não depender exclusivamente dos pontos de restauração do Windows, pois podem estar desativados ou indisponíveis.

Implementar mecanismos específicos de backup para:

- Entradas de inicialização.
- Configurações de serviços.
- Configurações de energia modificadas.
- Arquivos enviados à quarentena.
- Outras configurações que o software alterar.

A reversão deverá verificar se o estado atual ainda permite restaurar o estado anterior sem sobrescrever mudanças posteriores feitas pelo usuário ou por outros programas.

Solicitar privilégios administrativos somente quando a operação exigir.

Se não for possível criar backup ou garantir uma reversão razoável para uma operação relevante, informar o usuário e bloquear a execução ou exigir uma justificativa e confirmação reforçada, conforme o risco.

---

# 12. INTELIGÊNCIA ARTIFICIAL PARA DIAGNÓSTICO

Preparar uma arquitetura que permita integrar uma IA futuramente.

A IA poderá:

- Interpretar relatórios de diagnóstico.
- Explicar problemas encontrados.
- Identificar possíveis gargalos.
- Sugerir otimizações.
- Explicar a função de serviços desconhecidos.
- Analisar aplicativos que iniciam com o Windows.
- Organizar recomendações por prioridade.
- Traduzir informações técnicas em explicações objetivas.

A IA não deverá possuir autorização direta para executar comandos administrativos, apagar arquivos ou modificar o sistema.

Ela deverá atuar como mecanismo de análise e recomendação.

A execução continuará sob responsabilidade do motor local de otimização, que deverá validar os alvos e exigir autorização do usuário.

Não enviar dados do computador para serviços externos sem consentimento explícito e informado. A integração com IA deverá ser opcional e respeitar a privacidade.

---

# 13. INTERFACE VISUAL

Criar uma interface moderna, profissional e organizada.

Referências visuais:

- Windows 11.
- Linear.
- Vercel.
- Softwares profissionais de monitoramento de hardware.

## 13.1 Direção visual

- Dark Mode como padrão.
- Layout organizado.
- Sidebar lateral.
- Cards informativos.
- Gráficos modernos.
- Indicadores de desempenho.
- Tabelas com filtros e ordenação.
- Ícones consistentes.
- Animações discretas.
- Feedback visual durante as análises.
- Estados claros de carregamento, sucesso, alerta e erro.
- Tipografia legível e hierarquia visual consistente.

## 13.2 Estrutura da sidebar

1. Dashboard.
2. Análise completa.
3. Processos.
4. Aplicativos instalados.
5. Inicialização.
6. Serviços do Windows.
7. Limpeza inteligente.
8. Armazenamento.
9. Desempenho.
10. Otimização inteligente.
11. Relatórios.
12. Histórico.
13. Configurações.

A interface deverá funcionar adequadamente em diferentes resoluções e escalas de tela.

---

# 14. TECNOLOGIAS E ARQUITETURA

Escolher tecnologias adequadas à criação de uma aplicação desktop integrada ao Windows.

## 14.1 Motor de diagnóstico e operações

Avaliar:

- Python.
- `psutil`.
- WMI / CIM.
- PowerShell para operações específicas.
- PyWin32.
- APIs nativas do Windows, quando necessárias.

O motor deverá separar claramente:

- Coleta de informações.
- Análise e classificação.
- Geração de recomendações.
- Validação de autorização.
- Execução de operações.
- Registro e reversão.

## 14.2 Interface desktop

Avaliar:

- React.
- TypeScript.
- Vite.
- Tailwind CSS.
- Tauri ou Electron.

Comparar Tauri e Electron considerando:

- Integração com recursos do Windows.
- Consumo de RAM e CPU.
- Segurança.
- Facilidade de empacotamento.
- Comunicação com o motor de diagnóstico.
- Manutenção e distribuição.

Escolher a solução mais adequada e justificar tecnicamente a decisão.

## 14.3 Banco de dados

Utilizar SQLite para armazenar localmente:

- Histórico de análises.
- Relatórios.
- Recomendações.
- Configurações.
- Registros de operações.
- Backups de configurações.
- Referências de arquivos em quarentena.

## 14.4 Executável e distribuição

Gerar:

- Aplicação desktop empacotada.
- Instalador para Windows.
- Executável final.
- Atalho de inicialização.
- Processo de atualização documentado, se implementado.

Priorizar Windows 10 e Windows 11 em 64 bits.

O usuário final não deverá precisar instalar Python ou Node.js manualmente.

Documentar requisitos de sistema, permissões e limitações de compatibilidade.

---

# 15. REQUISITOS TÉCNICOS OBRIGATÓRIOS

- Analisar o computador real, sem dados simulados na versão funcional.
- Não utilizar dados mockados para simular funcionalidades concluídas.
- Implementar tratamento de erros.
- Implementar logs locais.
- Evitar operações bloqueantes na interface.
- Utilizar processamento assíncrono quando apropriado.
- Não comprometer o funcionamento do Windows.
- Não realizar alterações sem autorização.
- Verificar permissões antes de executar operações.
- Proteger operações administrativas.
- Implementar mecanismos de reversão.
- Não coletar informações pessoais desnecessárias.
- Não enviar dados do computador para servidores externos por padrão.
- Funcionar offline nas funcionalidades principais.
- Evitar consumo excessivo de CPU e RAM durante as análises.
- Respeitar permissões e mecanismos de proteção do Windows.
- Validar novamente cada alvo imediatamente antes da execução.
- Tratar falhas parciais sem assumir que toda a operação foi concluída.
- Não ocultar erros ou resultados incompletos.
- Não executar comandos arbitrários gerados pela IA.
- Não utilizar scripts genéricos de “debloat” sem análise individual e validação.

---

# 16. FLUXO DE UTILIZAÇÃO

O fluxo principal deverá funcionar assim:

1. O usuário abre o programa.
2. O sistema identifica as informações básicas do computador.
3. O dashboard apresenta os indicadores iniciais.
4. O usuário clica em **Analisar computador**.
5. O software inicia a análise completa, sem modificar o sistema.
6. Cada módulo realiza sua verificação.
7. Os resultados são organizados por categoria.
8. O sistema apresenta problemas e recomendações.
9. O usuário consulta os detalhes e seleciona as operações desejadas.
10. O sistema apresenta a primeira confirmação.
11. O usuário confirma que deseja revisar a execução.
12. O sistema apresenta a segunda tela com a lista exata de alterações.
13. O usuário confirma definitivamente a execução.
14. O software valida novamente os alvos e as permissões.
15. O software realiza somente as operações autorizadas.
16. O histórico registra cada resultado.
17. O usuário consulta o resultado e pode reverter operações compatíveis.

Se o usuário cancelar em qualquer etapa anterior à execução, nenhuma alteração deverá ser realizada.

---

# 17. METODOLOGIA DE DESENVOLVIMENTO

Antes de começar a implementação:

1. Analise os requisitos.
2. Identifique riscos e limitações técnicas do Windows.
3. Defina a arquitetura.
4. Compare e escolha as tecnologias.
5. Estruture a organização de pastas.
6. Defina os módulos e suas responsabilidades.
7. Projete o banco de dados.
8. Defina o sistema de permissões.
9. Defina o mecanismo de dupla confirmação.
10. Planeje backup, quarentena e reversão.
11. Defina a estratégia de testes.

Depois, desenvolva o projeto por etapas.

## Etapas sugeridas

### Fase 1 — Fundação
- Estrutura do projeto.
- Comunicação entre interface e motor.
- Banco de dados local.
- Logs.
- Identificação do hardware e do Windows.

### Fase 2 — Diagnóstico
- Dashboard.
- Monitoramento de CPU, RAM e disco.
- Processos.
- Aplicativos instalados.
- Inicialização.
- Serviços.
- Armazenamento.

### Fase 3 — Recomendações
- Classificação de risco.
- Identificação de arquivos temporários.
- Diagnóstico de gargalos.
- Recomendações individualizadas.
- Relatório de análise.

### Fase 4 — Operações controladas
- Limpeza com pré-visualização.
- Quarentena.
- Gerenciamento de inicialização.
- Gerenciamento de serviços.
- Encerramento controlado de processos.
- Dupla confirmação.
- Backup e reversão.

### Fase 5 — Relatórios e acabamento
- Histórico.
- Exportação PDF.
- Comparação antes e depois.
- Polimento da interface.
- Testes de compatibilidade.

### Fase 6 — Empacotamento
- Build de produção.
- Instalador.
- Testes em Windows 10 e Windows 11.
- Documentação de instalação e uso.

Não tentar implementar todos os módulos de uma vez sem validar a arquitetura e os mecanismos de segurança.

---

# 18. SISTEMA DE AUTORIZAÇÃO E DUPLA CONFIRMAÇÃO

> **REGRA CRÍTICA E INEGOCIÁVEL: o software NUNCA deverá apagar, excluir, desinstalar, desativar, encerrar ou modificar qualquer elemento do computador automaticamente após encontrá-lo durante uma análise.**

A análise e a execução são etapas completamente independentes.

Encontrar um arquivo, serviço, aplicativo ou processo não significa que o usuário autorizou qualquer alteração.

O usuário deverá manter controle total sobre o que será apagado, desativado, encerrado ou modificado.

## 18.1 Primeira confirmação — Seleção das operações

Após concluir a análise, apresentar uma lista detalhada de todos os elementos identificados.

Para cada elemento, apresentar:

- Nome do arquivo, aplicativo, processo ou serviço.
- Localização ou caminho completo.
- Tamanho ou consumo de recursos, quando aplicável.
- Motivo pelo qual foi identificado.
- Evidências utilizadas.
- O que acontecerá caso a operação seja executada.
- Benefício esperado.
- Nível de risco.
- Possíveis efeitos colaterais.
- Possibilidade de reversão.

O usuário deverá selecionar individualmente o que deseja modificar ou excluir.

Disponibilizar:

- Selecionar individualmente.
- Selecionar todos os itens de baixo risco, sem executar.
- Ignorar itens.
- Visualizar detalhes.
- Cancelar operação.

A opção de seleção em massa nunca poderá incluir itens moderados, de alto risco, desconhecidos ou protegidos.

**Nenhuma operação deverá começar nesta etapa.**

## 18.2 Segunda confirmação — Autorização definitiva

Depois que o usuário selecionar os itens, apresentar uma segunda tela de confirmação.

Essa tela deverá funcionar como uma revisão final, exibindo exatamente tudo que será executado.

### Exemplo de confirmação de limpeza

**CONFIRMAÇÃO FINAL DE LIMPEZA**

Você selecionou os seguintes itens:

| Item | Espaço estimado | Operação |
|---|---:|---|
| Arquivos temporários do usuário | 850 MB | Remover |
| Cache de aplicativos | 320 MB | Remover |
| Logs antigos identificados | 45 MB | Remover |

Espaço potencialmente recuperável: **1,19 GB**.

Antes de continuar, exibir:

> Esta operação afetará exclusivamente os itens listados. Verifique os caminhos e as categorias antes de continuar. A remoção poderá ser permanente quando a quarentena não for aplicável.

Disponibilizar botões separados e claros:

- **VOLTAR / CANCELAR**
- **CONFIRMAR E EXECUTAR**

Somente após clicar em **CONFIRMAR E EXECUTAR** a operação poderá começar.

Não considerar como autorização:
- Abrir o módulo.
- Iniciar uma análise.
- Selecionar um item.
- Marcar uma caixa.
- Clicar em “Selecionar todos”.
- Abrir detalhes.
- Fechar uma janela.
- Pressionar Enter acidentalmente em um contexto inadequado.

A autorização definitiva deve corresponder exatamente à lista apresentada na revisão final.

## 18.3 Regras específicas por tipo de operação

### Limpeza de arquivos

1. Primeira confirmação: selecionar os arquivos ou categorias.
2. Segunda confirmação: revisar os caminhos, quantidades, tamanhos e autorizar a operação.
3. Remover somente os itens autorizados.
4. Não incluir arquivos adicionais encontrados durante a execução sem nova autorização.
5. Utilizar quarentena quando tecnicamente apropriado.

### Desativação de serviços

1. Primeira confirmação: selecionar o serviço.
2. Segunda confirmação: apresentar dependências, estado atual, tipo de inicialização e consequências, solicitando autorização definitiva.
3. Registrar a configuração original.
4. Não alterar outros serviços ou dependências sem autorização específica.

### Desativação de inicialização

1. Primeira confirmação: selecionar os aplicativos ou entradas.
2. Segunda confirmação: apresentar a origem e o efeito da alteração.
3. Confirmar a mudança.
4. Permitir reativação posteriormente.

### Desinstalação de aplicativos

1. Solicitar confirmação da escolha do aplicativo.
2. Apresentar nome, fabricante e método de desinstalação.
3. Solicitar confirmação definitiva antes de iniciar o desinstalador.
4. Utilizar o desinstalador oficial ou mecanismo suportado pelo Windows.
5. Não remover pastas residuais automaticamente após a desinstalação.
6. Qualquer remoção residual deverá passar por análise, seleção e dupla confirmação próprias.

### Encerramento de processos

1. Solicitar autorização para selecionar o processo.
2. Na confirmação final, apresentar nome, PID, caminho e consumo atual.
3. Revalidar a identidade do processo antes de encerrar.
4. Bloquear processos críticos ou protegidos do Windows.
5. Não encerrar processos desconhecidos automaticamente.

### Outras alterações

Qualquer operação que altere configurações, permissões, arquivos, serviços, inicialização, energia ou comportamento do Windows deverá seguir o mesmo princípio de autorização explícita e confirmação final.

Operações de alto risco poderão exigir confirmação reforçada, como digitação do nome do item ou uma frase de confirmação. Essa etapa adicional não substitui as duas confirmações anteriores.

## 18.4 Proteção contra execuções acidentais

Implementar obrigatoriamente:

- Nenhuma exclusão automática durante a análise.
- Nenhuma otimização automática ao abrir o programa.
- Nenhuma execução apenas por selecionar um item.
- Nenhuma execução apenas por clicar em “Analisar”.
- Nenhuma execução ao abrir uma categoria.
- Botões de confirmação separados.
- Cancelamento disponível antes da execução.
- Registro de todas as operações.
- Revalidação dos alvos imediatamente antes da execução.
- Proteção contra mudanças entre análise e execução.
- Bloqueio de operações quando o alvo não puder ser identificado com segurança.
- Nenhuma ampliação silenciosa da lista autorizada.

Se arquivos, processos ou configurações tiverem mudado entre a análise e a execução, o sistema deverá revalidá-los e solicitar nova autorização quando necessário.

Se o conteúdo ou o alvo não corresponder ao que foi exibido na confirmação final, cancelar a operação correspondente e informar o usuário.

## 18.5 Princípio fundamental

O fluxo obrigatório será:

**ANALISAR → IDENTIFICAR → APRESENTAR RESULTADOS → SELECIONAR → PRIMEIRA CONFIRMAÇÃO → REVISÃO FINAL → SEGUNDA CONFIRMAÇÃO → VALIDAR ALVOS → EXECUTAR → REGISTRAR RESULTADO.**

É expressamente proibido interpretar uma análise como autorização para modificar o computador.

---

# 19. TESTES E CRITÉRIOS DE ACEITAÇÃO

Criar testes automatizados e testes manuais para validar a segurança e a confiabilidade do software.

## 19.1 Testes obrigatórios

- A análise não modifica arquivos ou configurações.
- Abrir o aplicativo não executa limpeza.
- Clicar em analisar não executa otimização.
- Selecionar itens não executa operações.
- Cancelar a primeira confirmação não altera o sistema.
- Cancelar a segunda confirmação não altera o sistema.
- Somente a autorização definitiva permite executar a operação.
- A execução afeta exclusivamente os alvos autorizados.
- A ferramenta não remove arquivos pessoais.
- A ferramenta bloqueia alvos protegidos.
- A ferramenta revalida os alvos antes da execução.
- O histórico registra sucesso, falha e cancelamento.
- A reversão restaura configurações quando possível.
- A quarentena permite restaurar arquivos compatíveis.
- Falhas parciais são apresentadas corretamente.
- A aplicação funciona sem privilégios administrativos para as funções que não precisam deles.

## 19.2 Critérios para considerar um módulo concluído

Um módulo só poderá ser considerado funcional quando:

1. Coletar dados reais do Windows.
2. Apresentar os resultados corretamente.
3. Tratar permissões insuficientes.
4. Tratar erros e dados indisponíveis.
5. Ter testes apropriados.
6. Não executar operações não autorizadas.
7. Registrar suas operações, quando aplicável.
8. Ter documentação de funcionamento e limitações.

Não declarar o projeto concluído se houver botões fictícios, dados simulados ou funcionalidades críticas sem implementação.

---

# 20. RESULTADO ESPERADO

Quero um software profissional de diagnóstico, limpeza e otimização de computadores Windows, capaz de:

- Analisar profundamente o sistema.
- Identificar processos e aplicativos.
- Avaliar programas em segundo plano.
- Revisar serviços do Windows.
- Identificar arquivos temporários.
- Analisar o armazenamento.
- Identificar gargalos de desempenho.
- Apresentar recomendações individualizadas.
- Executar operações autorizadas.
- Gerar relatórios.
- Registrar histórico.
- Reverter alterações compatíveis.

O foco é oferecer uma ferramenta que possa ser utilizada em diferentes computadores e notebooks, com diagnósticos individualizados e otimizações adequadas à configuração de cada máquina.

## Prioridades absolutas

1. Segurança do Windows.
2. Precisão do diagnóstico.
3. Controle total do usuário.
4. Dupla confirmação para operações de alteração ou exclusão.
5. Reversibilidade e rastreabilidade.
6. Funcionalidades reais.
7. Desempenho da aplicação.
8. Interface profissional.
9. Facilidade de instalação e utilização.

**Não priorize quantidade de funcionalidades em detrimento da segurança. É preferível apresentar uma recomendação como inconclusiva e não executar uma operação do que realizar uma alteração sem evidência suficiente.**

Comece pela arquitetura e pelo motor de diagnóstico. Valide a coleta de dados e os mecanismos de segurança antes de implementar operações de limpeza e otimização.
