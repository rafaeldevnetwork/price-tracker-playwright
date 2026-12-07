"""CLI: python main.py "Monitor Dell 27 4K" [--no-headless] [--limite-lojas N]"""
import argparse
import sys

from rich.markup import escape

from src import config, database
from src.reporter import configurar_utf8, console, imprimir_terminal
from src.scrapers import SCRAPERS, ScraperError
from src.reporter import brl
from src.service import executar_busca, ha_ambiguidade, listar_candidatos


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Monitor e comparador de preços (Playwright).")
    p.add_argument("produto_pos", nargs="?", help="Nome do produto")
    p.add_argument("--produto", help="Nome do produto (alternativa ao argumento posicional)")
    p.add_argument("--headless", action=argparse.BooleanOptionalAction, default=True,
                   help="--no-headless abre o navegador visível (debug)")
    p.add_argument("--limite-lojas", type=int, default=config.DEFAULT_STORE_LIMIT)
    p.add_argument("--escolher", action="store_true",
                   help="lista os produtos encontrados e pergunta qual analisar (busca genérica)")
    p.add_argument("--fonte", choices=sorted(SCRAPERS) + ["ambos"], default="buscape",
                   help="buscape, zoom ou ambos (consulta os dois sites)")
    a = p.parse_args()
    a.produto = a.produto or a.produto_pos
    if not a.produto:
        p.error("informe o produto: main.py \"nome\" ou --produto \"nome\"")
    return a


def main() -> int:
    configurar_utf8()
    args = parse_args()
    con = console()
    con.print(f"[bold]Buscando[/bold] '{args.produto}' em {args.fonte} "
              f"({'headless' if args.headless else 'visível'})...")
    try:
        url = None
        if args.escolher:
            cands = listar_candidatos(args.produto, args.headless, args.fonte)
            if ha_ambiguidade(cands) and sys.stdin.isatty():
                for i, c in enumerate(cands[:10], 1):
                    con.print(f"  {i}. {c.nome}  [dim]{brl(c.preco) if c.preco else ''}[/dim]")
                esc = input("Qual produto analisar? [1] ").strip()
                idx = int(esc) - 1 if esc.isdigit() and 1 <= int(esc) <= len(cands[:10]) else 0
                url = cands[idx].url
            else:
                url = cands[0].url
        r = executar_busca(args.produto, args.headless, args.limite_lojas, args.fonte,
                           on_status=lambda m: con.print(f"[dim]- {escape(m)}[/dim]"), url_produto=url)
    except ScraperError as e:
        con.print(f"[red]Erro:[/red] {e}")
        return 2
    except Exception as e:  # noqa: BLE001
        con.print(f"[red]Erro inesperado:[/red] {type(e).__name__}: {e}")
        return 1

    imprimir_terminal(con, r.res, r.lojas, r.analise)
    con.print(f"[dim]TXT: {r.txt}[/dim]")
    if r.png:
        con.print(f"[dim]PNG: {r.png}[/dim]")
    else:
        con.print("[yellow]Sem histórico: gráfico PNG não gerado.[/yellow]")
    con.print(f"[dim]Banco: {config.DB_PATH} {database.contagens()}[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
