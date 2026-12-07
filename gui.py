"""Interface gráfica desktop (customtkinter). Uso: python gui.py

Compartilha o núcleo de src/ com a CLI (main.py). O scraping roda em thread separada;
a thread só envia mensagens por uma queue, e a janela as consome via after().
"""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from src import config, database
from src.reporter import brl, nota_texto
from src.scrapers import ScraperError
from src.service import (BuscaResultado, carregar_do_banco, executar_busca, ha_ambiguidade,
                         listar_candidatos)

VERDE, LARANJA, CINZA = "#2fa572", "#e8890c", ("gray40", "gray70")
LIMITES = ["3", "5", "10", "15", "20"]
FONTES = {"Buscapé": "buscape", "Zoom": "zoom", "Ambos": "ambos"}


def abrir_pasta(pasta: Path) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(pasta)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(pasta)])
    else:
        subprocess.Popen(["xdg-open", str(pasta)])


class Card(ctk.CTkFrame):
    def __init__(self, master, titulo: str):
        super().__init__(master, corner_radius=12)
        ctk.CTkLabel(self, text=titulo, font=ctk.CTkFont(size=12), text_color=CINZA).pack(
            padx=14, pady=(10, 0), anchor="w")
        self.valor = ctk.CTkLabel(self, text="—", font=ctk.CTkFont(size=22, weight="bold"),
                                  wraplength=220, justify="left")
        self.valor.pack(padx=14, pady=(2, 12), anchor="w")

    def set(self, texto: str, cor=None) -> None:
        self.valor.configure(text=texto, text_color=cor if cor else ("gray10", "gray95"))


