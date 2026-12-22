# Instalação, atualização e desinstalação

## Requisitos

- Windows 10 ou 11, 64 bits.
- Microsoft Edge **WebView2 Runtime** (já vem no Windows 11 e nas versões atualizadas do Windows 10). Se
  faltar, o instalador avisa e oferece abrir a página oficial da Microsoft; ele não baixa nada sozinho.
- Não é preciso instalar Python nem Node.js.

## Instalar

1. Execute `WindowsOptimizerPro-Setup-<versão>.exe`.
2. O Windows pede permissão de administrador **uma vez**: o aplicativo é instalado em
   `C:\Program Files\Windows Optimizer Pro`.
3. Opcional: marque "Criar atalho na Área de Trabalho". O atalho do Menu Iniciar é sempre criado.
4. No fim, "Abrir o Windows Optimizer Pro" abre o aplicativo como **usuário comum**.

Por que em Arquivos de Programas: quando você aprova uma operação que exige administrador, o aplicativo abre
o próprio `WindowsOptimizerPro.exe` com o UAC. Nessa pasta, só um administrador consegue trocar esse arquivo.

**Aviso do Windows (SmartScreen):** o instalador não tem assinatura digital de código. O Windows pode mostrar
"O Windows protegeu o computador" / "Editor desconhecido". Para continuar: "Mais informações" → "Executar
assim mesmo". No UAC, o editor também aparece como desconhecido.

Instalação silenciosa (administradores): `WindowsOptimizerPro-Setup-<versão>.exe /VERYSILENT /NORESTART`.

## Usar

Abra pelo Menu Iniciar. Analisar nunca altera nada; qualquer mudança exige sua seleção e dupla
confirmação. Veja o [README](../README.md) para o que cada tela faz e [LIMITACOES.md](LIMITACOES.md) para os
limites de cada módulo.

## Onde ficam os dados

`%LOCALAPPDATA%\WindowsOptimizerPro` (por usuário do Windows):

- `wop.db`: análises, relatórios, histórico de alterações, configurações;
- `quarantine\`: arquivos que a Limpeza moveu e que ainda podem ser restaurados;
- `logs\`: registros do aplicativo.

Nada é enviado para a internet, com uma exceção: ao clicar em "Verificar atualizações" na tela Drivers, o
Windows Update do próprio Windows consulta a Microsoft. Em Configurações → "Abrir pasta de dados" você chega a essa pasta.

## Atualizar

Instale a versão nova **por cima**, do mesmo jeito. Se o aplicativo estiver aberto, o instalador o fecha
antes de trocar os arquivos. Os dados não são tocados; o banco é atualizado automaticamente na primeira
abertura da versão nova.

## Desinstalar

Configurações do Windows → Aplicativos → "Windows Optimizer Pro" → Desinstalar (o próprio aplicativo não se
desinstala).

No fim, o desinstalador pergunta se também deve **apagar os dados**. A resposta padrão é **Não**:

- **Não** (recomendado se pretende instalar de novo): histórico, relatórios e quarentena ficam na pasta de
  dados.
- **Sim**: apaga a pasta de dados. Arquivos que estavam na **quarentena não poderão mais ser restaurados**.
  Se quiser, restaure ou esvazie a quarentena na tela Limpeza antes.

A desinstalação silenciosa (`unins000.exe /VERYSILENT`) nunca apaga os dados.

## Gerar o instalador (desenvolvimento)

```powershell
winget install JRSoftware.InnoSetup                                          # uma vez
powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Installer      # executável + instalador
```

Saída: `packaging\Output\WindowsOptimizerPro-Setup-<versão>.exe`. A versão vem de
`engine\wop_engine\__init__.py`.

Se o logo da JK Systems mudar, troque `packaging\brand\jk-systems-logo.png` e gere de novo as imagens antes do
build:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\brand\make_brand.ps1   # ícone, interface, relatórios, instalador
engine\.venv\Scripts\python.exe packaging\make_icon.py                     # monta packaging\wop.ico
```
