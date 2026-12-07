# Monitor de Preços (Playwright + SQLite)

CLI e GUI em Python que consultam as ofertas de um produto no Buscapé e no Zoom, gravam o histórico de preços em SQLite e classificam o preço atual pela média dos últimos 180 dias.

## Problema Resolvido e Diferencial

Comparar o preço de um produto entre lojas e decidir se a oferta atual é boa exige abrir cada comparador, localizar as ofertas e lembrar os preços de semanas anteriores. Sem um registro local, cada consulta começa do zero: não há como comparar o preço de hoje com as observações anteriores sem repetir a pesquisa manual.

O projeto automatiza essa coleta. Um Chromium headless (Playwright) lê as ofertas e a série de preços dos últimos 180 dias, grava tudo em SQLite, remove outliers pelo critério IQR e gera o relatório no terminal, em PNG e em TXT. Ao final, o usuário vê o menor preço atual, o menor preço e a média do período, e um veredito: "Bom momento para compra" ou "Acima da média".

Diferencial: a análise é determinística. Não há LLM, API paga ou chave de API. A coleta é feita por navegação, a análise é estatística (quartis, IQR, média) e os dados ficam em `data/precos.db`, na máquina do usuário. A heurística de prós e contras é a única parte baseada em regras de texto; ela é descrita como tal na seção de limitações.

## Arquitetura

```mermaid
flowchart LR
    U["Usuário"] --> CLI["main.py (CLI)"]
    U --> GUI["gui.py (customtkinter)"]
    CLI --> SVC["src/service.py (núcleo)"]
    GUI -->|"thread + queue"| SVC
    SVC -->|"SCRAPERS[fonte]"| BUS["scrapers/buscape.py (Playwright)"]
    SVC -->|"SCRAPERS[fonte]"| ZOO["scrapers/zoom.py"]
    ZOO -->|"herda, troca base_url"| BUS
    BUS -.->|"herda"| BASE["scrapers/base.py (BaseScraper, modelos)"]
    BUS -->|"funções puras"| INS["src/insights.py"]
    BUS -->|"Chromium headless"| WEB[("Buscapé e Zoom (páginas e XHR de histórico)")]
    SVC -->|"salvar_resultado / historico_produto"| DB[("SQLite data/precos.db")]
    SVC -->|"analisar(historico, preço)"| ANA["src/analyzer.py (180 dias, IQR)"]
    SVC -->|"gerar_png / gerar_txt"| REP["src/reporter.py (rich, matplotlib Agg)"]
    REP --> OUT[/"reports/ (PNG e TXT)"/]
    DB -->|"carregar_ultima_coleta (sem acesso ao site)"| SVC
```

Fluxo de uma busca (`src/service.py`, função `executar_busca`):

1. `main.py` ou `gui.py` chama o serviço. A GUI executa a busca em thread separada e recebe as mensagens de status por `queue.Queue`.
2. O scraper escolhido abre o Chromium, pesquisa, seleciona o produto mais relevante (ou usa a URL informada), extrai as ofertas do DOM e os detalhes do JSON embutido (`__NEXT_DATA__`). Em seguida clica em "6 meses" e captura a resposta JSON do histórico. Se a captura falhar, usa o histórico embutido na página, que cobre um período menor.
3. `database.salvar_resultado` grava produto, nova coleta, ofertas e histórico.
4. `analyzer.analisar` lê do banco os pontos dos últimos 180 dias, remove outliers por IQR e calcula mínimo, máximo, média e status.
5. `reporter` gera o PNG (somente se houver histórico), o TXT e a saída de terminal.

Modo `ambos` (`--fonte ambos`): `_em_paralelo` usa um `ThreadPoolExecutor` com um worker por site, e cada scraper abre o próprio navegador. Se um site falhar, o resultado do outro é usado e um aviso é exibido. Deduplicação: candidatos pelo caminho da URL; ofertas pela chave (loja, preço à vista, preço parcelado), mantendo N cópias quando um site lista N ofertas idênticas; histórico pela data.

