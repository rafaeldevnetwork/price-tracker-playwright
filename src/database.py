"""Persistência SQLite."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta

from . import config
from .scrapers.base import ResultadoProduto, slugify

SCHEMA = """
CREATE TABLE IF NOT EXISTS produtos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL, fonte TEXT NOT NULL, nome TEXT NOT NULL, url TEXT NOT NULL,
    UNIQUE(slug, fonte)
);
CREATE TABLE IF NOT EXISTS coletas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    coletado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ofertas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    coleta_id INTEGER NOT NULL REFERENCES coletas(id),
    loja TEXT NOT NULL, preco_vista REAL NOT NULL, preco_parcelado REAL,
    parcelas TEXT, url TEXT
);
CREATE TABLE IF NOT EXISTS historico (
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    data TEXT NOT NULL, preco REAL NOT NULL,
    PRIMARY KEY (produto_id, data)
);
"""

# Tabelas contadas por contagens(): lista fixa (nunca vem de entrada externa), por isso é seguro
# interpolá-las no SQL, onde identificadores não aceitam placeholders.
TABELAS = ("produtos", "coletas", "ofertas", "historico")


@contextmanager
def conectar() -> Iterator[sqlite3.Connection]:
    """Abre o banco (cria `data/` e o schema se faltarem); commit ao sair, fecha sempre."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(SCHEMA)
        cols = {r["name"] for r in con.execute("PRAGMA table_info(produtos)")}
        if "extras" not in cols:  # migração: bancos criados antes dos detalhes do produto
            con.execute("ALTER TABLE produtos ADD COLUMN extras TEXT")
        yield con
        con.commit()
    finally:
        con.close()


def salvar_resultado(res: ResultadoProduto, slug: str | None = None) -> int:
    """Grava produto, oferta atual e histórico. Retorna produto_id."""
    slug = slug or slugify(res.nome)
    with conectar() as con:
        con.execute(
            "INSERT INTO produtos(slug, fonte, nome, url, extras) VALUES(?,?,?,?,?) "
            "ON CONFLICT(slug, fonte) DO UPDATE SET nome=excluded.nome, url=excluded.url, "
            "extras=excluded.extras",
            (slug, res.fonte, res.nome, res.url, json.dumps(
                {"nota": res.nota, "num_avaliacoes": res.num_avaliacoes, "destaques": res.destaques,
                 "ficha": res.ficha, "pros": res.pros, "contras": res.contras},
                ensure_ascii=False)))
        pid = con.execute("SELECT id FROM produtos WHERE slug=? AND fonte=?",
                          (slug, res.fonte)).fetchone()["id"]
        cur = con.execute("INSERT INTO coletas(produto_id, coletado_em) VALUES(?,?)",
                          (pid, datetime.now().isoformat(timespec="seconds")))
        cid = cur.lastrowid
        con.executemany(
            "INSERT INTO ofertas(coleta_id, loja, preco_vista, preco_parcelado, parcelas, url) "
            "VALUES(?,?,?,?,?,?)",
            [(cid, l.loja, l.preco_vista, l.preco_parcelado, l.parcelas, l.url)
             for l in res.lojas])
        con.executemany(
            "INSERT OR REPLACE INTO historico(produto_id, data, preco) VALUES(?,?,?)",
            [(pid, p.data.isoformat(), p.preco) for p in res.historico])
        # Preço atual também alimenta o histórico próprio (mantém série entre execuções)
        if res.lojas:
            menor = min(l.preco_vista for l in res.lojas)
            con.execute("INSERT OR IGNORE INTO historico(produto_id, data, preco) VALUES(?,?,?)",
                        (pid, date.today().isoformat(), menor))
    return pid


def historico_produto(produto_id: int, dias: int = config.HISTORY_DAYS) -> list[tuple[date, float]]:
    limite = (date.today() - timedelta(days=dias)).isoformat()
    with conectar() as con:
        rows = con.execute(
            "SELECT data, preco FROM historico WHERE produto_id=? AND data>=? ORDER BY data",
            (produto_id, limite)).fetchall()
    return [(date.fromisoformat(r["data"]), r["preco"]) for r in rows]


def buscas_anteriores() -> list[dict]:
    """Produtos salvos, mais recentes primeiro."""
    with conectar() as con:
        rows = con.execute(
            "SELECT p.slug, p.fonte, p.nome, MAX(c.coletado_em) AS ultima "
            "FROM produtos p JOIN coletas c ON c.produto_id = p.id "
            "GROUP BY p.id ORDER BY ultima DESC").fetchall()
    return [dict(r) for r in rows]


def carregar_ultima_coleta(slug: str, fonte: str) -> tuple[ResultadoProduto, int]:
    """Reconstrói (ResultadoProduto, produto_id) a partir da última coleta salva."""
    from .scrapers.base import Loja, PontoHistorico, ResultadoProduto
    with conectar() as con:
        p = con.execute("SELECT * FROM produtos WHERE slug=? AND fonte=?", (slug, fonte)).fetchone()
        if not p:
            raise LookupError(f"Produto '{slug}' não encontrado no banco.")
        c = con.execute("SELECT id FROM coletas WHERE produto_id=? ORDER BY id DESC LIMIT 1",
                        (p["id"],)).fetchone()
        ofertas = con.execute("SELECT * FROM ofertas WHERE coleta_id=?", (c["id"],)).fetchall()
        hist = con.execute("SELECT data, preco FROM historico WHERE produto_id=? ORDER BY data",
                           (p["id"],)).fetchall()
    extras = json.loads(p["extras"]) if p["extras"] else {}
    res = ResultadoProduto(
        fonte=p["fonte"], nome=p["nome"], url=p["url"], **extras,
        lojas=[Loja(loja=o["loja"], preco_vista=o["preco_vista"],
                    preco_parcelado=o["preco_parcelado"], parcelas=o["parcelas"],
                    url=o["url"] or "") for o in ofertas],
        historico=[PontoHistorico(data=date.fromisoformat(h["data"]), preco=h["preco"])
                   for h in hist],
        avisos=["Dados carregados do banco local (sem nova coleta)."])
    return res, p["id"]


def contagens() -> dict[str, int]:
    """Quantidade de linhas por tabela (`TABELAS`)."""
    with conectar() as con:
        return {t: con.execute(f"SELECT COUNT(*) c FROM {t}").fetchone()["c"]
                for t in TABELAS}
