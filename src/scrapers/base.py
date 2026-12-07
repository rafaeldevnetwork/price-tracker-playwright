"""Interface abstrata e modelos de dados dos scrapers."""
from __future__ import annotations

import re
import unicodedata
from abc import ABC, abstractmethod
from datetime import date
from typing import Optional

from pydantic import BaseModel


class ScraperError(Exception):
    """Erro esperado (bloqueio, timeout, produto não encontrado...)."""


class Loja(BaseModel):
    loja: str
    preco_vista: float
    preco_parcelado: Optional[float] = None
    parcelas: Optional[str] = None
    url: str = ""


class PontoHistorico(BaseModel):
    data: date
    preco: float


class Candidato(BaseModel):
    """Produto encontrado na busca, antes de abrir a página dele."""
    nome: str
    url: str
    preco: Optional[float] = None
    score: float = 0.0


class ResultadoProduto(BaseModel):
    fonte: str
    nome: str
    url: str
    lojas: list[Loja] = []
    historico: list[PontoHistorico] = []
    avisos: list[str] = []
    # Detalhes do produto
    nota: Optional[float] = None
    num_avaliacoes: int = 0
    destaques: dict[str, str] = {}              # Dimensões / Voltagem / Energia (quando houver)
    ficha: dict[str, dict[str, str]] = {}       # ficha técnica completa: grupo -> {atributo: valor}
    pros: list[str] = []
    contras: list[str] = []


def slugify(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_") or "produto"


def parse_preco(texto: str) -> Optional[float]:
    """'R$ 1.234,56' -> 1234.56"""
    m = re.search(r"(\d{1,3}(?:\.\d{3})*|\d+),(\d{2})", texto or "")
    if not m:
        return None
    return float(m.group(1).replace(".", "") + "." + m.group(2))


class BaseScraper(ABC):
    nome: str = "base"

    def __init__(self, headless: bool = True, limite_lojas: int = 10, on_status=None):
        self.headless = headless
        self.limite_lojas = limite_lojas
        self._on_status = on_status

    def _status(self, msg: str) -> None:
        """Notifica a etapa atual (usado pela GUI; ignorado se não houver callback)."""
        if self._on_status:
            self._on_status(msg)

    @abstractmethod
    def listar_candidatos(self, produto: str) -> list[Candidato]:
        """Pesquisa e devolve os produtos relevantes, do mais para o menos relevante."""

    @abstractmethod
    def buscar(self, produto: str, url_produto: str | None = None) -> ResultadoProduto:
        """Abre `url_produto` (ou o candidato mais relevante) e devolve lojas + histórico."""
