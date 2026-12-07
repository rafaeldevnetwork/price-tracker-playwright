# Monitor de Preços (Playwright + SQLite)

CLI em Python que pesquisa um produto no Buscapé, extrai ofertas atuais e o histórico de
180 dias, grava em SQLite e gera relatório (terminal `rich`, PNG e TXT). Sem APIs pagas/LLMs.

## Arquitetura
```
main.py                  CLI (argparse); usa src/service.py
gui.py                   interface desktop (customtkinter + Pillow); usa src/service.py
src/service.py           núcleo compartilhado: scraper -> DB -> analyzer -> reporter
setup_env.py             cria .venv (Windows/Linux), instala deps, baixa Chromium
src/config.py            timeouts, user-agents, palavras de exclusão, caminhos (pathlib)
src/database.py          SQLite: produtos, coletas, ofertas, historico (data/precos.db)
src/analyzer.py          janela de 180 dias, outliers (IQR), min/max/média, status
src/reporter.py          rich + PNG (matplotlib Agg) + TXT UTF-8 (reports/)
src/scrapers/base.py     BaseScraper (abstrata), modelos pydantic, slugify, parse_preco
src/scrapers/buscape.py  scraper Buscapé; TODOS os seletores no topo do arquivo
src/scrapers/__init__.py registro SCRAPERS (adicione novos scrapers aqui)
```
Fluxo: busca -> escolhe card mais relevante (filtro negativo de acessórios) -> página do
produto -> ofertas (DOM) -> clica "6 meses" e intercepta a XHR
`api-v1.zoom.com.br/restql/run-query/sherlock/product_price_history/...?period=months&amount=6`
(JSON `result[]` com `date`/`price`) -> fallback: `__NEXT_DATA__` (~40 dias).

## Interface gráfica (customtkinter)
Iniciar: `python gui.py` (ou `.\.venv\Scripts\python.exe gui.py` no Windows, `.venv/bin/python gui.py` no Linux;
no Linux pode ser preciso instalar `python3-tk`).
- `gui.py` e `main.py` compartilham o núcleo `src/service.py` (`executar_busca`, `carregar_do_banco`);
  nunca coloque lógica de scraping/DB/análise dentro do `gui.py`.
- O scraping roda em `threading.Thread`; a thread só envia mensagens por `queue.Queue` e a janela
  as consome com `after()`. Nunca mexa em widgets a partir da thread.
- Etapas exibidas na barra de status vêm de `BaseScraper._status()` (callback `on_status`).
- "Buscas anteriores" reabre dados do `data/precos.db` sem acessar o site.

## Inicializadores (duplo clique)
- **Windows:** `Iniciar_Monitor_Precos.vbs` (recomendado: nenhuma janela de console) ou
  `Iniciar_Monitor_Precos.bat` (pisca um console por instantes e fecha). Ambos funcionam de qualquer
  pasta/atalho (`cd /d "%~dp0"`) e abrem `gui.py` com `.venv\Scripts\pythonw.exe`.
  - Se o `.venv` não existe ou está quebrado (ex.: projeto copiado para outro PC), o launcher roda
    `setup_windows.ps1` automaticamente (cria `.venv`, instala `requirements.txt`, baixa o Chromium via
    `setup_env.py`). Requer Python 3.9+ no PATH. Também dá para rodar `setup_windows.ps1` manualmente
    (botão direito > Executar com PowerShell).
  - Erro crítico: o `.bat` mostra a mensagem e dá `pause`; via `.vbs`/`/silent` aparece uma caixa de aviso.
    Para ver o traceback: `.venv\Scripts\python.exe gui.py` no terminal (o `pythonw` não exibe erros).
  - **Atalho na Área de Trabalho:** botão direito em `Iniciar_Monitor_Precos.vbs` > *Enviar para* >
    *Área de trabalho (criar atalho)*. Opcional: propriedades do atalho > *Alterar ícone*.
- **Linux:** `chmod +x iniciar_monitor_precos.sh` (uma vez) e `./iniciar_monitor_precos.sh`; cria o
  `.venv` se faltar e exige `python3-tk`. Arquivos `.bat/.vbs` devem permanecer com final de linha CRLF
  e o `.sh` com LF.

## Detalhes do produto (avaliação, dimensões, voltagem, energia, prós/contras)
- `src/insights.py` (funções puras, sem dependência do site): `achatar_ficha`, `destaques_da_ficha`,
  `pros_e_contras`. O scraper só lê o JSON embutido `__NEXT_DATA__` (`products.product`: `rating`,
  `countOfComments`, `attributes` com `unit`, `comments`) em `_extrair_detalhes()`.
- Dimensões/voltagem/energia são achadas por regex no NOME do atributo (`RE_DIM`, `RE_VOLT`,
  `RE_ENERGIA`); só aparecem quando o produto tem esses atributos na ficha.
- O site NÃO publica prós/contras: são derivados dos ~10 comentários carregados na página, por
  léxico de palavras (`POS`, `NEG`, `ASPECTOS`) com tratamento simples de negação. É heurística;
  ajuste as listas em `insights.py`. A nota alta/baixa também gera um pró/contra.
- Persistência: coluna `produtos.extras` (JSON; migração automática de bancos antigos).
- O site às vezes rotula em "cm" medidas de aparelhos pequenos; `_corrigir_unidade_dim` troca para
  "mm" quando o peso está em gramas.