class App(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title("Monitor de Preços")
        self.geometry("1200x820")
        self.minsize(1000, 700)

        self.fila: queue.Queue = queue.Queue()
        self.ocupado = False
        self._img_orig: Image.Image | None = None
        self._img_ref = None
        self._resize_job = None

        self._montar_topo()
        self._montar_busca()
        self._montar_resultados()
        self.after(100, self._processar_fila)

    # ------------------------------------------------------------------ UI
    def _montar_topo(self) -> None:
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=24, pady=(16, 0))
        box = ctk.CTkFrame(top, fg_color="transparent")
        box.pack(side="left")
        ctk.CTkLabel(box, text="Monitor de Preços", font=ctk.CTkFont(size=28, weight="bold")
                     ).pack(anchor="w")
        ctk.CTkLabel(box, text="Compare lojas e veja se é um bom momento para comprar, "
                     "com base no histórico de 6 meses.", text_color=CINZA).pack(anchor="w")
        self.tema = ctk.CTkOptionMenu(top, values=["Dark", "Light", "System"], width=100,
                                      command=lambda v: ctk.set_appearance_mode(v))
        self.tema.set("Dark")
        self.tema.pack(side="right", anchor="n")

    def _montar_busca(self) -> None:
        f = ctk.CTkFrame(self, fg_color="transparent")
        f.pack(fill="x", padx=24, pady=(18, 0))
        linha = ctk.CTkFrame(f, fg_color="transparent")
        linha.pack(fill="x")
        self.entry = ctk.CTkEntry(linha, height=44, font=ctk.CTkFont(size=15),
                                  placeholder_text="Ex.: Monitor Dell 27 4K")
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.entry.bind("<Return>", lambda _e: self.iniciar_busca())
        self.btn_buscar = ctk.CTkButton(linha, text="Buscar Melhores Preços", height=44,
                                        font=ctk.CTkFont(size=14, weight="bold"),
                                        command=self.iniciar_busca)
        self.btn_buscar.pack(side="left")

        op = ctk.CTkFrame(f, fg_color="transparent")
        op.pack(fill="x", pady=(10, 0))
        self.var_visivel = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(op, text="Modo visível / debug", variable=self.var_visivel
                        ).pack(side="left", padx=(0, 20))
        ctk.CTkLabel(op, text="Site:").pack(side="left")
        self.fonte = ctk.CTkOptionMenu(op, values=list(FONTES), width=110)
        self.fonte.set("Buscapé")
        self.fonte.pack(side="left", padx=(8, 20))
        ctk.CTkLabel(op, text="Limite de lojas:").pack(side="left")
        self.limite = ctk.CTkOptionMenu(op, values=LIMITES, width=70)
        self.limite.set(str(config.DEFAULT_STORE_LIMIT))
        self.limite.pack(side="left", padx=8)
        ctk.CTkButton(op, text="Buscas anteriores", width=140, fg_color="transparent",
                      border_width=1, text_color=("gray10", "gray90"),
                      command=self.abrir_historico).pack(side="right")
        ctk.CTkButton(op, text="Abrir pasta reports/", width=150, fg_color="transparent",
                      border_width=1, text_color=("gray10", "gray90"),
                      command=lambda: self._seguro(lambda: abrir_pasta(config.REPORTS_DIR))
                      ).pack(side="right", padx=8)

        self.progresso = ctk.CTkProgressBar(f, mode="indeterminate")
        self.progresso.pack(fill="x", pady=(14, 4))
        self.progresso.set(0)
        self.status = ctk.CTkLabel(f, text="Pronto. Digite um produto e pressione Enter.",
                                   text_color=CINZA, anchor="w")
        self.status.pack(fill="x")
        self.avisos = ctk.CTkLabel(f, text="", text_color=LARANJA, anchor="w", justify="left",
                                   wraplength=1100)
        self.avisos.pack(fill="x")

    def _montar_resultados(self) -> None:
        cards = ctk.CTkFrame(self, fg_color="transparent")
        cards.pack(fill="x", padx=24, pady=(14, 0))
        self.cards = {}
        for i, t in enumerate(("Menor preço atual", "Menor preço em 6 meses",
                               "Média em 6 meses", "Veredito")):
            c = Card(cards, t)
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            cards.columnconfigure(i, weight=1, uniform="card")
            self.cards[t] = c

        corpo = ctk.CTkFrame(self, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=24, pady=14)
        corpo.columnconfigure(0, weight=2, uniform="col")
        corpo.columnconfigure(1, weight=3, uniform="col")
        corpo.rowconfigure(0, weight=1)

        self.lista = ctk.CTkScrollableFrame(corpo, label_text="Lojas mais baratas")
        self.lista.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        self.painel_graf = ctk.CTkFrame(corpo)
        self.painel_graf.grid(row=0, column=1, sticky="nsew")
        self.lbl_nome = ctk.CTkLabel(self.painel_graf, text="", font=ctk.CTkFont(weight="bold"),
                                     wraplength=520)
        self.lbl_nome.pack(pady=(10, 0))
        self.lbl_nota = ctk.CTkLabel(self.painel_graf, text="", text_color="#f5b301")
        self.lbl_nota.pack()
        self.abas = ctk.CTkTabview(self.painel_graf)
        self.abas.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        aba_h = self.abas.add("Histórico de preços")
        aba_d = self.abas.add("Detalhes e avaliações")
        self.lbl_img = ctk.CTkLabel(aba_h, text="O gráfico de 6 meses aparece aqui.",
                                    text_color=CINZA)
        self.lbl_img.pack(fill="both", expand=True)
        self.detalhes = ctk.CTkScrollableFrame(aba_d, fg_color="transparent")
        self.detalhes.pack(fill="both", expand=True)
        self.painel_graf.bind("<Configure>", self._on_resize)

    # --------------------------------------------------------------- ações
    def _seguro(self, fn) -> None:
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            self._set_status(f"Erro: {e}", erro=True)

    def _set_status(self, msg: str, erro: bool = False) -> None:
        self.status.configure(text=msg, text_color="#e5484d" if erro else CINZA)
        if erro or not msg.startswith("Concluído"):
            self.avisos.configure(text="")

    def _copiar_link(self, url: str, loja: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(url)
        self.update()  # mantém o conteúdo na área de transferência
        self._set_status(f"Link da oferta de {loja} copiado para a área de transferência.")

    def _set_ocupado(self, v: bool) -> None:
        self.ocupado = v
        self.btn_buscar.configure(state="disabled" if v else "normal",
                                  text="Buscando..." if v else "Buscar Melhores Preços")
        if v:
            self.progresso.configure(mode="indeterminate")
            self.progresso.start()
        else:
            self.progresso.stop()
            self.progresso.configure(mode="determinate")
            self.progresso.set(0)

    def iniciar_busca(self) -> None:
        produto = self.entry.get().strip()
        if self.ocupado:
            return
        if not produto:
            self._set_status("Digite o nome de um produto.", erro=True)
            return
        self._set_ocupado(True)
        self._set_status("Iniciando...")
        args = (produto, not self.var_visivel.get(), int(self.limite.get()), FONTES[self.fonte.get()])
        threading.Thread(target=self._worker_candidatos, args=args, daemon=True).start()

    def _worker_candidatos(self, produto: str, headless: bool, limite: int, fonte: str) -> None:
        """Passo 1: lista os produtos. Se a busca for genérica (vários empates), o usuário escolhe."""
        try:
            cb = lambda m: self.fila.put(("status", m))  # noqa: E731
            cands = listar_candidatos(produto, headless, fonte, on_status=cb)
            if ha_ambiguidade(cands):
                self.fila.put(("candidatos", (produto, headless, limite, fonte, cands)))
            else:
                self._worker_busca(produto, headless, limite, fonte, cands[0].url)
        except ScraperError as e:
            self.fila.put(("erro", str(e)))
        except Exception as e:  # noqa: BLE001
            self.fila.put(("erro", f"Erro inesperado: {type(e).__name__}: {e}"))

    def _worker_busca(self, produto: str, headless: bool, limite: int, fonte: str,
                      url: str | None = None) -> None:
        try:
            r = executar_busca(produto, headless, limite, fonte,
                               on_status=lambda m: self.fila.put(("status", m)), url_produto=url)
            self.fila.put(("ok", r))
        except ScraperError as e:
            self.fila.put(("erro", str(e)))
        except Exception as e:  # noqa: BLE001
            self.fila.put(("erro", f"Erro inesperado: {type(e).__name__}: {e}"))

    def _worker_banco(self, slug: str, fonte: str, limite: int) -> None:
        try:
            self.fila.put(("ok", carregar_do_banco(slug, fonte, limite)))
        except Exception as e:  # noqa: BLE001
            self.fila.put(("erro", f"Erro ao carregar do banco: {e}"))

    def _processar_fila(self) -> None:
        try:
            while True:
                tipo, dado = self.fila.get_nowait()
                if tipo == "status":
                    self._set_status(dado)
                elif tipo == "candidatos":
                    self._escolher_produto(*dado)
                elif tipo == "ok":
                    self._set_ocupado(False)
                    self._mostrar(dado)
                elif tipo == "erro":
                    self._set_ocupado(False)
                    self._set_status(dado, erro=True)
        except queue.Empty:
            pass
        self.after(100, self._processar_fila)

    def _escolher_produto(self, produto, headless, limite, fonte, cands) -> None:
        """Busca genérica: mostra as opções e deixa o usuário escolher."""
        self._set_status("Vários produtos encontrados. Escolha qual analisar.")
        win = ctk.CTkToplevel(self)
        win.title("Escolha o produto")
        win.geometry("700x520")
        win.after(100, win.lift)
        win.grab_set()
        ctk.CTkLabel(win, text=f"Resultados para '{produto}' — qual você quer comparar?",
                     font=ctk.CTkFont(weight="bold")).pack(pady=(12, 0), padx=12, anchor="w")
        lista = ctk.CTkScrollableFrame(win)
        lista.pack(fill="both", expand=True, padx=12, pady=12)
        escolhido = {"ok": False}

        def escolher(url):
            escolhido["ok"] = True
            win.destroy()
            self._set_status("Analisando o produto escolhido...")
            threading.Thread(target=self._worker_busca, daemon=True,
                             args=(produto, headless, limite, fonte, url)).start()

        def fechar():
            win.destroy()
            if not escolhido["ok"]:
                self._set_ocupado(False)
                self._set_status("Busca cancelada.")

        win.protocol("WM_DELETE_WINDOW", fechar)
        for c in cands[:15]:
            preco = f"a partir de {brl(c.preco)}" if c.preco else "preço indisponível"
            ctk.CTkButton(lista, anchor="w", height=52, fg_color="transparent", border_width=1,
                          text_color=("gray10", "gray90"),
                          text=f"{c.nome[:80]}\n{preco}",
                          command=lambda u=c.url: escolher(u)).pack(fill="x", pady=3)

    # ------------------------------------------------------------ resultado
    def _mostrar(self, r: BuscaResultado) -> None:
        an = r.analise
        atual = r.lojas[0].preco_vista if r.lojas else None
        self.cards["Menor preço atual"].set(brl(atual))
        if an:
            self.cards["Menor preço em 6 meses"].set(brl(an.minimo))
            self.cards["Média em 6 meses"].set(brl(an.media))
            bom = an.status.startswith("Bom")
            self.cards["Veredito"].set(an.status, VERDE if bom else LARANJA)
        else:
            for t in ("Menor preço em 6 meses", "Média em 6 meses"):
                self.cards[t].set("—")
            self.cards["Veredito"].set("Sem histórico", CINZA)

        for w in self.lista.winfo_children():
            w.destroy()
        for i, l in enumerate(r.lojas, 1):
            linha = ctk.CTkFrame(self.lista, corner_radius=10)
            linha.pack(fill="x", pady=4, padx=2)
            info = ctk.CTkFrame(linha, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=10, pady=8)
            ctk.CTkLabel(info, text=f"{i}. {l.loja}", font=ctk.CTkFont(weight="bold"),
                         anchor="w").pack(fill="x")
            ctk.CTkLabel(info, text=brl(l.preco_vista) + " à vista",
                         font=ctk.CTkFont(size=16, weight="bold"),
                         text_color=VERDE if i == 1 else ("gray10", "gray95"), anchor="w"
                         ).pack(fill="x")
            parc = (f"ou {l.parcelas} — total {brl(l.preco_parcelado)}" if l.preco_parcelado
                    else "Sem parcelamento informado")
            ctk.CTkLabel(info, text=parc, text_color=CINZA, anchor="w").pack(fill="x")
            botoes = ctk.CTkFrame(linha, fg_color="transparent")
            botoes.pack(side="right", padx=10)
            estado = "normal" if l.url else "disabled"
            ctk.CTkButton(botoes, text="Abrir Oferta", width=110, state=estado,
                          command=lambda u=l.url: webbrowser.open(u)).pack(pady=(0, 4))
            ctk.CTkButton(botoes, text="Copiar Link", width=110, state=estado,
                          fg_color="transparent", border_width=1,
                          text_color=("gray10", "gray90"),
                          command=lambda u=l.url, n=l.loja: self._copiar_link(u, n)).pack()

        self.lbl_nome.configure(text=r.res.nome)
        self.lbl_nota.configure(text=("★ " + nota_texto(r.res)) if r.res.nota else "Sem avaliações")
        self._mostrar_detalhes(r.res)
        if r.png and r.png.exists():
            with Image.open(r.png) as im:
                self._img_orig = im.copy()
            self._render_imagem()
        else:
            self._img_orig = None
            self.lbl_img.configure(image=None, text="Sem histórico para gerar o gráfico.")
        avisos = "\n".join("⚠ " + a for a in r.res.avisos + (an.avisos if an else []))
        self._set_status(f"Concluído: {len(r.lojas)} loja(s) encontrada(s).")
        self.avisos.configure(text=avisos)

    def _secao(self, titulo: str, linhas: list[str], cor=None) -> None:
        ctk.CTkLabel(self.detalhes, text=titulo, font=ctk.CTkFont(size=14, weight="bold"),
                     text_color=cor or ("gray10", "gray95"), anchor="w").pack(fill="x", pady=(10, 2))
        for x in linhas:
            ctk.CTkLabel(self.detalhes, text=x, anchor="w", justify="left", wraplength=480
                         ).pack(fill="x", padx=(8, 0))

    def _mostrar_detalhes(self, res) -> None:
        for w in self.detalhes.winfo_children():
            w.destroy()
        sem_aval = not res.nota and not res.num_avaliacoes
        self._secao("Avaliação", ["Este produto ainda não tem avaliações de clientes no site."]
                    if sem_aval else [nota_texto(res)])
        if res.destaques:
            self._secao("Principais características",
                        [f"{k}: {v}" for k, v in res.destaques.items()])
        if not res.ficha:
            self._secao("Ficha técnica", [
                "O site não publica ficha técnica para este produto (comum em móveis e itens de "
                "marketplace)." + ("" if res.destaques else " Nenhuma medida, voltagem ou selo de "
                                   "energia foi citado nos títulos dos anúncios.")], CINZA)
        if sem_aval:
            self._secao("Prós e contras", ["Sem comentários de clientes para analisar."], CINZA)
        else:
            self._secao("Prós (derivados dos comentários de clientes)",
                        ["+ " + x for x in res.pros] or ["Nenhum destaque positivo identificado."],
                        VERDE)
            self._secao("Contras (derivados dos comentários de clientes)",
                        ["- " + x for x in res.contras] or
                        ["Nenhum ponto negativo relevante nos comentários analisados."], "#e5484d")
        for grupo, itens in res.ficha.items():
            self._secao(grupo, [f"{k}: {v}" for k, v in itens.items()], CINZA)

    def _on_resize(self, _e) -> None:
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(150, self._render_imagem)

    def _render_imagem(self) -> None:
        self._resize_job = None
        if self._img_orig is None:
            return
        w = max(self.painel_graf.winfo_width() - 30, 200)
        h = max(self.painel_graf.winfo_height() - 150, 150)
        ow, oh = self._img_orig.size
        esc = min(w / ow, h / oh)
        tam = (max(int(ow * esc), 1), max(int(oh * esc), 1))
        self._img_ref = ctk.CTkImage(light_image=self._img_orig, dark_image=self._img_orig,
                                     size=tam)
        self.lbl_img.configure(image=self._img_ref, text="")

    # ------------------------------------------------------------ histórico
    def abrir_historico(self) -> None:
        try:
            buscas = database.buscas_anteriores()
        except Exception as e:  # noqa: BLE001
            self._set_status(f"Erro ao ler o banco: {e}", erro=True)
            return
        win = ctk.CTkToplevel(self)
        win.title("Buscas anteriores")
        win.geometry("560x420")
        win.after(100, win.lift)
        lista = ctk.CTkScrollableFrame(win)
        lista.pack(fill="both", expand=True, padx=12, pady=12)
        if not buscas:
            ctk.CTkLabel(lista, text="Nenhuma busca salva ainda.").pack(pady=20)
        for b in buscas:
            def abrir(b=b):
                win.destroy()
                if self.ocupado:
                    return
                self._set_ocupado(True)
                self._set_status(f"Carregando '{b['nome']}' do banco...")
                threading.Thread(target=self._worker_banco, daemon=True,
                                 args=(b["slug"], b["fonte"], int(self.limite.get()))).start()
            ctk.CTkButton(lista, anchor="w", height=48, fg_color="transparent", border_width=1,
                          text_color=("gray10", "gray90"),
                          text=f"{b['nome'][:60]}\n{b['fonte']} · última coleta {b['ultima']}",
                          command=abrir).pack(fill="x", pady=3)


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
