"""Núcleo compartilhado por main.py (CLI) e gui.py: busca -> banco -> análise -> relatórios."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from typing import Callable, Optional

from . import database
from .analyzer import Analise, analisar
from .reporter import gerar_png, gerar_txt
from .scrapers import SCRAPERS
from .scrapers.base import Candidato, Loja, ResultadoProduto, ScraperError, slugify

StatusCb = Optional[Callable[[str], None]]


@dataclass
class BuscaResultado:
    res: ResultadoProduto
    slug: str
    lojas: list[Loja]            # ordenadas do menor para o maior, já limitadas
    analise: Optional[Analise]
    txt: Path
    png: Optional[Path]


def _finalizar(res: ResultadoProduto, slug: str, pid: int, limite: int,
               on_status: StatusCb) -> BuscaResultado:
    # relatórios de fontes diferentes não se sobrescrevem: <slug>[_zoom]_historico.png
    arq = slug if res.fonte == "buscape" else f"{slug}_{res.fonte}"
    lojas = sorted(res.lojas, key=lambda l: l.preco_vista)[:limite]
    an = analisar(database.historico_produto(pid), lojas[0].preco_vista) if lojas else None
    if on_status:
        on_status("Gerando gráfico e relatório...")
    txt = gerar_txt(arq, res, lojas, an)
    png = gerar_png(arq, res, an) if an else None
    return BuscaResultado(res, slug, lojas, an, txt, png)


AMBOS = "ambos"
FONTES_REAIS = list(SCRAPERS)  # ["buscape", "zoom"]


def _prefixo(on_status: StatusCb, fonte: str) -> StatusCb:
    return (lambda m: on_status(f"[{fonte}] {m}")) if on_status else None


def _em_paralelo(fn, fontes: list[str]) -> dict[str, object]:
    """Roda fn(fonte) para cada fonte em paralelo; ScraperError vira valor (não derruba as outras)."""
    def seguro(f):
        try:
            return fn(f)
        except ScraperError as e:
            return e
    with ThreadPoolExecutor(max_workers=len(fontes)) as ex:
        return dict(zip(fontes, ex.map(seguro, fontes)))


def _caminho(url: str) -> str:
    return urlparse(url).path.rstrip("/")


def _mesclar_candidatos(por_fonte: dict[str, list[Candidato]]) -> list[Candidato]:
    """Mesmo produto nos dois sites (mesmo caminho de URL) aparece uma vez só."""
    unicos: dict[str, Candidato] = {}
    for fonte in FONTES_REAIS:
        for c in por_fonte.get(fonte) or []:
            unicos.setdefault(_caminho(c.url), c)
    return sorted(unicos.values(), key=lambda c: -c.score)


def listar_candidatos(produto: str, headless: bool = True, fonte: str = "buscape",
                      on_status: StatusCb = None) -> list[Candidato]:
    """Produtos relevantes para a busca (mais relevantes primeiro). Levanta ScraperError."""
    if fonte != AMBOS:
        return SCRAPERS[fonte](headless=headless, on_status=on_status).listar_candidatos(produto)
    res = _em_paralelo(lambda f: SCRAPERS[f](headless=headless, on_status=_prefixo(on_status, f))
                       .listar_candidatos(produto), FONTES_REAIS)
    ok = {f: v for f, v in res.items() if not isinstance(v, Exception)}
    if not ok:
        raise next(iter(res.values()))
    return _mesclar_candidatos(ok)


def ha_ambiguidade(cands: list[Candidato]) -> bool:
    """True se mais de um produto empata na maior relevância (ex.: busca genérica 'fogão')."""
    return len(cands) > 1 and cands[1].score >= cands[0].score


def _chave_loja(l: Loja) -> tuple:
    return (" ".join(l.loja.lower().split()), l.preco_vista, l.preco_parcelado)


def mesclar_resultados(resultados: dict[str, ResultadoProduto]) -> ResultadoProduto:
    """Une os resultados dos sites sem duplicar o que é igual nos dois.

    Lojas: mesma (loja, preço à vista, parcelado) = mesma oferta. Se um site lista a oferta N vezes
    (vendedores diferentes sob o mesmo nome), mantém N, não a soma dos dois sites.
    """
    ordem = [f for f in FONTES_REAIS if f in resultados]
    base = resultados[ordem[0]]
    por_chave: dict[tuple, list[Loja]] = {}
    for f in ordem:
        grupos: dict[tuple, list[Loja]] = {}
        for l in resultados[f].lojas:
            grupos.setdefault(_chave_loja(l), []).append(l)
        for k, lst in grupos.items():
            if len(lst) > len(por_chave.get(k, [])):
                por_chave[k] = lst
    lojas = [l for lst in por_chave.values() for l in lst]

    hist: dict = {}
    for f in ordem:
        for pt in resultados[f].historico:
            hist.setdefault(pt.data, pt)
    outros = [resultados[f] for f in ordem[1:]]
    nota_src = next((r for r in [base] + outros if r.nota), base)
    ficha_src = next((r for r in [base] + outros if r.ficha), base)
    avisos = list(dict.fromkeys(a for f in ordem for a in resultados[f].avisos))
    if len(ordem) < len(FONTES_REAIS):
        faltou = [f for f in FONTES_REAIS if f not in resultados]
        avisos.append(f"Resultado só de {', '.join(ordem)} ({', '.join(faltou)} não retornou este produto).")
    return ResultadoProduto(
        fonte=AMBOS, nome=base.nome, url=base.url, lojas=lojas,
        historico=sorted(hist.values(), key=lambda p: p.data), avisos=avisos,
        nota=nota_src.nota, num_avaliacoes=nota_src.num_avaliacoes,
        destaques=ficha_src.destaques, ficha=ficha_src.ficha,
        pros=ficha_src.pros if ficha_src.pros or ficha_src.contras else base.pros,
        contras=ficha_src.contras if ficha_src.pros or ficha_src.contras else base.contras)


def _buscar_ambos(produto, headless, limite, on_status, url_produto) -> ResultadoProduto:
    if not url_produto:
        url_produto = listar_candidatos(produto, headless, AMBOS, on_status)[0].url
    caminho = _caminho(url_produto)

    def uma(f):
        sc = SCRAPERS[f](headless=headless, limite_lojas=limite, on_status=_prefixo(on_status, f))
        return sc.buscar(produto, sc.base_url + caminho)

    res = _em_paralelo(uma, FONTES_REAIS)
    ok = {f: v for f, v in res.items() if not isinstance(v, Exception)}
    if not ok:
        raise next(iter(res.values()))
    return mesclar_resultados(ok)


def executar_busca(produto: str, headless: bool = True, limite_lojas: int = 10,
                   fonte: str = "buscape", on_status: StatusCb = None,
                   url_produto: str | None = None) -> BuscaResultado:
    """Levanta ScraperError em falhas esperadas. `url_produto` pula a escolha automática.
    fonte='ambos' consulta Buscapé e Zoom em paralelo e mescla sem duplicar."""
    if fonte == AMBOS:
        res = _buscar_ambos(produto, headless, limite_lojas, on_status, url_produto)
    else:
        scraper = SCRAPERS[fonte](headless=headless, limite_lojas=limite_lojas, on_status=on_status)
        res = scraper.buscar(produto, url_produto)
    if on_status:
        on_status("Salvando no banco...")
    slug = slugify(res.nome)  # slug do produto real: evita misturar produtos numa busca genérica
    pid = database.salvar_resultado(res, slug)
    return _finalizar(res, slug, pid, limite_lojas, on_status)


def carregar_do_banco(slug: str, fonte: str, limite_lojas: int = 10) -> BuscaResultado:
    """Reabre uma busca já salva, sem acessar o site."""
    res, pid = database.carregar_ultima_coleta(slug, fonte)
    return _finalizar(res, slug, pid, limite_lojas, None)