## Fontes (scrapers)
`buscape` (padrão) e `zoom` (`--fonte zoom` na CLI; seletor "Site" na GUI). O Zoom é do mesmo grupo e
usa a mesma plataforma (mesmos `data-testid`, mesma API de histórico), então `src/scrapers/zoom.py`
só herda de `BuscapeScraper` trocando `base_url`; os seletores ficam em `buscape.py`. Se o Zoom
divergir, sobrescreva os métodos/constantes em `zoom.py`. Dados e relatórios ficam separados por
fonte (`<slug>_zoom_historico.png`; banco com chave slug+fonte). Os dois sites compartilham catálogo e
ofertas, então os preços tendem a ser idênticos; a diferença está nos links (`zoom.com.br/lead...`).
Atenção: o regex do histórico (`RE_HISTORY_API`) é aplicado só ao PATH da URL (analytics traz
`price_history` na query).

## Produtos sem ficha técnica/avaliações (móveis, marketplace)
Muitos itens (ex.: mesas/escrivaninhas) vêm do site sem `attributes`, nota ou comentários: não é falha
do scraper. Fallback: `insights.destaques_dos_titulos()` lê medidas (`120 x 60 x 75 cm`, `120cm`), voltagem
e selo de energia no título do produto e das ofertas, sempre rotulado "(informado no título)". Sem
isso, a GUI/terminal avisam que o site não publica esses dados. Ajuste as regex `RE_DIM_TRIPLA`,
`RE_MEDIDA_UNICA`, `RE_VOLT_TITULO`, `RE_ENERGIA_TITULO` em `insights.py`.

## Modo "ambos" (Buscapé + Zoom; a deduplicação é implícita, não aparece na UI)
`--fonte ambos` / opção "Ambos" na GUI. Em `src/service.py`: consulta os dois sites em
paralelo (`_em_paralelo`; se um falhar, usa o outro e avisa) e mescla:
- candidatos: o mesmo produto (mesmo PATH da URL) aparece uma vez;
- lojas: mesma (loja, preço à vista, parcelado) = mesma oferta (mantém o link do Buscapé). Se um site
  lista N ofertas iguais (vendedores distintos), mantém N, não 2N;
- histórico: união por data; avaliação/ficha/prós-contras do primeiro site que tiver.
Salvo no banco com `fonte="ambos"` e relatórios `<slug>_ambos_*`.

## Relevância da busca
`_tokens_relevantes` ignora stopwords, `SINONIMOS` casa termos equivalentes (máquina de lavar =
lavadora) e `RE_REESCRITAS`/`_variantes_consulta` tentam o termo que o site usa antes de ir removendo
palavras finais. Buscas muito específicas às vezes só trazem cards `/lead` (ofertas diretas, sem
página de produto): são ignorados e a próxima variante da consulta é tentada. Ajuste essas listas em
`buscape.py` quando uma busca comum não achar nada.

## Buscas genéricas (ex.: "fogão")
`scraper.listar_candidatos()` devolve os produtos relevantes; `service.ha_ambiguidade()` indica empate na
melhor relevância. A GUI então abre uma janela para escolher o produto e chama
`executar_busca(..., url_produto=url)`. Na CLI use `--escolher` (sem ele, o 1º candidato é usado).
O slug do banco/relatórios vem do nome real do produto (não do texto digitado).

## Comandos
Setup (qualquer SO): `python setup_env.py`

Windows PowerShell:
```
.\.venv\Scripts\python.exe main.py "Kindle 11 geração"
.\.venv\Scripts\python.exe main.py --produto "Monitor Dell 27 4K" --no-headless --limite-lojas 5
```
Windows CMD: `.venv\Scripts\python.exe main.py "Kindle 11 geração"`

Linux Bash:
```
.venv/bin/python main.py "Kindle 11 geração"
.venv/bin/python -m playwright install-deps chromium   # se faltarem libs (sudo)
```
Saídas: `data/precos.db`, `reports/<slug>_historico.png`, `reports/<slug>_resumo.txt`.
Falhas do scraper salvam screenshot/HTML em `data/debug/`. Códigos de saída: 0 ok, 2 erro
esperado (bloqueio/não encontrado/timeout), 1 inesperado.

## Como atualizar seletores
1. Rode com `--no-headless` ou abra o site e inspecione (DevTools).
2. Edite apenas as constantes `SEL_*`, `TXT_*`, `RE_*` no topo de `src/scrapers/buscape.py`.
   O site usa `data-testid` estáveis (`product-card::card`, `offer-card-wrapper`, `offer-price`...);
   evite classes CSS com hash (`Chip_Chip__PpYvb`).
3. Histórico: no DevTools > Network > Fetch/XHR, clique "6 meses" no gráfico e ajuste
   `RE_HISTORY_API` se a URL mudar. O extrator `extrair_historico_json` aceita qualquer JSON
   com lista de objetos {date, price}.
4. Valide com `main.py "Kindle 11 geração"` e confira `data/debug/` se falhar.

## Regras de manutenção
- Caminhos sempre com `pathlib.Path`; arquivos de texto sempre `encoding="utf-8"`.
- `matplotlib.use("Agg")` antes de importar pyplot (já em reporter.py).
- Novo site = novo arquivo em `src/scrapers/` herdando `BaseScraper` + registro em `SCRAPERS`.
- Nada de proxies pagos, chaves de API ou dados sensíveis. Respeite o site: uma busca por execução.
- Banco é incremental: `historico` tem PK (produto, data); reexecutar não duplica.
