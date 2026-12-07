"""Detalhes do produto: ficha técnica, destaques (dimensões/voltagem/energia) e prós e contras.

Tudo por regras (sem LLM). Funções puras, independentes do site: recebem estruturas simples.
Prós e contras são DERIVADOS dos comentários de clientes carregados na página (heurística por
palavras-chave); o site não publica uma seção de prós/contras.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

# --------------------------------------------------------------------------- ficha técnica
RE_DIM = re.compile(r"^(altura|largura|profundidade|comprimento|espessura|diametro)\b", re.I)
RE_PESO = re.compile(r"^peso\b", re.I)
RE_VOLT = re.compile(r"tens[aã]o|voltagem|\bvolts?\b", re.I)
RE_ENERGIA = re.compile(r"energ|consumo|procel|conpet|inmetro|selo|pot[eê]ncia|\bwatts?\b|"
                        r"\bkwh\b|el[eé]trico", re.I)


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", t)


def _fmt_num(v: str) -> str:
    try:
        f = float(v)
    except ValueError:
        return v
    return f"{f:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def achatar_ficha(attributes: list[dict]) -> dict[str, dict[str, str]]:
    """[{group, values:[{name, values, attributeValues:[{unit}]}]}] -> {grupo: {nome: 'valor un'}}"""
    ficha: dict[str, dict[str, str]] = {}
    for g in attributes or []:
        itens: dict[str, str] = {}
        for v in g.get("values", []):
            unidades = [av.get("unit") or "" for av in v.get("attributeValues", [])]
            partes = []
            for i, val in enumerate(v.get("values", [])):
                un = unidades[i] if i < len(unidades) else ""
                num = _fmt_num(val) if re.fullmatch(r"-?\d+(\.\d+)?", val.strip()) else val
                sep = "" if un in ("", '"') else " "
                partes.append(f"{num}{sep}{un}".strip())
            if partes:
                itens[v.get("name", "?")] = ", ".join(partes)
        if itens:
            ficha[g.get("group", "Outros")] = itens
    return ficha


def _corrigir_unidade_dim(ficha: dict[str, dict[str, str]]) -> None:
    """O site às vezes rotula em 'cm' medidas de aparelhos pequenos (ex.: celular 162,9 cm).
    Se o peso está em gramas e a dimensão em cm, trata-se de mm."""
    for itens in ficha.values():
        peso = next((v for k, v in itens.items() if RE_PESO.match(_norm(k))), "")
        if not re.search(r"\bg$", peso):
            continue
        for k, v in itens.items():
            if RE_DIM.match(_norm(k)) and v.endswith(" cm"):
                itens[k] = v[:-3] + " mm"


def destaques_da_ficha(ficha: dict[str, dict[str, str]]) -> dict[str, str]:
    """Extrai 'Dimensões', 'Voltagem' e 'Energia' quando existirem na ficha."""
    _corrigir_unidade_dim(ficha)
    dims, peso, volt, energia = [], "", [], []
    for itens in ficha.values():
        for nome, valor in itens.items():
            n = _norm(nome).strip()
            m = RE_DIM.match(n)
            if m:
                dims.append((m.group(1)[0].upper(), nome, valor))
            elif RE_PESO.match(n):
                peso = valor
            elif RE_VOLT.search(nome):
                volt.append(valor)
            elif RE_ENERGIA.search(nome):
                energia.append(f"{nome}: {valor}")
    out: dict[str, str] = {}
    if dims or peso:
        unid = dims[0][2].split(" ")[-1] if dims and " " in dims[0][2] else ""
        corpo = " x ".join(f"{l} {v.rsplit(' ', 1)[0] if unid and v.endswith(unid) else v}"
                           for l, _, v in dims)
        out["Dimensões"] = (corpo + (f" {unid}" if corpo and unid else "")
                            + (f" · Peso {peso}" if peso else "")).strip(" ·")
    if volt:
        out["Voltagem"] = "; ".join(dict.fromkeys(volt))
    if energia:
        out["Energia"] = "; ".join(dict.fromkeys(energia))
    return out


# --------------------------------------------------------------------------- prós e contras
ASPECTOS = {
    "Qualidade / acabamento": ["qualidade", "acabamento", "material", "construcao", "robust"],
    "Bateria": ["bateria", "autonomia", "carga"],
    "Tela": ["tela", "display", "brilho", "resolucao"],
    "Desempenho / velocidade": ["desempenho", "rapid", "veloc", "lent", "trava", "fluid"],
    "Câmera": ["camera", "foto", "video"],
    "Custo-benefício / preço": ["preco", "custo", "valor", "barato", "caro", "vale a pena"],
    "Entrega": ["entrega", "chegou", "prazo", "embalagem"],
    "Tamanho / peso": ["tamanho", "leve", "pesad", "compact", "cabe"],
    "Design / aparência": ["design", "lind", "bonit", "visual", "cor "],
    "Facilidade de uso": ["facil", "pratic", "intuitiv", "uso", "usar", "configurar"],
    "Durabilidade": ["durabil", "resistent", "quebr", "defeito", "durou"],
    "Aquecimento": ["esquent", "aquec", "quente"],
    "Som / ruído": ["som", "audio", "barulh", "silenci", "ruido"],
    "Limpeza": ["limpa", "limpez"],
    "Consumo de gás / energia": ["consumo", "economi", "gas ", "energia"],
    "Forno / chama": ["forno", "chama", "boca", "queimador", "assa"],
}
POS = ["bom", "boa", "otim", "excelente", "adorei", "amei", "gostei", "lind", "rapid", "leve",
       "perfeit", "recomend", "maravilh", "confort", "melhor", "eficien", "pratic", "silenci",
       "bonit", "resistent", "vale a pena", "satisf", "atende", "facil", "fluid", "barato",
       "excelent", "top", "show", "incrivel", "surpreend", "duravel"]
NEG = ["ruim", "pessim", "fraco", "lent", "pesad", "caro", "demor", "quebr", "defeito", "esquent",
       "trava", "problema", "decepc", "falta", "nao gostei", "barulh", "dificil", "arranh",
       "fragil", "insatisf", "horrivel", "pior", "atras", "acaba rapido", "acaba um pouco mais rapido",
       "descontent", "devolv", "vazamento", "enferruj", "amassad", "danificad"]
RE_QUEBRA = re.compile(r"[.!?;\n]+|\b(?:mas|porem|contudo|todavia|entretanto|em contrapartida|"
                       r"so que|apesar)\b", re.I)
NEGADORES = ("nao", "nem", "sem", "nunca", "jamais")


def _pontua(clausula_norm: str) -> int:
    toks = clausula_norm.split()
    score = 0
    for i, t in enumerate(toks):
        antes = toks[max(0, i - 2):i]
        neg_antes = any(n in antes for n in NEGADORES)
        if any(t.startswith(p) for p in POS if " " not in p):
            score += -1 if neg_antes else 1
        elif any(t.startswith(n) for n in NEG if " " not in n):
            score += 1 if neg_antes else -1
    for frase in [p for p in POS if " " in p]:
        if frase in clausula_norm:
            score += 1
    for frase in [n for n in NEG if " " in n]:
        if frase in clausula_norm:
            score -= 1
    return score


def pros_e_contras(comentarios: list[dict], nota: float | None, n_avaliacoes: int,
                   maximo: int = 5) -> tuple[list[str], list[str]]:
    pros_c: Counter = Counter()
    cons_c: Counter = Counter()
    exemplo_con: dict[str, str] = {}
    cons_soltos: list[str] = []
    for c in comentarios or []:
        texto = f"{c.get('title') or ''}. {c.get('text') or ''}"
        for cl in RE_QUEBRA.split(texto):
            cl = (cl or "").strip()
            if len(cl) < 6:
                continue
            n = _norm(cl) + " "
            sc = _pontua(n)
            if sc == 0:
                continue
            achados = [a for a, chaves in ASPECTOS.items() if any(k in n for k in chaves)]
            for a in achados:
                (pros_c if sc > 0 else cons_c)[a] += 1
                if sc < 0:
                    exemplo_con.setdefault(a, cl[:110])
            if sc < 0 and not achados and len(cons_soltos) < 3:
                cons_soltos.append(cl[:110])
        # avaliação ruim sem aspecto identificável: guarda o título como contra
        if (c.get("rating") or 5) <= 2 and c.get("title") and len(cons_soltos) < 3:
            cons_soltos.append(str(c["title"])[:110])

    pros = [f"{a} ({n} {'comentário' if n == 1 else 'comentários'} positivo{'' if n == 1 else 's'})"
            for a, n in pros_c.most_common(maximo)]
    contras, usados = [], set()
    for a, _ in cons_c.most_common(maximo):
        ex = exemplo_con.get(a)
        if ex and ex not in usados:  # mesma frase não se repete em vários aspectos
            usados.add(ex)
            contras.append(f"{a}: “{ex}”")
        else:
            contras.append(a)
    cons_soltos = [t for t in cons_soltos if t[:110] not in usados]
    contras += [f"“{t}”" for t in dict.fromkeys(cons_soltos)][: max(0, maximo - len(contras))]

    if nota and n_avaliacoes:
        txt = f"{_fmt_num(str(nota))}/5 em {n_avaliacoes:,}".replace(",", ".") + " avaliações"
        if nota >= 4.5 and n_avaliacoes >= 20:
            pros.insert(0, f"Muito bem avaliado: {txt}")
        elif nota <= 3.5:
            contras.insert(0, f"Avaliação baixa: {txt}")
    return pros[:maximo], contras[:maximo]


# --------------------------------------------------------------------------- fallback: títulos
_NUM = r"\d{1,4}(?:[.,]\d{1,2})?"
RE_DIM_TRIPLA = re.compile(rf"({_NUM})\s*[xX×]\s*({_NUM})(?:\s*[xX×]\s*({_NUM}))?\s*(cm|mm|m)\b")
RE_MEDIDA_UNICA = re.compile(r"\b(\d{2,3}(?:[.,]\d)?)\s?(cm|mm)\b|\b(\d[.,]\d{1,2})\s?m\b", re.I)
RE_VOLT_TITULO = re.compile(r"\b(bivolt|127\s?v|110\s?v|220\s?v|380\s?v)\b", re.I)
RE_ENERGIA_TITULO = re.compile(r"\b(inverter|selo\s+procel(?:\s+[a-e])?|procel(?:\s+[a-e])?|"
                               r"classe\s+[a-e]\+*|eficiencia\s+energetica|economia\s+de\s+energia)\b", re.I)


def destaques_dos_titulos(textos: list[str]) -> dict[str, str]:
    """Lê medidas, voltagem e selo de energia nos TÍTULOS (produto + ofertas), quando a página
    não tem ficha técnica. Os valores são rotulados como vindos do título."""
    out: dict[str, str] = {}
    junto = " | ".join(t for t in textos if t)
    m = RE_DIM_TRIPLA.search(junto)
    if m:
        partes = [g.replace(".", ",") for g in m.groups()[:3] if g]
        out["Dimensões"] = " x ".join(partes) + f" {m.group(4)} (informado no título; ordem não garantida)"
    else:
        achadas = []
        for mm in RE_MEDIDA_UNICA.finditer(junto):
            achadas.append((f"{mm.group(1)} {mm.group(2).lower()}" if mm.group(1)
                            else f"{mm.group(3)} m").replace(".", ","))
        if achadas:
            out["Dimensões"] = ", ".join(dict.fromkeys(achadas)) + " (medida citada no título)"
    volts = [v.upper().replace(" ", "") if v.lower() != "bivolt" else "Bivolt"
             for v in RE_VOLT_TITULO.findall(junto)]
    if volts:
        out["Voltagem"] = ", ".join(dict.fromkeys(volts)) + " (informado no título)"
    en = [re.sub(r"\b([a-e])$", lambda m: m.group(1).upper(), e.strip().capitalize())
          for e in RE_ENERGIA_TITULO.findall(junto)]
    if en:
        out["Energia"] = ", ".join(dict.fromkeys(en)) + " (informado no título)"
    return out
