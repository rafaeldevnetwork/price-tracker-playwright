"""Relatório no terminal (rich), gráfico PNG (Agg) e resumo .txt (UTF-8)."""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # obrigatório antes do pyplot: funciona sem display
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from rich.console import Console  # noqa: E402
from rich.panel import Panel  # noqa: E402
from rich.table import Table  # noqa: E402

from . import config  # noqa: E402
from .analyzer import Analise  # noqa: E402
from .scrapers.base import ResultadoProduto  # noqa: E402


def configurar_utf8() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def brl(v: float | None) -> str:
    if v is None:
        return "-"
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def console() -> Console:
    return Console(legacy_windows=False)


def imprimir_terminal(con: Console, res: ResultadoProduto, lojas: list, an: Analise | None) -> None:
    con.print(Panel.fit(f"[bold]{res.nome}[/bold]\n[dim]{res.url}[/dim]",
                        title=f"Fonte: {res.fonte}"))
    imprimir_detalhes(con, res)
    t = Table(title="Menores preços atuais", show_lines=False)
    for c in ("#", "Loja", "À vista", "Parcelado", "URL"):
        t.add_column(c, overflow="fold")
    for i, l in enumerate(lojas, 1):
        parc = f"{brl(l.preco_parcelado)} ({l.parcelas})" if l.preco_parcelado and l.parcelas \
            else brl(l.preco_parcelado)
        t.add_row(str(i), l.loja, brl(l.preco_vista), parc, l.url[:70])
    con.print(t)
    if an:
        cor = "green" if an.status.startswith("Bom") else "yellow"
        e = Table(title=f"Resumo dos últimos {config.HISTORY_DAYS} dias", show_header=False)
        e.add_row("Menor preço", brl(an.minimo))
        e.add_row("Maior preço", brl(an.maximo))
        e.add_row("Média", brl(an.media))
        e.add_row("Preço atual (menor oferta)", brl(an.atual))
        e.add_row("Status", f"[bold {cor}]{an.status}[/bold {cor}]")
        con.print(e)
    for a in res.avisos + (an.avisos if an else []):
        con.print(f"[yellow]Aviso:[/yellow] {a}")


def nota_texto(res: ResultadoProduto) -> str:
    if not res.nota:
        return "Sem avaliações no site"
    n = f"{res.nota:.1f}".replace(".", ",")
    avals = f"{res.num_avaliacoes:,}".replace(",", ".")
    return f"{n}/5 ({avals} avaliações)"


def imprimir_detalhes(con: Console, res: ResultadoProduto) -> None:
    con.print(f"[bold]Avaliação:[/bold] {nota_texto(res)}")
    if not res.ficha:
        con.print("[dim]Ficha técnica: não publicada pelo site para este produto.[/dim]")
    for k, v in res.destaques.items():
        con.print(f"[bold]{k}:[/bold] {v}")
    if res.pros:
        con.print("[bold green]Prós[/bold green] [dim](derivados dos comentários)[/dim]")
        for x in res.pros:
            con.print(f"  [green]+[/green] {x}")
    if res.contras:
        con.print("[bold red]Contras[/bold red] [dim](derivados dos comentários)[/dim]")
        for x in res.contras:
            con.print(f"  [red]-[/red] {x}")


def gerar_png(slug: str, res: ResultadoProduto, an: Analise) -> Path:
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    caminho = config.REPORTS_DIR / f"{slug}_historico.png"
    datas = [d for d, _ in an.pontos]
    precos = [p for _, p in an.pontos]
    fig, ax = plt.subplots(figsize=(10, 5), dpi=120)
    ax.plot(datas, precos, color="#1f77b4", linewidth=1.8, label="Preço")
    ax.axhline(an.media, color="gray", linestyle="--", label=f"Média {brl(an.media)}")
    ax.scatter([datas[-1]], [an.atual], color="green" if an.status.startswith("Bom") else "orange",
               zorder=5, label=f"Atual {brl(an.atual)}")
    ax.set_title(f"{res.nome[:70]} - últimos {config.HISTORY_DAYS} dias")
    ax.set_ylabel("Preço (R$)")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    ax.grid(alpha=0.3)
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(caminho)
    plt.close(fig)
    return caminho


def gerar_txt(slug: str, res: ResultadoProduto, lojas: list, an: Analise | None) -> Path:
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    caminho = config.REPORTS_DIR / f"{slug}_resumo.txt"
    L = [f"Produto: {res.nome}", f"Fonte: {res.fonte}", f"URL: {res.url}", "",
         f"Avaliação: {nota_texto(res)}"]
    L += [f"{k}: {v}" for k, v in res.destaques.items()]
    if res.pros:
        L += ["", "PRÓS (derivados dos comentários)"] + [f"+ {x}" for x in res.pros]
    if res.contras:
        L += ["", "CONTRAS (derivados dos comentários)"] + [f"- {x}" for x in res.contras]
    L += ["", "MENORES PREÇOS ATUAIS"]
    for i, l in enumerate(lojas, 1):
        parc = f" | parcelado {brl(l.preco_parcelado)} {l.parcelas or ''}".rstrip() \
            if l.preco_parcelado else ""
        L.append(f"{i}. {l.loja}: {brl(l.preco_vista)}{parc} | {l.url}")
    if an:
        L += ["", f"RESUMO {config.HISTORY_DAYS} DIAS",
              f"Menor: {brl(an.minimo)}", f"Maior: {brl(an.maximo)}", f"Média: {brl(an.media)}",
              f"Atual: {brl(an.atual)}", f"Status: {an.status}",
              f"Pontos: {len(an.pontos)} (outliers removidos: {an.removidos})"]
    else:
        L += ["", "Sem histórico disponível para análise."]
    for a in res.avisos + (an.avisos if an else []):
        L.append(f"Aviso: {a}")
    caminho.write_text("\n".join(L) + "\n", encoding="utf-8")
    return caminho
