"""Configurações centrais. Todos os caminhos usam pathlib.Path."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
REPORTS_DIR = BASE_DIR / "reports"
DB_PATH = DATA_DIR / "precos.db"
DEBUG_DIR = DATA_DIR / "debug"  # screenshots/HTML salvos em caso de falha

# Timeouts (ms)
NAV_TIMEOUT_MS = 45_000
SELECTOR_TIMEOUT_MS = 15_000
HISTORY_WAIT_MS = 8_000

HISTORY_DAYS = 180
DEFAULT_STORE_LIMIT = 10

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36",
]
VIEWPORT = {"width": 1366, "height": 900}
LOCALE = "pt-BR"
TIMEZONE = "America/Sao_Paulo"

# Palavras que indicam acessório; ignoradas se o usuário as citar na busca.
EXCLUDE_KEYWORDS = [
    "capa", "case", "cabo", "suporte", "pelicula", "película", "protetor",
    "carregador", "fonte", "adaptador", "bolsa", "mochila", "kit", "cover",
    "tampa", "bateria", "controle", "refil", "filtro", "pulseira", "caneta",
    "usado", "seminovo", "peça", "peca",
]

# Filtro de outliers (IQR)
OUTLIER_IQR_FACTOR = 1.5
