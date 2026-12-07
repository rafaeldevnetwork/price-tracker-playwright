"""Scraper do Buscapé (Playwright + interceptação da API de histórico).

MANUTENÇÃO: se o layout do site mudar, ajuste SOMENTE as constantes abaixo.
Veja CLAUDE.md para o passo a passo de descoberta de novos seletores.
"""
from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import quote_plus, urljoin, urlparse

from playwright.sync_api import Page, TimeoutError as PWTimeout, sync_playwright

from .. import config, insights
from .base import BaseScraper, Candidato, Loja, PontoHistorico, ResultadoProduto, ScraperError, parse_preco

# ----------------------------------------------------------------------------
# CONSTANTES DE SELETORES / URLS  (único lugar a editar quando o site mudar)
# ----------------------------------------------------------------------------
BASE_URL = "https://www.buscape.com.br"
SEARCH_PATH = "/search?q={query}"

# Busca
SEL_RESULT_CARD = 'a[data-testid="product-card::card"]'
SEL_RESULT_NAME = '[data-testid="product-card::name"]'

# Página de produto
SEL_OFFER_CARD = '[data-testid="offer-card-wrapper"]'
SEL_OFFER_MERCHANT = '[data-testid="offer-merchant"]'
SEL_OFFER_PRICE = '[data-testid="offer-price"]'
SEL_OFFER_LINK = '[data-testid="offer-cta"] a, a[data-testid="offer-cta"], a[title*="loja"]'
SEL_PRODUCT_TITLE = "h1"

# Gráfico de histórico
TXT_HISTORY_SECTION = "Histórico de Preços"
TXT_HISTORY_6M_BUTTON = "6 meses"
SEL_HISTORY_6M_BUTTON = "button.HistoryTimeRange_Chip__R4Vaw"  # fallback por classe
# URL da XHR que alimenta o gráfico (ex.: .../product_price_history/1?product_id=..&period=months&amount=6)
RE_HISTORY_API = re.compile(r"price_?history", re.I)
# Fallback: estado Redux embutido no HTML (só tem ~40 dias)
SEL_NEXT_DATA = "script#__NEXT_DATA__"

# Cards de oferta direta (redirecionam para a loja, não são páginas de produto): ignorados
RE_CARD_NAO_PRODUTO = re.compile(r"^/(lead|redirect|r/)", re.I)

# Banner de cookies (melhor esforço)
TXT_COOKIE_BUTTONS = ["Rejeitar cookies não necessários", "Reject All", "Got it!"]

# Detecção de bloqueio
RE_BLOCK = re.compile(r"captcha|verifica(?:ç|c)[aã]o de seguran|access denied|unusual traffic|"
                      r"voc[eê] [eé] um rob[oô]|are you a human", re.I)

# Nomes de chaves JSON aceitas pelo extrator genérico de histórico
DATE_KEYS = ("date", "data", "day", "timestamp", "x")
PRICE_KEYS = ("price", "preco", "value", "y", "minPrice")


# ----------------------------------------------------------------------------
def _eh_api_historico(url: str) -> bool:
    """Casa só o PATH da URL: URLs de analytics trazem 'price_history' na query string."""
    return bool(RE_HISTORY_API.search(urlparse(url).path))


