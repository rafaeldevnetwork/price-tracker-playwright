"""Cria o .venv (Windows ou Linux), instala dependências e baixa o Chromium.

Uso:  python setup_env.py
"""
import subprocess
import sys
import venv
from pathlib import Path

BASE = Path(__file__).resolve().parent
VENV = BASE / ".venv"


def venv_python() -> Path:
    if sys.platform.startswith("win"):
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def main() -> None:
    py = venv_python()
    if not py.exists():
        print(f"Criando ambiente virtual em {VENV} ...")
        venv.EnvBuilder(with_pip=True).create(VENV)
    run = lambda *a: subprocess.run([str(py), *a], check=True)
    run("-m", "pip", "install", "-r", str(BASE / "requirements.txt"))
    run("-m", "playwright", "install", "chromium")
    if sys.platform.startswith("linux"):
        print("Linux: se faltarem libs do sistema, rode: "
              f"{py} -m playwright install-deps chromium (requer sudo)")
    ativar = (VENV / "Scripts" / "Activate.ps1") if sys.platform.startswith("win") \
        else (VENV / "bin" / "activate")
    print(f"\nPronto. Ative com: {ativar}\nOu rode direto: {py} main.py \"Kindle 11 geração\"")


if __name__ == "__main__":
    main()
