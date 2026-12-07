"""Scraper do Zoom (zoom.com.br).

O Zoom pertence ao mesmo grupo do Buscapé e usa a MESMA plataforma: mesmos data-testid, mesma API de
histórico (api-v1.zoom.com.br) e mesmo __NEXT_DATA__. Por isso reaproveita o scraper do Buscapé,
trocando apenas o domínio. Se o Zoom divergir do Buscapé no futuro, sobrescreva aqui as constantes/
métodos específicos (os seletores ficam em buscape.py).
"""
from .buscape import BuscapeScraper


class ZoomScraper(BuscapeScraper):
    nome = "zoom"
    base_url = "https://www.zoom.com.br"
