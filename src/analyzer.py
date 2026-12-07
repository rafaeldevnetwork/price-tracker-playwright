"""Métricas dos últimos 6 meses e filtragem de outliers."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean

from . import config


@dataclass
class Analise:
    pontos: list[tuple[date, float]]   # já filtrados e dentro da janela
    removidos: int
    minimo: float
    maximo: float
    media: float
    atual: float
    status: str
    dias_cobertos: int
    avisos: list[str]


def filtrar_outliers(pontos: list[tuple[date, float]]) -> list[tuple[date, float]]:
    if len(pontos) < 8:
        return pontos
    v = sorted(p for _, p in pontos)
    q1, q3 = v[len(v) // 4], v[(3 * len(v)) // 4]
    iqr = q3 - q1
    lo, hi = q1 - config.OUTLIER_IQR_FACTOR * iqr, q3 + config.OUTLIER_IQR_FACTOR * iqr
    return [(d, p) for d, p in pontos if lo <= p <= hi]


def analisar(historico: list[tuple[date, float]], preco_atual: float) -> Analise | None:
    avisos: list[str] = []
    corte = date.today() - timedelta(days=config.HISTORY_DAYS)
    janela = sorted((d, p) for d, p in historico if d >= corte and p > 0)
    if not janela:
        return None
    filtrados = filtrar_outliers(janela)
    removidos = len(janela) - len(filtrados)
    dias = (filtrados[-1][0] - filtrados[0][0]).days
    if dias < config.HISTORY_DAYS * 0.8:
        avisos.append(f"O site só tem {dias} dias de histórico para este produto (menos que os "
                      f"{config.HISTORY_DAYS} dias desejados): as estatísticas valem apenas para esse período.")
    precos = [p for _, p in filtrados]
    media = mean(precos)
    status = "Bom momento para compra" if preco_atual <= media else "Acima da média"
    return Analise(filtrados, removidos, min(precos), max(precos), media, preco_atual,
                   status, dias, avisos)