Banco de dados: a tabela `historico` tem chave `(produto_id, data)`, então regravar no mesmo dia substitui o valor e não duplica o registro. O menor preço do dia só é inserido se a data ainda não existir. `produtos` é único por `(slug, fonte)`, e cada coleta é uma linha em `coletas` com suas ofertas. A migração é automática e idempotente: a cada conexão o schema é criado com `CREATE TABLE IF NOT EXISTS`, e se a coluna `produtos.extras` não existir (banco criado antes dos detalhes do produto) ela é adicionada com `ALTER TABLE`.

`src/insights.py` concentra as funções puras de ficha técnica, destaques (dimensões, voltagem, energia), prós e contras. Quando a página não tem ficha, `destaques_dos_titulos` lê medidas, voltagem e selo de energia no título do produto e das ofertas, e marca o valor como "informado no título".

## Stack

- **Python 3.9+** (mínimo declarado pelos scripts de instalação; validado na publicação com Python 3.14.10)
- **playwright** `>=1.40`: automação do Chromium (API síncrona)
- **playwright-stealth** `>=2.0`: aplica a API `Stealth().apply_stealth_sync` ao contexto do navegador
- **rich** `>=13.0`: tabelas e saída formatada no terminal
- **matplotlib** `>=3.7`: gráfico PNG, com backend `Agg` (sem display)
- **pandas** `>=2.0`: listado em `requirements.txt`; nenhum módulo do projeto o importa
- **pydantic** `>=2.0`: modelos de `Loja`, `PontoHistorico`, `Candidato` e `ResultadoProduto`
- **customtkinter** `>=5.2.1`: interface desktop
- **Pillow** `>=9.0`: imagem exibida na GUI
- **sqlite3** (biblioteca padrão): persistência em `data/precos.db`
- **Sistemas-alvo:** buscape.com.br e zoom.com.br (páginas renderizadas, JSON `__NEXT_DATA__` e endpoint de histórico do Zoom)

Versões resolvidas na validação da publicação: playwright 1.65.3, playwright-stealth 2.0.3, rich 15.0.0, matplotlib 3.11.2, pandas 3.1.2, pydantic 2.14.4, customtkinter 6.0.0, Pillow 13.0.0.

## Pré-requisitos

- **Sistema operacional:** Windows 11 (único sistema em que a instalação e a execução foram verificadas). Linux (Debian/Ubuntu) é suportado pelo launcher `iniciar_monitor_precos.sh`, mas a verificação feita foi apenas de sintaxe do script.
- **Python 3.9+** com `pip` e o módulo `venv`. No Windows, o launcher procura `py -3`, `python` ou `python3`, nessa ordem. Ele não instala o Python.
- **Tk (Linux):** `python3-tk`, obrigatório para a GUI.
- **Ambiente gráfico:** necessário para a GUI. A CLI (headless por padrão) não precisa de display.
- **Internet:** acesso a buscape.com.br e zoom.com.br durante a coleta, e ao servidor de download do Playwright durante a instalação do Chromium.
- **Permissões:** os scripts do Windows não executam nada com elevação de privilégio. No Linux, `sudo` é necessário apenas para instalar pacotes do sistema.
- **Variáveis de ambiente:** nenhuma. O projeto não lê variáveis de ambiente e não possui `.env.example`. A configuração fica em `src/config.py` (timeouts, limite padrão de lojas, User-Agents, palavras de exclusão e caminhos).

## Como Executar

### Instalação no Windows

```powershell
git clone https://github.com/rafaeldevnetwork/price-tracker-playwright
cd price-tracker-playwright
```

