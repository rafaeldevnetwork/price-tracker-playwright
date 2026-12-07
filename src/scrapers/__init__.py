from .base import BaseScraper, Candidato, Loja, PontoHistorico, ResultadoProduto, ScraperError
from .buscape import BuscapeScraper
from .zoom import ZoomScraper

SCRAPERS = {"buscape": BuscapeScraper, "zoom": ZoomScraper}

__all__ = ["BaseScraper", "Candidato", "Loja", "PontoHistorico", "ResultadoProduto",
           "ScraperError", "BuscapeScraper", "ZoomScraper", "SCRAPERS"]