def _norm(t: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    # separa número de unidade: "512gb" -> "512 gb", "27pol" -> "27 pol" (casa "512" com "512GB")
    t = re.sub(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", t)
    return t


# Palavras vazias (não entram no cálculo de relevância) e sinônimos de uso comum no varejo.
STOPWORDS = {"de", "da", "do", "das", "dos", "para", "com", "e", "a", "o", "em", "no", "na", "um", "uma"}
SINONIMOS = [
    {"maquina", "lavar", "lavadora", "lavadoras", "lava"},
    {"geladeira", "refrigerador", "refrigeradores"},
    {"celular", "smartphone", "telefone"},
    {"notebook", "laptop"},
    {"tv", "televisao", "televisor"},
]
# Reescritas de frase para o termo que o site realmente usa (tentadas além da consulta original)
RE_REESCRITAS = [
    (re.compile(r"m[aá]quinas?\s+de\s+lavar(\s+roupas?)?", re.I), "lavadora"),
    (re.compile(r"\brefrigerador\b", re.I), "geladeira"),
]


def _tokens(t: str) -> list[str]:
    return [w for w in _norm(t).split() if w]


def _tokens_relevantes(t: str) -> list[str]:
    toks = [w for w in _tokens(t) if w not in STOPWORDS]
    return toks or _tokens(t)


def _casa(token: str, hay: set[str]) -> bool:
    if token in hay:
        return True
    for grupo in SINONIMOS:
        if token in grupo:
            return bool(grupo & hay)
    return False


def _variantes_consulta(produto: str) -> list[str]:
    """Consulta original, versão reescrita (sinônimos) e versões com termos finais removidos."""
    reescrito = produto
    for rx, novo in RE_REESCRITAS:
        reescrito = rx.sub(novo, reescrito)
    bases = [produto] + ([reescrito] if reescrito != produto else [])
    listas = []
    for b in bases:
        ws = b.split()
        listas.append([" ".join(ws[:n]) for n in range(len(ws), 0, -1)])
    saida: list[str] = []
    for i in range(max(len(l) for l in listas)):
        for l in listas:
            if i < len(l) and l[i] not in saida:
                saida.append(l[i])
    return saida


def extrair_historico_json(obj) -> list[PontoHistorico]:
    """Procura recursivamente listas de objetos com (data, preço) em qualquer JSON."""
    achados: dict[date, float] = {}

    def to_date(v):
        if isinstance(v, (int, float)):
            v = v / 1000 if v > 1e11 else v
            from datetime import datetime
            return datetime.fromtimestamp(v).date()
        if isinstance(v, str):
            try:
                return date.fromisoformat(v[:10])
            except ValueError:
                return None
        return None

    def walk(o):
        if isinstance(o, list):
            for it in o:
                if isinstance(it, dict):
                    k_d = next((k for k in DATE_KEYS if k in it), None)
                    k_p = next((k for k in PRICE_KEYS if k in it), None)
                    if k_d and k_p:
                        d, p = to_date(it[k_d]), it[k_p]
                        if d and isinstance(p, (int, float)) and p > 0:
                            # vários vendedores no mesmo dia: guarda o menor
                            achados[d] = min(p, achados.get(d, p))
                        continue
                walk(it)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)

    walk(obj)
    return [PontoHistorico(data=d, preco=float(p)) for d, p in sorted(achados.items())]


class BuscapeScraper(BaseScraper):
    nome = "buscape"
    base_url = BASE_URL  # subclasses (ex.: Zoom, mesma plataforma) só trocam isto

    # ---------------------------------------------------------------- browser
    def _novo_contexto(self, pw):
        import random
        browser = pw.chromium.launch(
            headless=self.headless,
            args=["--disable-blink-features=AutomationControlled"])
        ctx = browser.new_context(
            user_agent=random.choice(config.USER_AGENTS), viewport=config.VIEWPORT,
            locale=config.LOCALE, timezone_id=config.TIMEZONE)
        ctx.set_default_timeout(config.SELECTOR_TIMEOUT_MS)
        ctx.set_default_navigation_timeout(config.NAV_TIMEOUT_MS)
        self._aplicar_stealth(ctx)
        return browser, ctx

    @staticmethod
    def _aplicar_stealth(ctx) -> None:
        try:  # playwright-stealth >= 2
            from playwright_stealth import Stealth
            Stealth().apply_stealth_sync(ctx)
            return
        except ImportError:
            pass
        except Exception:  # noqa: BLE001
            return
        try:  # playwright-stealth 1.x aplica por página; registra em novas páginas
            from playwright_stealth import stealth_sync
            ctx.on("page", lambda p: stealth_sync(p))
        except Exception:  # noqa: BLE001
            pass

    def _checar_bloqueio(self, page: Page) -> None:
        try:
            texto = page.title() + " " + page.inner_text("body")[:2000]
        except Exception:  # noqa: BLE001
            return
        if RE_BLOCK.search(texto):
            self._debug(page, "bloqueio")
            raise ScraperError("Bloqueio/CAPTCHA detectado pelo site. Tente --no-headless, "
                               "aguarde alguns minutos ou troque de rede.")

    def _debug(self, page: Page, nome: str) -> None:
        try:
            config.DEBUG_DIR.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(config.DEBUG_DIR / f"{nome}.png"))
            (config.DEBUG_DIR / f"{nome}.html").write_text(page.content(), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    def _fechar_cookies(self, page: Page) -> None:
        for txt in TXT_COOKIE_BUTTONS:
            try:
                page.get_by_role("button", name=txt).first.click(timeout=1500)
                return
            except Exception:  # noqa: BLE001
                continue

    # ----------------------------------------------------------------- busca
    def _candidatos(self, page: Page, produto: str) -> list[Candidato]:
        q_tokens = _tokens_relevantes(produto)
        quer_acessorio = any(k in q_tokens for k in map(_norm, config.EXCLUDE_KEYWORDS))
        excl = {_norm(k).strip() for k in config.EXCLUDE_KEYWORDS} - set(q_tokens)

        # Se a busca não retorna produtos (só ofertas diretas, ou nada), tenta sinônimos e
        # depois relaxa removendo o último termo.
        for consulta in _variantes_consulta(produto):
            page.goto(self.base_url + SEARCH_PATH.format(query=quote_plus(consulta)),
                      wait_until="domcontentloaded")
            self._fechar_cookies(page)
            self._checar_bloqueio(page)
            try:
                page.wait_for_selector(SEL_RESULT_CARD, timeout=config.SELECTOR_TIMEOUT_MS)
            except PWTimeout:
                continue
            cards = page.eval_on_selector_all(
                SEL_RESULT_CARD,
                """(els, sel) => els.map(e => ({href: e.getAttribute('href'),
                    name: (e.querySelector(sel) || e).innerText.trim(),
                    texto: e.innerText}))""",
                SEL_RESULT_NAME)
            achados: list[Candidato] = []
            vistos: set[str] = set()
            for c in cards:
                href = c["href"] or ""
                if not href or RE_CARD_NAO_PRODUTO.match(urlparse(href).path):
                    continue
                url = urljoin(self.base_url, href).split("?")[0]
                if url in vistos:
                    continue
                slug = urlparse(href).path.replace("-", " ").replace("/", " ")
                hay = set(_tokens(c["name"] + " " + slug))
                if not quer_acessorio and hay & excl:
                    continue
                score = sum(_casa(t, hay) for t in q_tokens) / max(len(q_tokens), 1)
                if score >= 0.5:
                    vistos.add(url)
                    achados.append(Candidato(nome=c["name"], url=url, score=round(score, 3),
                                             preco=parse_preco(c["texto"])))
            if achados:
                # sort estável: empates mantêm a ordem de relevância do site
                return sorted(achados, key=lambda x: -x.score)
        raise ScraperError(f"Nenhum produto relevante encontrado no {self.nome.capitalize()} "
                           f"para '{produto}'. "
                           "Tente um nome mais genérico (ex.: só marca + modelo).")

    def listar_candidatos(self, produto: str) -> list[Candidato]:
        with sync_playwright() as pw:
            self._status("Abrindo navegador...")
            browser, ctx = self._novo_contexto(pw)
            try:
                self._status("Buscando produtos...")
                return self._candidatos(ctx.new_page(), produto)
            except PWTimeout as e:
                raise ScraperError(f"Timeout aguardando a busca do {self.nome.capitalize()} ({e}).") from e
            finally:
                browser.close()

    # --------------------------------------------------------------- produto
    def _extrair_lojas(self, page: Page) -> list[Loja]:
        try:
            page.wait_for_selector(SEL_OFFER_CARD, timeout=config.SELECTOR_TIMEOUT_MS)
        except PWTimeout:
            self._debug(page, "sem_ofertas")
            raise ScraperError("Página do produto sem ofertas visíveis (seletor SEL_OFFER_CARD "
                               "pode ter mudado ou produto sem estoque).")
        brutos = page.eval_on_selector_all(
            SEL_OFFER_CARD,
            """(cards, s) => cards.map(c => {
                const q = x => c.querySelector(x);
                const a = q(s.link);
                return {loja: (q(s.merchant) || {}).innerText || '',
                        preco: (q(s.price) || c).innerText || '',
                        href: a ? a.getAttribute('href') : ''};
            })""",
            {"merchant": SEL_OFFER_MERCHANT, "price": SEL_OFFER_PRICE, "link": SEL_OFFER_LINK})
        lojas: list[Loja] = []
        vistos: set = set()
        for b in brutos:
            txt = b["preco"]
            vista = parse_preco(txt.split("ou ")[0]) or parse_preco(txt)
            if vista is None:
                continue
            parcelado, parcelas = None, None
            m = re.search(r"(\d+)\s*x\s*de\s*R\$\s*([\d.]+,\d{2})", txt)
            if m:
                parcelas = f"{m.group(1)}x"
                parcelado = round(int(m.group(1)) * (parse_preco(m.group(2)) or 0), 2)
            loja = (b["loja"] or "").strip().splitlines()[0] if b["loja"].strip() else "Loja"
            url = urljoin(self.base_url, b["href"]) if b["href"] else ""
            # a página repete cards (destaque + lista): dedup pelo id da oferta (oid) ou loja+preço
            m_oid = re.search(r"[?&]oid=(\d+)", url)
            chave = m_oid.group(1) if m_oid else (loja, vista)
            if chave in vistos:
                continue
            vistos.add(chave)
            lojas.append(Loja(loja=loja, preco_vista=vista, preco_parcelado=parcelado,
                              parcelas=parcelas, url=url))
        return lojas

    def _extrair_detalhes(self, page: Page) -> dict:
        """Nota, ficha técnica e comentários vêm do estado embutido (__NEXT_DATA__)."""
        try:
            raw = page.eval_on_selector(SEL_NEXT_DATA, "e => e.textContent")
            estado = json.loads(raw)["props"]["initialReduxState"]
            prod = estado["products"]["product"]
            offers_state = (estado.get("offers") or {}).get("offerList") or []
        except Exception:  # noqa: BLE001
            return {}
        nota = (prod.get("product") or {}).get("rating") or None
        n = int(prod.get("countOfComments") or 0)
        ficha = insights.achatar_ficha(prod.get("attributes"))
        destaques = insights.destaques_da_ficha(ficha)
        # Sem ficha (comum em móveis/marketplace): tenta medidas/voltagem/energia nos títulos
        titulos = [(prod.get("product") or {}).get("name") or ""]
        titulos += [o.get("name") or "" for o in (offers_state or [])]
        for k, v in insights.destaques_dos_titulos(titulos).items():
            destaques.setdefault(k, v)
        pros, contras = insights.pros_e_contras(prod.get("comments") or [], nota, n)
        return {"nota": nota, "num_avaliacoes": n, "ficha": ficha, "destaques": destaques,
                "pros": pros, "contras": contras}

    def _historico_nextdata(self, page: Page) -> list[PontoHistorico]:
        try:
            raw = page.eval_on_selector(SEL_NEXT_DATA, "e => e.textContent")
            return extrair_historico_json(json.loads(raw)["props"]["initialReduxState"]["priceHistory"])
        except Exception:  # noqa: BLE001
            return []

    def _historico_xhr(self, page: Page, capturas: list) -> list[PontoHistorico]:
        """Rola até o gráfico e clica em '6 meses' para disparar a XHR de 180 dias."""
        try:
            page.get_by_text(TXT_HISTORY_SECTION).first.scroll_into_view_if_needed(
                timeout=config.SELECTOR_TIMEOUT_MS)
            page.wait_for_timeout(1000)
        except Exception:  # noqa: BLE001
            page.mouse.wheel(0, 2500)
        antes = len(capturas)
        clicou = False
        self._clicou_6m = False
        for loc in (page.get_by_role("button", name=TXT_HISTORY_6M_BUTTON, exact=True).first,
                    page.locator(SEL_HISTORY_6M_BUTTON, has_text=TXT_HISTORY_6M_BUTTON).first):
            try:
                loc.click(timeout=4000)
                clicou = True
                break
            except Exception:  # noqa: BLE001
                continue
        self._clicou_6m = clicou
        if clicou:
            try:
                page.wait_for_event("response", timeout=config.HISTORY_WAIT_MS,
                                    predicate=lambda r: bool(_eh_api_historico(r.url)))
            except PWTimeout:
                pass
        melhores: list[PontoHistorico] = []
        for corpo in capturas[antes:] or capturas:
            pts = extrair_historico_json(corpo)
            if len(pts) > len(melhores):
                melhores = pts
        return melhores

    # ------------------------------------------------------------------- API
    def buscar(self, produto: str, url_produto: str | None = None) -> ResultadoProduto:
        with sync_playwright() as pw:
            self._status("Abrindo navegador...")
            browser, ctx = self._novo_contexto(pw)
            page = ctx.new_page()
            capturas: list = []

            def on_response(r):
                if r.request.resource_type in ("xhr", "fetch") and _eh_api_historico(r.url):
                    try:
                        capturas.append(r.json())
                    except Exception:  # noqa: BLE001
                        pass

            page.on("response", on_response)
            try:
                if url_produto:
                    nome, url = produto, url_produto
                else:
                    self._status("Buscando produto...")
                    melhor = self._candidatos(page, produto)[0]
                    nome, url = melhor.nome, melhor.url
                self._status("Abrindo página do produto...")
                page.goto(url, wait_until="domcontentloaded")
                self._fechar_cookies(page)
                self._checar_bloqueio(page)
                try:
                    nome = page.locator(SEL_PRODUCT_TITLE).first.inner_text(timeout=3000).strip() or nome
                except Exception:  # noqa: BLE001
                    pass
                self._status("Extraindo lojas e preços...")
                lojas = self._extrair_lojas(page)
                avisos: list[str] = []
                self._status("Lendo avaliações e ficha técnica...")
                detalhes = self._extrair_detalhes(page)
                self._status("Extraindo histórico de 6 meses...")
                hist = self._historico_xhr(page, capturas)
                if not hist:
                    hist = self._historico_nextdata(page)
                    if hist and not self._clicou_6m:
                        avisos.append("Não foi possível abrir o gráfico de 6 meses; usado o "
                                      "histórico resumido embutido na página.")
                if not hist:
                    avisos.append("Produto sem histórico de preços disponível no site.")
                else:
                    corte = (date.today().toordinal() - config.HISTORY_DAYS)
                    hist = [h for h in hist if h.data.toordinal() >= corte]
            except PWTimeout as e:
                self._debug(page, "timeout")
                raise ScraperError(f"Timeout aguardando a página do {self.nome.capitalize()} ({e}).") from e
            finally:
                browser.close()
        return ResultadoProduto(fonte=self.nome, nome=nome, url=url, lojas=lojas,
                                historico=hist, avisos=avisos, **detalhes)