Na primeira execução, dê duplo clique em `Iniciar_Monitor_Precos.vbs` (sem janela de console) ou em `Iniciar_Monitor_Precos.bat` (com console visível). Para preparar o ambiente sem abrir a GUI:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_windows.ps1
```

O que cada arquivo faz:

- **`Iniciar_Monitor_Precos.vbs`**: se `.venv\Scripts\pythonw.exe` existir, chama o `.bat` com `/silent` em janela oculta. Se não existir, chama o `.bat` em janela visível para mostrar o progresso do setup.
- **`Iniciar_Monitor_Precos.bat`**: entra na pasta do próprio arquivo. Se o `.venv` não existir ou se `import customtkinter, PIL, playwright, src.service` falhar, executa `setup_windows.ps1`. Depois abre `gui.py` com `pythonw.exe`, sem console. Em caso de erro, mostra a mensagem e aguarda uma tecla (`pause`); com `/silent`, exibe uma caixa de diálogo.
- **`setup_windows.ps1`**: localiza um Python 3.9+, remove o `.venv` se ele não responder (caso de projeto copiado de outro computador) e executa `setup_env.py`.
- **`setup_env.py`**: cria o `.venv` se faltar, executa `pip install -r requirements.txt` e depois `python -m playwright install chromium`, que baixa o Chromium usado pelo Playwright.

Para abrir a GUI depois da instalação, use o `.vbs` ou o `.bat`. Para ver o traceback de um erro, rode `.venv\Scripts\python.exe gui.py` no terminal, porque `pythonw` não exibe erros.

### Instalação no Linux

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-tk
git clone https://github.com/rafaeldevnetwork/price-tracker-playwright
cd price-tracker-playwright
chmod +x iniciar_monitor_precos.sh
./iniciar_monitor_precos.sh
```

O launcher `iniciar_monitor_precos.sh` executa `setup_env.py` com `python3` se `.venv/bin/python` não existir ou não importar as dependências. Depois verifica `import tkinter`; se faltar, mostra `sudo apt install python3-tk` e encerra. Por fim, executa `gui.py`.

Se o Chromium reclamar de bibliotecas do sistema ausentes, instale-as com:

```bash
.venv/bin/python -m playwright install-deps chromium   # requer sudo
```

O pacote `python3-venv` é citado aqui porque o `setup_env.py` cria o ambiente com o módulo `venv`; essa dependência não foi verificada em um Debian/Ubuntu durante a validação.

### Execução pela linha de comando

No Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe main.py "Monitor Dell 27 4K"
.\.venv\Scripts\python.exe main.py --produto "Monitor Dell 27 4K" --fonte ambos --limite-lojas 5
.\.venv\Scripts\python.exe main.py "Geladeira 400L" --escolher
.\.venv\Scripts\python.exe main.py "Monitor Dell 27 4K" --no-headless
.\.venv\Scripts\python.exe main.py --help
```

No Linux:

```bash
.venv/bin/python main.py "Monitor Dell 27 4K"
```

Argumentos aceitos (conferidos em `main.py`):

| Argumento | Descrição |
|-----------|-----------|
| `produto` (posicional) ou `--produto` | Nome do produto. Obrigatório; sem ele, o programa encerra com erro de uso. |
| `--fonte {buscape,zoom,ambos}` | Site consultado. Padrão: `buscape`. `ambos` consulta os dois em paralelo. |
| `--headless` / `--no-headless` | Padrão: headless. `--no-headless` abre o navegador visível, útil para depuração. |
| `--limite-lojas N` | Padrão: 10. Limita as lojas exibidas e usadas no relatório. O banco grava todas as ofertas coletadas. |
| `--escolher` | Em buscas genéricas, lista até 10 produtos e pede o número no terminal. Sem terminal interativo, usa o primeiro. |

Códigos de saída: `0` sucesso; `2` erro esperado (bloqueio, produto não encontrado, timeout) ou erro de uso; `1` erro inesperado.

### Execução pela interface gráfica

Use os launchers (`.vbs`/`.bat` no Windows, `iniciar_monitor_precos.sh` no Linux) ou execute `gui.py` com o Python do `.venv`. Na tela, informe o produto e pressione Enter. As opções são: modo visível/depuração, site (Buscapé, Zoom ou Ambos) e limite de lojas.

- O painel mostra o menor preço atual, o menor preço e a média em 6 meses, e o veredito.
- A lista de lojas tem os botões "Abrir Oferta" e "Copiar Link".
- As abas mostram o gráfico de histórico e os detalhes (avaliação, características, prós e contras, ficha técnica).
- "Buscas anteriores" reabre uma busca salva a partir de `data/precos.db`, sem acessar o site.
- "Abrir pasta reports/" abre a pasta de relatórios no sistema operacional.

### Arquivos gerados

Todos são criados localmente e ignorados pelo Git (`.gitignore`). As pastas `data/` e `reports/` são versionadas apenas com `.gitkeep`.

- `data/precos.db`: banco SQLite com as tabelas `produtos`, `coletas`, `ofertas` e `historico`.
- `data/debug/`: captura de tela e HTML salvos quando uma execução falha (bloqueio, timeout ou página sem ofertas).
- `reports/<slug>_historico.png`: gráfico de histórico, com a média e o preço atual. Não é gerado quando não há histórico.
- `reports/<slug>_resumo.txt`: resumo em UTF-8 com lojas, preços, avaliação e estatísticas.

O sufixo do nome muda conforme a fonte: `_zoom` para `--fonte zoom` e `_ambos` para `--fonte ambos`, para que relatórios de fontes diferentes não se sobrescrevam.

## Estrutura de Pastas

```text
price-tracker-playwright/
├── main.py                    # CLI (argparse)
├── gui.py                     # interface desktop (customtkinter)
├── setup_env.py               # cria .venv, instala dependências, baixa o Chromium
├── setup_windows.ps1          # setup no Windows (chamado pelos launchers)
├── Iniciar_Monitor_Precos.bat # launcher Windows (com console)
├── Iniciar_Monitor_Precos.vbs # launcher Windows (sem console)
├── iniciar_monitor_precos.sh  # launcher Linux
├── requirements.txt
├── LICENSE
├── CLAUDE.md                  # instruções para agentes de código
├── data/
│   └── .gitkeep               # precos.db e debug/ são gerados localmente
├── reports/
│   └── .gitkeep               # PNG e TXT são gerados localmente
└── src/
    ├── config.py              # timeouts, limites, User-Agents, caminhos
    ├── service.py             # núcleo: busca -> banco -> análise -> relatório
    ├── database.py            # SQLite: schema, gravação, migração
    ├── analyzer.py            # janela de 180 dias, IQR, status
    ├── insights.py            # ficha técnica, prós e contras, medidas nos títulos
    ├── reporter.py            # terminal (rich), PNG (matplotlib), TXT
    └── scrapers/
        ├── __init__.py        # registro SCRAPERS
        ├── base.py            # BaseScraper, modelos pydantic, slugify, parse_preco
        ├── buscape.py         # scraper do Buscapé e todos os seletores
        └── zoom.py            # scraper do Zoom (herda do Buscapé)
```

Os seletores CSS, textos de botões, padrões de URL da API e expressões regulares do scraper ficam no topo de `src/scrapers/buscape.py`. Para adaptar o projeto a mudanças de layout, edite somente essas constantes.

## Testes e Validação

O repositório não inclui suíte de testes nem comando de teste.

A validação feita durante a publicação (Windows 11, Python 3.14.10) incluiu:

- instalação do `requirements.txt` em um `.venv` isolado, com compilação dos módulos e importação dos 11 módulos internos sem efeitos colaterais;
- execução de `main.py --help` e verificação do código de saída quando o produto não é informado;
- 33 verificações offline e sintéticas, executadas fora do repositório, com rede bloqueada: insights (ficha, prós e contras, medidas nos títulos), analyzer (limites do IQR e janela de 180 dias), `slugify` e `parse_preco`, deduplicação e migração do banco, reporter (PNG e TXT com backend Agg) e service com scrapers simulados (execução paralela, deduplicação, falha parcial de um site).

Essas verificações não estão no repositório e não são reproduzidas por um comando do projeto. Navegação real contra os sites e abertura da janela da GUI não foram executadas.

## Uso Responsável e Limitações

**Uso.** O projeto foi pensado para acompanhamento pessoal e educacional de preços. Antes de qualquer uso recorrente ou automatizado, leia os termos de uso de buscape.com.br e zoom.com.br.

**Taxa de requisições.** O código não consulta `robots.txt` e não implementa limite de taxa entre execuções. Uma execução pode fazer mais de uma busca: se a pesquisa não retorna produtos relevantes, o scraper tenta variantes da consulta. Por isso, o uso deve ser espaçado: evite repetir buscas em laço, não agende execuções com alta frequência e não faça coleta em massa.

**Navegador e detecção de automação.** O projeto usa `playwright-stealth`, que aplica scripts de inicialização ao contexto do navegador para reduzir sinais típicos de automação. Além disso, usa `--disable-blink-features=AutomationControlled`, escolhe um entre dois User-Agents de Chrome 131 (Windows ou Linux) a cada execução e define locale pt-BR e fuso America/Sao_Paulo. Isso reduz bloqueios acidentais; não autoriza a coleta. O projeto não resolve CAPTCHA: ao detectar bloqueio pelo texto da página, interrompe a execução com erro e salva captura em `data/debug/`.

**Dados.** Os dados ficam no computador do usuário. Não redistribua o banco nem os relatórios como base de dados de terceiros.

**Execução dos launchers no Windows.** Os launchers chamam o PowerShell com `-ExecutionPolicy Bypass` (no `.bat`, na linha que executa `setup_windows.ps1`, e nas instruções de execução manual). Esse parâmetro vale somente para o processo do PowerShell iniciado e não altera a política salva no Windows. Ele existe porque a política padrão impede a execução de scripts `.ps1` sem assinatura. Antes de executar, abra os arquivos em um editor de texto. `Iniciar_Monitor_Precos.bat`, `Iniciar_Monitor_Precos.vbs`, `setup_windows.ps1` e `setup_env.py` são texto puro. O `setup_windows.ps1` executa `pip install` e baixa o Chromium; ele não solicita elevação de privilégio.

**Limitações conhecidas:**

- **Scraping real não validado.** A validação da publicação não executou a coleta contra os sites reais; as verificações foram offline, com scrapers simulados. Mudanças de layout podem quebrar os seletores sem aviso prévio.
- **Dependência do HTML e de endpoints.** A coleta depende de atributos `data-testid`, do JSON `__NEXT_DATA__` e da resposta de histórico do Zoom. Quando o histórico de 180 dias não é capturado, o fallback usa o histórico embutido na página, com janela menor; o analyzer avisa quando a cobertura é inferior a 80% do período.
- **Heurística de prós e contras.** A análise é feita por substring de palavras-chave, sobre até 10 comentários da página. Há falsos positivos: por exemplo, "Bateria excelente" também gera o aspecto "Desempenho / velocidade", porque "lent" está contido em "excelente". A nota também pode aparecer com ponto decimal em um item (ex.: "4.8/5") e com vírgula em outros.
- **Classe de energia.** Em medidas nos títulos, "Classe A+++" é exibida como "Classe A".
- **Fins de linha do TXT.** O arquivo de resumo usa a quebra de linha do sistema: CRLF no Windows e LF no Linux.
- **Dependências não utilizadas.** `pandas` está em `requirements.txt`, mas nenhum módulo o importa. Ele permanece na lista por decisão do autor, não por necessidade do código.
- **Mínimos de versão parcialmente verificados.** Foram validados os mínimos de playwright 1.40.0, playwright-stealth 2.0.0, rich 13.0.0 e customtkinter 5.2.1. Para customtkinter 5.2.0, a importação falha em Python 3.12 ou superior (ausência do `distutils`), por isso o piso foi elevado para 5.2.1. Os mínimos de matplotlib, pandas, Pillow e pydantic não foram verificados, porque não há wheels para Python 3.14 nessas versões.
- **Linters não executados.** Não foram rodados ruff, flake8, black, mypy, shellcheck, shfmt nem PSScriptAnalyzer, pois não estavam instalados no ambiente de validação.
- **Launcher Linux não executado.** O `iniciar_monitor_precos.sh` foi verificado apenas por sintaxe (`bash -n`).
- **Produtos sem ficha técnica.** Quando a página não publica ficha técnica (comum em móveis e marketplace), o relatório informa a ausência do dado em vez de inferi-lo. Medidas, voltagem e energia só aparecem se citadas nos títulos, e são rotuladas como tal.

## Licença

Distribuído sob a licença MIT. Veja o arquivo [`LICENSE`](LICENSE).
