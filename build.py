#!/usr/bin/env python3
"""Gerador do site Kaevy3D (GitHub Pages, subdiretório /kaevy3d-catalogo/).

Lê SÓ arquivos do repositório:
  config.json    -> configuração comercial (Instagram, WhatsApp, retirada, modo de compra, GA4...)
  produtos.json  -> fonte única dos produtos (preço, textos, galeria, categoria)
  assets/        -> site.css e site.js (escritos à mão, não são gerados)

Gera: index.html, produto/<id>/index.html, politicas/*/index.html, 404.html, sitemap.xml, robots.txt

Uso:  python3 build.py            (valida os dados e regenera tudo)
      python3 build.py --checar   (só valida, não escreve)
"""
import hashlib
import html
import json
import sys
from urllib.parse import quote
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
CFG = json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))
DADOS = json.loads((RAIZ / "produtos.json").read_text(encoding="utf-8"))
CATS = DADOS["categorias"]
HOJE = date.today().strftime("%d/%m/%Y")
BASE_URL = CFG["base_url"].rstrip("/") + "/"
LOCAL = CFG["local_retirada"]
IG = f"https://www.instagram.com/{CFG['instagram']}/"
WHATS = "".join(ch for ch in CFG.get("whatsapp", "") if ch.isdigit())
esc = html.escape
VER = {n: hashlib.md5((RAIZ / "assets" / n).read_bytes()).hexdigest()[:8] for n in ("site.css", "site.js")}


# ---------------------------------------------------------------- dados e validação
def preco_de(p):
    if p.get("preco_manual"):
        return round(float(p["preco_manual"]), 2)
    # integração opcional e local com o banco de custos do squad (não usada na vitrine pública)
    try:
        sq = Path(DADOS.get("catalogo_squad", ""))
        sys.path.insert(0, str(sq / "tools"))
        import margin_dashboard as m  # noqa
        c = json.loads((sq / "pipeline/data/produtos-catalogo.json").read_text(encoding="utf-8"))["produtos"][p["id"]]
        return m.preco_site("Facebook", m.unit_cost({"gramas": c["gramas"], "horas": c["horas"]}))
    except Exception as e:
        raise SystemExit(f"ERRO: {p['id']} sem preco_manual e o banco do squad não está disponível ({e}).")


erros = []
OBRIG = ["id", "nome", "titulo", "categoria", "galeria", "headline", "descricao", "caracteristicas", "seo_description"]
PRODS = []
for p in sorted(DADOS["produtos"], key=lambda x: x.get("ordem", 99)):
    if not p.get("ativo", True):
        continue
    for k in OBRIG:
        if not p.get(k):
            erros.append(f"{p.get('id', '?')}: campo obrigatório vazio: {k}")
    if p.get("categoria") not in CATS:
        erros.append(f"{p['id']}: categoria inexistente {p.get('categoria')}")
    for g in p.get("galeria", []):
        for suf in (".jpg", ".webp", "-600.jpg", "-600.webp"):
            if not (RAIZ / (g["src"] + suf)).exists():
                erros.append(f"{p['id']}: imagem não encontrada {g['src']}{suf}")
    if p.get("card_vertical"):
        for suf in (".jpg", ".webp", "-600.jpg", "-600.webp"):
            if not (RAIZ / (p["card_vertical"] + suf)).exists():
                erros.append(f"{p['id']}: imagem não encontrada {p['card_vertical']}{suf}")
    v = p.get("video")
    if v:
        for k in ("src", "poster"):
            if not (RAIZ / v.get(k, "")).is_file():
                erros.append(f"{p['id']}: vídeo/poster não encontrado {v.get(k)}")
    p = dict(p)
    p["preco"] = preco_de(p)
    sh = p.get("shopee")
    p["eco"] = round((sh - p["preco"]) / sh * 100) if (CFG.get("comparacao_shopee") and sh and sh > p["preco"]) else 0
    p["eco_rs"] = round(sh - p["preco"], 2) if p["eco"] else 0
    PRODS.append(p)
if len({p["id"] for p in PRODS}) != len(PRODS):
    erros.append("ids duplicados")
if erros:
    raise SystemExit("Dados inválidos:\n  " + "\n  ".join(erros))
POR_ID = {p["id"]: p for p in PRODS}
MAX_ECO = max((p["eco"] for p in PRODS), default=0)
if "--checar" in sys.argv:
    print(f"OK: {len(PRODS)} produtos válidos.")
    sys.exit(0)


def brl(v):
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------- peças de HTML
def _svg(d, extra=""):
    return f'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"{extra}>{d}</svg>'


ICON = {
    "sacola": _svg('<path d="M6 7h12l-1 13H7L6 7z"/><path d="M9 7a3 3 0 0 1 6 0"/>'),
    "menu": _svg('<path d="M4 7h16M4 12h16M4 17h16"/>'),
    "lupa": _svg('<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5M11 8v6M8 11h6"/>'),
    "mais": _svg('<path d="M12 5v14M5 12h14"/>'),
    "ant": _svg('<path d="M15 5l-7 7 7 7"/>'),
    "prox": _svg('<path d="M9 5l7 7-7 7"/>'),
    "fechar": _svg('<path d="M6 6l12 12M18 6L6 18"/>'),
    "fora": _svg('<path d="M8 16L17 7M9 7h8v8"/>'),
    "play": '<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" aria-hidden="true"><path d="M8 5.5v13l11-6.5z"/></svg>',
}
CANAIS = bool(CFG.get("mostrar_marketplaces"))


def _medida_webp(f):
    """Largura e altura de um WebP com transparência (cabeçalho VP8X), sem depender de biblioteca de imagem."""
    d = f.read_bytes()[:30]
    if d[12:16] != b"VP8X":
        raise SystemExit(f"{f}: o recorte da régua precisa ser WebP com transparência")
    return 1 + int.from_bytes(d[24:27], "little"), 1 + int.from_bytes(d[27:30], "little")


MEDIDAS = {f.stem: _medida_webp(f) for f in (RAIZ / "img/escala").glob("*.webp")}


def curto(p):
    return p.get("nome_curto") or p["nome"]


def tamanho(p):
    """Medida curta do card: "tamanho_card" quando existe, senão a altura."""
    return p.get("tamanho_card") or (f'{p["altura_cm"]} cm de altura' if p.get("altura_cm") else "")


def pic(pre, base, alt, sizes, w=1200, h=1200, eager=False):
    """<picture> com WebP + JPG em 600 e 1200 px. `base` = caminho sem extensão."""
    b = pre + base
    carga = 'fetchpriority="high" decoding="async"' if eager else 'loading="lazy" decoding="async"'
    return (f'<picture><source type="image/webp" srcset="{b}-600.webp 600w, {b}.webp 1200w" sizes="{sizes}">'
            f'<img src="{b}-600.jpg" srcset="{b}-600.jpg 600w, {b}.jpg 1200w" sizes="{sizes}" alt="{esc(alt)}" width="{w}" height="{h}" {carga}>'
            f'</picture>')


def dados_json(pre):
    cfg = {"instagram": CFG["instagram"], "whatsapp": WHATS, "local": LOCAL, "ga4": CFG.get("ga4_id", ""),
           "consentimento": CFG.get("analytics_exigir_consentimento", True), "privacidade": pre + "politicas/privacidade/"}
    cat = [{"id": p["id"], "nome": p["nome"], "preco": p["preco"], "categoria": p["categoria"],
            "thumb": pre + p["galeria"][0]["src"] + "-600", **({"extras": p["extras"]} if p.get("extras") else {})} for p in PRODS]
    j = lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
    return f'<script type="application/json" id="cfg">{j(cfg)}</script>\n<script type="application/json" id="catalogo">{j(cat)}</script>'


def head(pre, titulo, desc, url, og_img, ld=None, preload=""):
    # GA4 não é carregado aqui: o site.js só carrega o gtag depois do consentimento do visitante (ver README).
    lds = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in (ld or []))
    return f'''<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(titulo)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{url}">
<meta name="theme-color" content="#C4D9F5">
<meta property="og:type" content="website">
<meta property="og:locale" content="pt_BR">
<meta property="og:site_name" content="Kaevy3D">
<meta property="og:title" content="{esc(titulo)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{og_img}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" type="image/png" href="{pre}img/favicon.png">
<link rel="apple-touch-icon" href="{pre}img/apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700&family=Gabarito:wght@700;800;900&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{pre}assets/site.css?v={VER['site.css']}">
{lds}{preload}
</head>'''


def link_cat(pre, cat, eh_home):
    return f'href="#vitrine" data-ir-cat="{cat}"' if eh_home else f'href="{pre}?cat={cat}#vitrine"'


def wa(texto=""):
    return f"https://wa.me/{WHATS}" + (f"?text={quote(texto)}" if texto else "")


def botao_contato(rotulo, local, classe="btn btn-pri", texto=""):
    """Botão de conversa: WhatsApp quando existe número, senão Instagram."""
    if WHATS:
        return f'<a class="{classe}" href="{wa(texto)}" target="_blank" rel="noopener" data-contato="whatsapp" data-local="{local}">{esc(rotulo)}</a>'
    return f'<a class="{classe}" href="{IG}" target="_blank" rel="noopener" data-contato="instagram" data-local="{local}">{esc(rotulo)}</a>'


def cabecalho(pre, eh_home=False):
    base = "" if eh_home else (pre or "./")
    todos = 'href="#vitrine" data-ir-cat="todos"' if eh_home else f'href="{pre}#vitrine"'
    itens = (f'<li><a {todos}>Peças</a></li><li><a href="{base}#personalizados">Personalizados</a></li>'
             f'<li><a href="{base}#como-comprar">Como comprar</a></li>')
    sacola = (f'<button class="ic-btn sacola-btn" type="button" aria-label="Abrir sacola">{ICON["sacola"]}<span class="n"></span></button>' if WHATS else "")
    rot = "WhatsApp" if WHATS else "@" + CFG["instagram"]
    contato = botao_contato(rot, "cabecalho", "btn btn-sec contato")
    itens += f'<li class="so-cel">{botao_contato(rot, "menu", "")}</li>'
    return f'''<a class="pular" href="#conteudo">Pular para o conteúdo</a>
<header class="cab">
  <div class="wrap in">
    <a class="logo" href="{pre or './'}" aria-label="Kaevy3D, página inicial"><img src="{pre}img/logo.svg" alt="Kaevy3D" width="372" height="100"></a>
    <nav id="menu-principal" aria-label="Principal"><ul>{itens}</ul></nav>
    <div class="acoes-cab">{contato}{sacola}
      <button class="ic-btn menu-btn" type="button" aria-expanded="false" aria-controls="menu-principal" aria-label="Abrir menu">{ICON["menu"]}</button></div>
  </div>
</header>'''


def rodape(pre, eh_home=False):
    navs = "".join(f'<li><a {link_cat(pre, k, eh_home)}>{esc(v["nome"])}</a></li>' for k, v in CATS.items())
    base = "" if eh_home else (pre or "./")
    todos = 'href="#vitrine" data-ir-cat="todos"' if eh_home else f'href="{pre}#vitrine"'
    whats = f'<li><a href="{wa()}" target="_blank" rel="noopener" data-contato="whatsapp" data-local="rodape">WhatsApp</a></li>' if WHATS else ""
    loja = (f'<li><a href="{CFG["shopee_loja"]}" target="_blank" rel="noopener">Loja na Shopee</a></li>' if CANAIS and CFG.get("shopee_loja") else "")
    return f'''<footer class="rod">
  <div class="wrap">
    <div class="rod-topo">
      <a class="marca-rod" href="{pre or './'}" aria-label="Kaevy3D, página inicial"><img src="{pre}img/logo-branco.svg" alt="Kaevy3D" width="372" height="100" loading="lazy"></a>
      <div class="rod-cols">
        <div><h2>Peças</h2><ul><li><a {todos}>Todas</a></li>{navs}<li><a href="{base}#personalizados">Personalizados</a></li></ul></div>
        <div><h2>Atendimento</h2><ul>{whats}<li><a href="{IG}" target="_blank" rel="noopener" data-contato="instagram" data-local="rodape">Instagram @{esc(CFG["instagram"])}</a></li>{loja}<li>{esc(LOCAL)}</li></ul></div>
        <div><h2>Informações</h2><ul><li><a href="{pre}politicas/retirada/">Política de retirada</a></li><li><a href="{pre}politicas/trocas/">Trocas e devoluções</a></li><li><a href="{pre}politicas/privacidade/">Privacidade</a></li></ul></div>
      </div>
    </div>
    <div class="legal">
      <p>Peças decorativas produzidas por impressão 3D em PLA. Pequenas linhas de camada e variações de acabamento são características possíveis desse processo. Não são brinquedos.</p>
      <p>Produtos independentes, sem vínculo com os detentores das marcas e personagens representados.</p>
      <p>© {date.today().year} Kaevy3D, {esc(LOCAL)}</p>
    </div>
  </div>
</footer>'''


def sacola_html():
    if not WHATS:
        return ""
    return f'''<div class="veu" hidden></div>
<aside class="sacola" aria-label="Sacola" aria-live="polite">
  <header><b>Sua sacola</b><button type="button" class="ic-btn fechar-sacola" aria-label="Fechar sacola">{ICON["fechar"]}</button></header>
  <div class="itens"></div>
  <footer><div class="total"><span>Total estimado</span><b data-sacola-total>R$ 0,00</b></div>
    <p class="mudo">Retirada em {esc(LOCAL)}, sem entrega. Disponibilidade e pagamento confirmados na conversa.</p>
    <a class="btn btn-pri btn-bloco" data-sacola-enviar data-contato="whatsapp" href="#" target="_blank" rel="noopener">Enviar pedido pelo WhatsApp</a></footer>
</aside>'''


def pagina(pre, titulo, desc, url, og, corpo, eh_home=False, ld=None, extra_json="", preload="", classe=""):
    return f'''{head(pre, titulo, desc, url, og, ld, preload)}
<body class="{'inicio' if eh_home else classe}">
{cabecalho(pre, eh_home)}
<main id="conteudo">
{corpo}
</main>
{rodape(pre, eh_home)}
{sacola_html()}
{dados_json(pre)}
{extra_json}
<script src="{pre}assets/site.js?v={VER['site.js']}" defer></script>
</body>
</html>
'''


# ---------------------------------------------------------------- régua: peças na mesma escala
def na_regua(p):
    return bool(p.get("altura_cm")) and p["id"] in MEDIDAS


def regua_do_produto(p):
    """Peças da régua na página do produto. Quem tem regua_so_na_propria não entra na régua das outras,
    e na própria página usa a lista curta da capa: com todas juntas os nomes se sobrepõem."""
    so_minha = lambda q: q.get("regua_so_na_propria")
    return [q for q in PRODS if na_regua(q) and (
        q["id"] == p["id"] or (not so_minha(q) and (not so_minha(p) or q["id"] in CFG["regua_inicio"])))]


def regua(pre, prods, atual=None, anima=False):
    """Peças lado a lado, na mesma escala. A largura de cada uma sai da altura real (altura_cm) e do recorte."""
    # regua_cm: altura do que aparece no recorte, quando a medida anunciada é de outra parte (ex.: sepulcro sem a cruz)
    alt = lambda p: p.get("regua_cm") or p["altura_cm"]
    prods = sorted(prods, key=alt)
    razao = lambda p: MEDIDAS[p["id"]][0] / MEDIDAS[p["id"]][1]
    soma = sum(alt(p) * razao(p) for p in prods)
    topo = int(max(alt(p) for p in prods))
    itens = ""
    for i, p in enumerate(prods):
        w, h = MEDIDAS[p["id"]]
        eh = p["id"] == atual
        dentro = (f'<span class="fig"><img src="{pre}img/escala/{p["id"]}.webp" alt="" width="{w}" height="{h}" decoding="async"></span>'
                  f'<span class="rot"><b>{esc(p.get("nome_regua") or curto(p))}</b><span>{p.get("regua_rotulo") or str(p["altura_cm"]) + " cm"}</span><span class="rs">{brl(p["preco"])}</span></span>')
        estilo = f'--cm:{alt(p)};--r:{razao(p):.3f};--i:{i}'
        itens += (f'<li class="peca atual" style="{estilo}"><span class="alvo" aria-current="true">{dentro}</span></li>' if eh else
                  f'<li class="peca" style="{estilo}"><a class="alvo" href="{pre}produto/{p["id"]}/" data-select="{p["id"]}">{dentro}</a></li>')
    marcas = "".join(f'<i style="--n:{n}"><em>{n} cm</em></i>' for n in range(10, topo + 1, 10))
    return f'''<div class="escala{' anima' if anima else ''}{' tem-atual' if atual else ''}" style="--soma:{soma:.1f};--qtd:{len(prods)};--topo:{topo}">
  <div class="escala-in">
    <div class="marcas" aria-hidden="true">{marcas}</div>
    <div class="rolagem" tabindex="0" role="group" aria-label="Peças na mesma escala, da menor para a maior"><ul>{itens}</ul></div>
  </div>
</div>'''


# ---------------------------------------------------------------- card da vitrine
def card(p, pre, grande=False):
    url = f"{pre}produto/{p['id']}/"
    sizes = "(min-width:900px) 50vw, 100vw" if grande else "(min-width:900px) 25vw, 50vw"
    if p.get("card_recorte"):      # peça recortada sobre cor chapada, para fotos que não preenchem o quadro
        r = f'{pre}img/recortes/{p["id"]}'
        foto = f'<picture class="rec"><source type="image/webp" srcset="{r}-500.webp 500w, {r}.webp 1000w" sizes="{sizes}"><img src="{r}-500.png" alt="{esc(p["galeria"][0]["alt"])}" loading="lazy" decoding="async"></picture>'
        foto2 = ""
    else:
        k = p.get("card_foto", 0)
        g = p["galeria"][k]
        g2 = p["galeria"][1 if k == 0 else 0] if len(p["galeria"]) > 1 else None
        foto = pic(pre, g["src"], g["alt"], sizes)
        cv = p.get("card_vertical")
        if grande and cv:          # no computador o card grande é vertical: usa a versão 3:4 da mesma foto
            v = pre + cv
            foto = foto.replace("<picture>", "<picture>" + "".join(
                f'<source media="(min-width:900px)" type="image/{t}" srcset="{v}-600.{e} 600w, {v}.{e} 1200w" sizes="50vw">'
                for t, e in (("webp", "webp"), ("jpeg", "jpg"))), 1)
        foto2 = f'<span class="ft2">{pic(pre, g2["src"], "", sizes)}</span>' if g2 else ""
    de = f'<span class="de"><s>{brl(p["shopee"])}</s> na Shopee</span>' if p["eco"] else ""
    tem_op = any(v.get("opcoes") for v in p.get("variacoes") or [])
    rapido = (f'<button class="ic-btn rapido" type="button" data-add-rapido="{p["id"]}" aria-label="Colocar {esc(p["nome"])} na sacola">{ICON["mais"]}</button>'
              if WHATS and not tem_op and p.get("disponibilidade") != "indisponivel" else "")
    return f'''<article class="card{' grande' if grande else ''}" data-cat="{p["categoria"]}" data-preco="{p["preco"]}" data-cm="{p.get("altura_cm") or 0}">
  <div class="ft"><a href="{url}" data-select="{p["id"]}" tabindex="-1" aria-hidden="true">{foto}{foto2}</a>{rapido}</div>
  <h3><a href="{url}" data-select="{p["id"]}">{esc(p["nome"])}</a></h3>
  <p class="tam">{esc(tamanho(p))}</p>
  <p class="preco"><b>{brl(p["preco"])}</b>{de}</p>
</article>'''


# ---------------------------------------------------------------- home
def pag_texto():
    pag = CFG.get("pagamentos_confirmados") or []
    obs = (CFG.get("pagamento_obs") or "").strip()
    base = (f"Pagamento via {' ou '.join(pag)}." if pag else "As condições de pagamento são confirmadas durante o atendimento.")
    return f"{base} {obs}".strip()


CORES = [("Azul", "#0B2D59"), ("Laranja", "#FF6A00"), ("Preto", "#1B1D22"), ("Branco", "#F7F7F4"),
         ("Vermelho", "#D3262C"), ("Verde", "#1C9A54"), ("Rosa", "#F0679F")]


def cores(nome, legenda, marcada):
    ops = "".join(f'<label class="cor" title="{n}"><input type="radio" name="{nome}" value="{n}" data-hex="{h}"{" checked" if n == marcada else ""}>'
                  f'<span style="--c:{h}"></span><em class="sr">{n}</em></label>' for n, h in CORES)
    return f'<fieldset class="cores"><legend>{legenda}</legend><div>{ops}</div></fieldset>'


def personalizados(pre):
    """Personalizados com prévia de chaveiro. Fotos reais: config.json -> personalizados_fotos."""
    outros = [("Logo da empresa", "Chaveiros e brindes com a sua marca.", "Olá! Quero fazer chaveiros ou brindes com a logo da minha empresa."),
              ("Painel para festa", "Nomes e painéis decorativos para a mesa ou a parede.", "Olá! Quero um painel ou nome decorativo para uma festa."),
              ("Outra ideia", "Conte o que você imagina e dizemos se dá para imprimir.", "Olá! Tenho uma ideia de peça personalizada e quero saber se dá para fazer.")]
    if WHATS:
        outros_html = "".join(f'<li><a href="{wa(m)}" target="_blank" rel="noopener" data-contato="whatsapp" data-local="personalizados"><b>{esc(t)}</b><span>{esc(d)}</span>{ICON["fora"]}</a></li>' for t, d, m in outros)
    else:
        outros_html = "".join(f'<li><a href="{IG}" target="_blank" rel="noopener" data-contato="instagram" data-local="personalizados"><b>{esc(t)}</b><span>{esc(d)}</span>{ICON["fora"]}</a></li>' for t, d, m in outros)
    fotos = [f for f in CFG.get("personalizados_fotos", []) if f.get("src")]
    fotos_html = (f'<div class="perso-fotos">' + "".join(
        f'<figure>{pic(pre, f["src"], f.get("alt", ""), "(min-width:900px) 25vw, 50vw")}'
        + (f'<figcaption>{esc(f["legenda"])}</figcaption>' if f.get("legenda") else "") + '</figure>'
        for f in fotos[:4]) + '</div>') if fotos else ""
    cta = botao_contato("Pedir este chaveiro", "personalizados", "btn btn-mar", 'Olá! Quero um chaveiro personalizado com nome.')
    return f'''<section class="sec perso" id="personalizados" aria-labelledby="t-perso">
  <div class="wrap">
    <div class="perso-cab"><h2 id="t-perso">Chaveiro com nome, logo da empresa e painel de festa</h2>
      <p>Fazemos a partir de 1 unidade. Você aprova a arte antes de a peça ir para a impressora.</p></div>
    <div class="chav" data-chaveiro>
      <div class="chav-palco"><svg viewBox="0 0 640 300" role="img" aria-label="Prévia do chaveiro com o nome escrito"><g class="g">
        <circle class="aro-s"/><text class="b-s"></text><circle class="aro"/><text class="b"></text><circle class="furo"/><text class="l-s"></text><text class="l"></text></g></svg></div>
      <div class="chav-form">
        <div class="campo"><label for="chav-nome">Nome no chaveiro</label><input id="chav-nome" type="text" maxlength="12" value="Kaevy" autocomplete="off" spellcheck="false"></div>
        {cores("chav-base", "Cor da base", "Azul")}
        {cores("chav-letra", "Cor das letras", "Laranja")}
        {cta}
        <p class="miudo">Prévia para dar uma ideia. Letra, cores disponíveis, preço e prazo são combinados na conversa.</p>
      </div>
    </div>
    <ul class="perso-outros">{outros_html}</ul>
    {fotos_html}
  </div>
</section>'''


def escolher_grandes(prods):
    """Quantos cards grandes (2x2) fecham a grade de 4 colunas sem buraco, na ordem de "vitrine_grande"."""
    fila = sorted([p for p in prods if p.get("vitrine_grande")], key=lambda p: p["vitrine_grande"])
    for b in range(len(fila), -1, -1):
        if (len(prods) + 3 * b) % 4 == 0:
            return {p["id"] for p in fila[:b]}
    return set()


def home():
    pre = ""
    grandes = escolher_grandes(PRODS)
    cont = {k: sum(p["categoria"] == k for p in PRODS) for k in CATS}
    chips = f'<button class="chip" type="button" data-filtro="todos" aria-pressed="true">Todas <span>{len(PRODS)}</span></button>' + "".join(
        f'<button class="chip" type="button" data-filtro="{k}" aria-pressed="false">{esc(v["nome"])} <span>{cont[k]}</span></button>' for k, v in CATS.items() if cont[k])
    # os grandes entram nas posições 1, 6 e 11 para alternar os lados da grade
    normais = [p for p in PRODS if p["id"] not in grandes]
    destaque = [p for p in sorted(PRODS, key=lambda x: x.get("vitrine_grande") or 99) if p["id"] in grandes]
    ordem, passo = [], 4
    while normais or destaque:
        if destaque:
            ordem.append(destaque.pop(0))
        ordem += normais[:passo]
        normais = normais[passo:]
    vit_html = "".join(card(p, pre, p["id"] in grandes) for p in ordem)

    eco_html = ""
    if MAX_ECO:
        eco_html = (f'<p>Comprando direto você paga até {MAX_ECO}% menos que na nossa Shopee. '
                    f'<span class="miudo">Preços da nossa loja conferidos em {esc(CFG["data_comparacao"])}.</span></p>')

    aval = [a for a in (CFG.get("avaliacoes") or []) if a.get("texto") and a.get("nome")]
    aval_html = ""
    if aval:
        def bloco(a):
            foto = f'<img src="{esc(a["foto"])}" alt="Foto enviada por {esc(a["nome"])}" loading="lazy">' if a.get("foto") else ""
            prod = POR_ID.get(a.get("produto", ""))
            pl = f', <a href="produto/{prod["id"]}/">{esc(prod["nome"])}</a>' if prod else ""
            return f'<blockquote>{foto}<p>“{esc(a["texto"])}”</p><footer>{esc(a["nome"])}{pl}</footer></blockquote>'
        aval_html = f'<section class="sec" aria-labelledby="t-aval"><div class="wrap"><h2 id="t-aval">Avaliações de quem comprou</h2><div class="aval">{"".join(bloco(a) for a in aval)}</div></div></section>'

    canal = "WhatsApp" if WHATS else f"Instagram @{CFG['instagram']}"
    end = CFG.get("endereco_retirada_publico")
    resp_ret = (f"A retirada é feita em {end}. Dia e horário são combinados depois que o pedido é confirmado." if end else
                f"A retirada é combinada em {LOCAL}. Local, dia e horário são confirmados na conversa, depois do pedido.")
    entrega = ((f"Na compra direta, não: a retirada é combinada em {LOCAL}. Para receber em casa, compre pelo anúncio da peça na Shopee ou no Mercado Livre. "
                "Os links ficam na página de cada produto.") if CANAIS else
               f"No momento, trabalhamos somente com retirada combinada em {LOCAL}. Não realizamos entregas.")
    faq = [("Vocês fazem entrega?", entrega),
           ("Onde faço a retirada?", resp_ret),
           ("Como sei se a peça está disponível?", "Antes de confirmar o pedido, avisamos se ela está pronta ou qual é o prazo de produção."),
           ("Como funciona o pagamento?", pag_texto() + " Nada é cobrado pelo site."),
           ("Por que o preço aqui é diferente da Shopee?", "Aqui você compra direto com a Kaevy3D e retira na Serra. Na Shopee, o preço inclui as tarifas da plataforma."),
           ("De que material são as peças?", "PLA, impresso em 3D. Esse processo pode deixar linhas de camada discretas e pequenas variações de acabamento e cor."),
           ("Posso escolher a cor?", "Em algumas peças, sim. Veja as opções na página do produto ou pergunte antes de pedir."),
           ("As peças são brinquedos?", "Não. São peças decorativas e colecionáveis, e não devem ser dadas como brinquedo, principalmente a crianças pequenas."),
           ("Fazem uma peça que não está no site?", "Pergunte pelo " + canal + ". Dizemos se dá para produzir e qual seria o prazo.")]
    faq_html = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)

    passos = [("Escolha a peça", "Tamanho e preço estão em cada página."),
              (f"Peça pelo {canal}", "A mensagem já sai pronta, com peça, quantidade e valor."),
              ("Combine a retirada", f"Confirmamos prazo, pagamento e o local em {LOCAL}.")]
    passos_html = "".join(f"<li><b>{esc(t)}</b><span>{esc(s)}</span></li>" for t, s in passos)
    pix = (CFG.get("pagamentos_confirmados") or [""])[0]
    casa_html = ""
    if CANAIS:
        loja = (f'<a class="btn btn-sec" href="{CFG["shopee_loja"]}" target="_blank" rel="noopener">Ver a loja na Shopee</a>' if CFG.get("shopee_loja") else "")
        casa_html = f'''<div class="forma">
        <h3>Receber em casa</h3>
        <p class="forma-res">Pelo anúncio da peça na Shopee ou no Mercado Livre.</p>
        <ul class="forma-lista"><li>Frete grátis no Mercado Livre</li><li>Na Shopee, frete grátis com o cupom da plataforma, quando disponível para a sua conta</li><li>Pagamento e prazo da própria plataforma</li><li>Preço maior, por causa das tarifas</li></ul>
        <p>O link do anúncio está na página de cada peça.</p>
        {loja}</div>'''

    pecas_regua = [POR_ID[i] for i in CFG.get("regua_inicio", []) if i in POR_ID and na_regua(POR_ID[i])] or [p for p in PRODS if na_regua(p)]
    mn, mx = min(p["preco"] for p in PRODS), max(p["preco"] for p in PRODS)
    casa_txt = ", ou receba em casa pela Shopee e pelo Mercado Livre" if CANAIS else ""

    reels = [p for p in PRODS if p.get("reel") or p.get("video")]
    def leve(p):      # previa.mp4 = 12 s, sem áudio, ~0,5 MB; o vídeo completo fica na página do produto
        r = f'img/p/{p["id"]}/previa.mp4'
        return r if (RAIZ / r).is_file() else (p.get("reel") or p["video"])["src"]
    reels_html = "".join(f'''<li><a href="produto/{p["id"]}/" data-select="{p["id"]}">
        <video muted loop playsinline preload="none" poster="{(p.get("reel") or p["video"])["poster"]}" aria-label="Vídeo: {esc(p["nome"])}"><source src="{leve(p)}" type="video/mp4"></video>
        <span><b>{esc(curto(p))}</b>{brl(p["preco"])}</span></a></li>''' for p in reels)
    reels_sec = (f'''<section class="sec videos" id="producao" aria-labelledby="t-vid">
  <div class="wrap">
    <div class="linha-cab"><h2 id="t-vid">Vídeos das peças</h2>
      <div class="linha-acoes"><button class="btn btn-sec" type="button" data-pausar aria-pressed="false">Pausar vídeos</button>
      <a class="btn btn-sec" href="{IG}" target="_blank" rel="noopener" data-contato="instagram" data-local="reels">Ver no Instagram</a></div></div>
  </div>
  <div class="wrap"><ul class="reels">{reels_html}</ul></div>
</section>''' if reels else "")

    corpo = f'''<section class="topo" aria-labelledby="t-hero">
  <div class="wrap">
    <div class="topo-txt">
      <h1 id="t-hero">Bonecos e presentes impressos em 3D na Serra, ES</h1>
      <p>São {len(PRODS)} peças, de {brl(mn).replace(" ", "&nbsp;")} a {brl(mx).replace(" ", "&nbsp;")}. Peça pelo {canal} e retire na Serra{casa_txt}.</p>
      <div class="acoes"><a class="btn btn-pri" href="#vitrine" data-ir-cat="todos">Ver as {len(PRODS)} peças</a><a class="btn btn-sec" href="#personalizados">Fazer um personalizado</a></div>
    </div>
    {regua(pre, pecas_regua, anima=True)}
  </div>
</section>

<section class="sec vit" id="vitrine" aria-labelledby="t-vit">
  <div class="wrap">
    <div class="sec-cab"><h2 id="t-vit">Peças, tamanhos e preços</h2>{eco_html}</div>
    <div class="barra-vit">
      <div class="filtros" role="group" aria-label="Filtrar por categoria">{chips}</div>
      <div class="ordem"><label for="ordenar">Ordenar</label><select id="ordenar"><option value="">Em destaque</option><option value="menor">Menor preço</option><option value="maior">Maior preço</option><option value="tamanho">Maior tamanho</option></select></div>
    </div>
    <p id="vitrine-status" class="sr" aria-live="polite"></p>
    <div class="grade{' com-grandes' if grandes else ''}">{vit_html}</div>
    <p id="vitrine-vazio" class="vazio" hidden>Nenhuma peça nesta categoria no momento. <a href="#vitrine" data-ir-cat="todos">Ver todas</a></p>
  </div>
</section>

{personalizados(pre)}

{reels_sec}

{aval_html}

<section class="sec compra" id="como-comprar" aria-labelledby="t-como">
  <div class="wrap">
    <h2 id="t-como">{'Duas formas de comprar' if CANAIS else 'Como comprar'}</h2>
    <div class="formas{'' if CANAIS else ' uma'}">
      <div class="forma direta">
        <h3>Direto com a Kaevy3D</h3>
        <p class="forma-res">Menor preço, com retirada combinada em {esc(LOCAL)}.{f' Pagamento por {esc(pix)}.' if pix else ''}</p>
        <ol class="passos">{passos_html}</ol>
        {botao_contato("Chamar no WhatsApp" if WHATS else "Chamar no Instagram", "como-comprar")}
      </div>
      {casa_html}
    </div>
    <div class="duvidas"><h2 id="t-faq">Dúvidas</h2><div class="faq">{faq_html}</div></div>
  </div>
</section>'''
    ld = [{"@context": "https://schema.org", "@type": "Organization", "name": "Kaevy3D", "url": BASE_URL,
           "logo": BASE_URL + "img/logo.png", "sameAs": [IG]},
          {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
              {"@type": "ListItem", "position": i + 1, "url": f"{BASE_URL}produto/{p['id']}/", "name": p["nome"]} for i, p in enumerate(PRODS)]}]
    return pagina(pre, "Kaevy3D | Bonecos e presentes impressos em 3D na Serra, ES",
                  f"Bonecos colecionáveis, decoração de fé, presentes e personalizados impressos em 3D. Compre direto da Kaevy3D e combine a retirada em {LOCAL}.",
                  BASE_URL, BASE_URL + "img/og.jpg", corpo, eh_home=True, ld=ld)


# ---------------------------------------------------------------- produto
DISP = {"pronta": "Pronta entrega.", "encomenda": "Produção sob encomenda.", "indisponivel": "Indisponível no momento.",
        "a_confirmar": "Disponibilidade confirmada na conversa."}


def slug(t):
    import unicodedata
    t = unicodedata.normalize("NFD", t.lower())
    return "-".join("".join(c if c.isalnum() else " " for c in t if unicodedata.category(c) != "Mn").split())


def produto(p):
    pre = "../../"
    url = f"{BASE_URL}produto/{p['id']}/"
    gal = p["galeria"]
    vid = p.get("video")
    n_itens = len(gal) + (1 if vid else 0)
    slides = "".join(f'''<figure class="slide" data-full="{pre}{g["src"]}" data-alt="{esc(g["alt"])}">
        <button type="button" aria-label="Ampliar foto {i + 1} de {len(gal)}">{pic(pre, g["src"], g["alt"], "(min-width:900px) 52vw, 100vw", eager=(i == 0))}</button>
        {'<span class="ilus">Imagem ilustrativa</span>' if g.get("ilustrativa") else ""}</figure>''' for i, g in enumerate(gal))
    minis = "".join(f'<button type="button" aria-label="Ver foto {i + 1}" aria-current="{"true" if i == 0 else "false"}"><img src="{pre}{g["src"]}-600.jpg" alt="" width="72" height="72" loading="lazy"></button>' for i, g in enumerate(gal))
    if vid:
        slides += f'''<figure class="slide video"><video controls playsinline muted preload="none" poster="{pre}{vid["poster"]}" aria-label="{esc(vid.get("alt", "Vídeo do produto"))}"><source src="{pre}{vid["src"]}" type="video/mp4"></video></figure>'''
        minis += f'<button type="button" class="mini-video" aria-label="Ver vídeo" aria-current="false"><img src="{pre}{vid["poster"]}" alt="" width="72" height="72" loading="lazy"><span>{ICON["play"]}</span></button>'
    if n_itens < 2:
        minis = ""
    setas = (f'<button type="button" class="ic-btn seta ant" aria-label="Foto anterior">{ICON["ant"]}</button><button type="button" class="ic-btn seta prox" aria-label="Próxima foto">{ICON["prox"]}</button>'
             f'<span class="contador" aria-hidden="true"><b>1</b>/{n_itens}</span>') if n_itens > 1 else ""
    eco = (f'<p class="eco-linha"><s>{brl(p["shopee"])}</s> na nossa Shopee. Aqui você economiza {brl(p["eco_rs"])} ({p["eco"]}%).</p>' if p["eco"] else "")
    opcoes = ""
    for v in p.get("variacoes") or []:
        ops = [o for o in v.get("opcoes", []) if o]
        if ops:   # só mostra o seletor quando existem opções reais cadastradas
            foto_de = lambda o: (p.get("fotos_opcao") or {}).get(o, next((i for i, g in enumerate(gal) if g["src"].endswith("-" + slug(o))), -1))
            mais = lambda o: f' (+ {brl(p["extras"][o])})' if (p.get("extras") or {}).get(o) else ""
            botoes = ""
            for i, o in enumerate(ops):
                f = foto_de(o)
                mini = f'<img src="{pre}{gal[f]["src"]}-600.jpg" alt="" width="56" height="56" loading="lazy">' if f >= 0 else ""
                botoes += (f'<label class="op{" com-foto" if mini else ""}"><input type="radio" name="opcao" value="{esc(o)}" data-foto="{f}"{" checked" if i == 0 else ""}>'
                           f'<span>{mini}{esc(o)}{mais(o)}</span></label>')
            opcoes += f'<fieldset class="ops"><legend>{esc(v.get("nome", "Opção"))}</legend><div>{botoes}</div></fieldset>'
    disp_k = p.get("disponibilidade", "a_confirmar")
    indisp = disp_k == "indisponivel"
    if WHATS:
        dis_a = ' aria-disabled="true"' if indisp else ""
        dis_b = " disabled" if indisp else ""
        cta = (f'<a id="pedido-cta" class="btn btn-pri btn-bloco" data-pedir-whats data-contato="whatsapp" data-local="produto" href="{wa()}" target="_blank" rel="noopener"{dis_a}>Pedir pelo WhatsApp</a>'
               f'<button class="btn btn-sec btn-bloco" type="button" data-add-sacola{dis_b}>Colocar na sacola</button>')
        barra_btn = f'<a class="btn btn-pri" data-pedir-whats data-contato="whatsapp" data-local="barra" href="{wa()}" target="_blank" rel="noopener">Pedir pelo WhatsApp</a>'
        ajuda = "A mensagem abre pronta, com peça, quantidade e valor. O pedido só vale depois de confirmado na conversa."
    else:
        cta = (f'<a id="pedido-cta" class="btn btn-pri btn-bloco" data-pedir-insta data-contato="instagram" data-local="produto" href="{IG}" target="_blank" rel="noopener">Copiar resumo e pedir pelo Instagram</a>'
               f'<button class="btn btn-sec btn-bloco" type="button" data-copiar>Copiar só o resumo</button>')
        barra_btn = f'<a class="btn btn-pri" data-pedir-insta data-contato="instagram" data-local="barra" href="{IG}" target="_blank" rel="noopener">Pedir pelo Instagram</a>'
        ajuda = f"Copie o resumo do produto e envie para @{CFG['instagram']} para confirmar o pedido. Nada é cobrado aqui."
    casa = ""
    if CANAIS and (p.get("shopee_url") or p.get("ml_url")):
        ls = ""
        if p.get("ml_url"):
            ls += f'<a href="{p["ml_url"]}" target="_blank" rel="noopener" data-canal="mercado-livre"><b>Mercado Livre</b><span>Frete grátis</span>{ICON["fora"]}</a>'
        if p.get("shopee_url"):
            preco_sh = (f'{brl(p["shopee"])}. ' if p.get("shopee") else "") + "Frete grátis com cupom, quando disponível"
            ls += f'<a href="{p["shopee_url"]}" target="_blank" rel="noopener" data-canal="shopee"><b>Shopee</b><span>{preco_sh}</span>{ICON["fora"]}</a>'
        casa = f'<div class="casa"><h2>Receber em casa</h2>{ls}</div>'
    feats = "".join(f"<li>{esc(c)}</li>" for c in p["caracteristicas"])
    nota = f'<p class="nota-foto">{esc(p["nota_fotos"])}</p>' if p.get("nota_fotos") else ""
    rel = [q for q in PRODS if q["id"] != p["id"] and q["categoria"] == p["categoria"]]
    rel += [q for q in PRODS if q["id"] != p["id"] and q not in rel]
    rel_html = "".join(card(q, pre) for q in rel[:4])
    prazo = (" Prazo: " + esc(p["prazo"])) if p.get("prazo") else ""
    end = CFG.get("endereco_retirada_publico")
    nome_h1, _, tam_h1 = p["titulo"].partition(" — ")
    tam_h1 = f'<span class="tam-h1">{esc(tam_h1)}</span>' if tam_h1 else ""
    escala_sec = ""
    if na_regua(p):
        escala_sec = f'''<section class="sec escala-sec" aria-labelledby="t-esc"><div class="wrap">
  <h2 id="t-esc">{esc(curto(p))} perto das outras peças</h2><p>Todas na mesma escala. {"Esta mede " + p["regua_rotulo"] if p.get("regua_rotulo") else "Esta tem " + str(p["altura_cm"]) + " cm de altura"}.</p>
  {regua(pre, regua_do_produto(p), atual=p["id"])}</div></section>'''
    corpo = f'''<div class="wrap">
  <nav class="migalha" aria-label="Você está em"><a href="{pre}">Início</a><span>/</span><a href="{pre}?cat={p["categoria"]}#vitrine">{esc(CATS[p["categoria"]]["nome"])}</a><span>/</span><span aria-current="page">{esc(p["nome"])}</span></nav>
  <div class="pp">
    <div class="gal" aria-label="Fotos do produto">
      <div class="trilho-caixa"><div class="trilho">{slides}</div>{setas}</div>
      <div class="miniaturas">{minis}</div>
      {nota}
    </div>
    <div class="info">
      <h1>{esc(nome_h1)}{tam_h1}</h1>
      <p class="headline">{esc(p["headline"])}</p>
      <p class="preco-g" aria-label="Preço {brl(p['preco'])}">{brl(p["preco"])}</p>
      {eco}
      {opcoes}
      <div class="linha-qtd"><label for="qtd">Quantidade</label>
        <div class="qtd"><button type="button" data-qtd="-1" aria-label="Diminuir quantidade">−</button><input id="qtd" type="number" inputmode="numeric" min="1" max="20" value="1"><button type="button" data-qtd="1" aria-label="Aumentar quantidade">+</button></div>
        <p class="total"><span>Total estimado</span> <b data-total aria-live="polite">{brl(p["preco"])}</b></p></div>
      <details class="obs-det"><summary>Escrever uma observação</summary>
        <div class="campo"><label for="obs" class="sr">Observação</label><textarea id="obs" maxlength="300" placeholder="Ex.: é para presente, prefiro retirar à noite"></textarea></div></details>
      <div class="pedido">{cta}
        <p class="miudo">{esc(ajuda)}</p>
        <p class="status" id="pedido-status" role="status" aria-live="polite"></p>
        <details class="resumo"><summary>Ver a mensagem do pedido</summary><pre class="resumo-pre" id="resumo-texto"></pre></details>
      </div>
      <dl class="condicoes">
        <div><dt>Retirada</dt><dd>Combinada em {esc(end or LOCAL)}, sem entrega na compra direta. <a href="{pre}politicas/retirada/">Como funciona a retirada</a></dd></div>
        <div><dt>Prazo</dt><dd>{esc(DISP.get(disp_k, DISP["a_confirmar"]))}{prazo}</dd></div>
        <div><dt>Pagamento</dt><dd>{esc(pag_texto())}</dd></div>
      </dl>
      {casa}
    </div>
  </div>
  <div class="desc">
    <div><h2>Sobre a peça</h2><p>{esc(p["descricao"])}</p></div>
    <div><h2>Medidas e material</h2><ul>{feats}</ul>
    <p class="miudo">Peça decorativa produzida por impressão 3D em PLA: linhas de camada discretas e pequenas variações de acabamento e cor podem aparecer. Não é brinquedo.</p></div>
  </div>
</div>
{escala_sec}
<section class="sec relac" aria-labelledby="t-rel"><div class="wrap"><h2 id="t-rel">Outras peças</h2><div class="grade">{rel_html}</div></div></section>
<dialog class="zoom" aria-label="Foto ampliada">
  <picture><source type="image/webp"><img alt=""></picture>
  <div class="ctl"><button type="button" class="btn btn-sec ant">Anterior</button><span class="cont"></span><button type="button" class="btn btn-sec prox">Próxima</button><button type="button" class="btn btn-sec fechar">Fechar</button></div>
</dialog>
<div class="barra-compra" aria-hidden="true"><span class="b-info"><span class="b-nome">{esc(curto(p))}</span><b data-total>{brl(p["preco"])}</b></span>{barra_btn}</div>'''
    img_abs = BASE_URL + gal[0]["src"] + ".jpg"
    ld = [{"@context": "https://schema.org", "@type": "Product", "name": p["nome"], "description": p["descricao"],
           "image": [BASE_URL + g["src"] + ".jpg" for g in gal], "sku": p["id"], "brand": {"@type": "Brand", "name": "Kaevy3D"},
           "material": "PLA", "category": CATS[p["categoria"]]["nome"],
           "offers": {"@type": "Offer", "price": f'{p["preco"]:.2f}', "priceCurrency": "BRL", "url": url,
                      "itemCondition": "https://schema.org/NewCondition", "seller": {"@type": "Organization", "name": "Kaevy3D"}}},
          {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
              {"@type": "ListItem", "position": 1, "name": "Início", "item": BASE_URL},
              {"@type": "ListItem", "position": 2, "name": CATS[p["categoria"]]["nome"], "item": f"{BASE_URL}?cat={p['categoria']}"},
              {"@type": "ListItem", "position": 3, "name": p["nome"], "item": url}]}]
    extra = f'<script type="application/json" id="produto">{json.dumps({"id": p["id"]})}</script>'
    return pagina(pre, f"{p['titulo']} | {brl(p['preco'])} | Kaevy3D", p["seo_description"], url, img_abs, corpo, ld=ld, extra_json=extra, classe="pag-produto")


# ---------------------------------------------------------------- políticas
def politica(slug, titulo, desc, secoes):
    pre = "../../"
    blocos = "".join(f"<h2>{esc(h)}</h2>" + "".join(f"<p>{t}</p>" for t in ps) for h, ps in secoes)
    corpo = f'''<div class="wrap"><article class="doc">
  <nav class="migalha" aria-label="Você está em"><a href="{pre}">Início</a><span>/</span><span aria-current="page">{esc(titulo)}</span></nav>
  <h1>{esc(titulo)}</h1>
  {blocos}
  <p class="atualizado">Última revisão desta página: {HOJE}.</p>
</article></div>'''
    return pagina(pre, f"{titulo} | Kaevy3D", desc, f"{BASE_URL}politicas/{slug}/", BASE_URL + "img/og.jpg", corpo)


IGL = f'<a href="{IG}" target="_blank" rel="noopener">@{esc(CFG["instagram"])}</a>'
if WHATS:
    IGL = f'<a href="https://wa.me/{WHATS}" target="_blank" rel="noopener">WhatsApp</a> ou ' + IGL
ANALISE = (" Com a sua permissão (aviso exibido na primeira visita), usamos o Google Analytics 4 para contar visitas e cliques de forma estatística. Se você recusar, nenhum script de análise é carregado. Clicar em WhatsApp ou Instagram não é registrado como compra." if CFG.get("ga4_id")
           else " No momento, não usamos ferramentas de análise de tráfego nem cookies de rastreamento.")
POLITICAS = {
    "retirada": ("Política de retirada", f"Como funciona a retirada dos pedidos da Kaevy3D em {LOCAL}.", [
        ("Somente retirada", [f"Trabalhamos apenas com retirada combinada em {esc(LOCAL)}. No momento não fazemos entregas nem envios nas compras diretas."]),
        ("Como combinar", [f"Depois que você envia o pedido pelo nosso canal de atendimento ({IGL}), confirmamos a disponibilidade da peça, o prazo (se ela precisar ser produzida), a forma de pagamento e o local, dia e horário da retirada."]),
        ("Na retirada", ["Confira a peça no momento da retirada. Se notar qualquer problema, avise na hora para resolvermos."]),
    ]),
    "trocas": ("Trocas e devoluções", "Direitos de troca e devolução nas compras diretas da Kaevy3D.", [
        ("Seus direitos", ["Esta política segue o Código de Defesa do Consumidor (Lei 8.078/1990) e não limita nenhum direito previsto em lei."]),
        ("Produto com defeito", [f"Se a peça apresentar defeito, fale com a gente pelo {IGL}. Para produtos duráveis, o prazo legal para reclamar de vícios aparentes é de 90 dias a partir da retirada (art. 26 do CDC). Analisamos o caso e fazemos o reparo, a troca por outra peça igual ou a devolução do valor, conforme a lei."]),
        ("Arrependimento", [f"Quando o pedido é feito à distância (por mensagem, fora de um estabelecimento comercial), você pode desistir da compra em até 7 dias a contar da retirada, com devolução integral do valor pago (art. 49 do CDC). A peça deve ser devolvida em {esc(LOCAL)}, em local e horário combinados."]),
        ("Características do processo", ["Linhas de camada discretas e pequenas variações de cor são características da impressão 3D e estão descritas em cada produto. Isso não afasta seu direito de reclamar de qualquer defeito real."]),
    ]),
    "privacidade": ("Privacidade", "Como a Kaevy3D trata dados neste site.", [
        ("O que este site coleta", ["Este site não tem cadastro, formulários de envio nem cobrança. Não pedimos seus dados aqui." + ANALISE]),
        ("Dados no seu navegador", ["A quantidade, a observação e, quando ativa, a sacola ficam salvas apenas no seu próprio navegador e não são enviadas para nós. Você pode apagá-las limpando os dados do site."]),
        ("Ao falar com a gente", [f"Quando você clica para falar no Instagram ou no WhatsApp, a conversa acontece nesses serviços, que têm políticas próprias. Usamos os dados da conversa só para atender seu pedido, conforme a Lei Geral de Proteção de Dados (Lei 13.709/2018). Para pedir informações ou exclusão, fale com {IGL}."]),
        ("Hospedagem", ["O site é hospedado no GitHub Pages, que pode registrar dados técnicos de acesso (como o endereço IP) por motivos de segurança, conforme a política do GitHub."]),
    ]),
}


def pagina_404():
    bp = CFG["base_path"]
    corpo = f'''<div class="wrap"><div class="doc">
  <h1>Página não encontrada</h1><p>O endereço pode ter mudado. Veja todas as peças na vitrine.</p>
  <p><a class="btn btn-pri" href="{bp}#vitrine">Ver as peças</a></p></div></div>'''
    return pagina(bp, "Página não encontrada | Kaevy3D", "Página não encontrada.", BASE_URL, BASE_URL + "img/og.jpg", corpo).replace(
        "<head>", '<head>\n<meta name="robots" content="noindex">', 1)


# ---------------------------------------------------------------- escrever
def escrever(rel, txt):
    f = RAIZ / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(txt, encoding="utf-8")


# páginas de produtos desligados (ativo=false) ou removidos não podem ficar publicadas
import shutil
for d_ in (RAIZ / "produto").glob("*"):
    if d_.is_dir() and d_.name not in POR_ID and (d_ / "index.html").is_file():
        shutil.rmtree(d_)
escrever("index.html", home())
for p in PRODS:
    escrever(f"produto/{p['id']}/index.html", produto(p))
for slug, (t, d, s) in POLITICAS.items():
    escrever(f"politicas/{slug}/index.html", politica(slug, t, d, s))
escrever("404.html", pagina_404())
urls = [BASE_URL] + [f"{BASE_URL}produto/{p['id']}/" for p in PRODS] + [f"{BASE_URL}politicas/{s}/" for s in POLITICAS]
escrever("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
         + "".join(f"  <url><loc>{u}</loc><lastmod>{date.today().isoformat()}</lastmod></url>\n" for u in urls) + "</urlset>\n")
escrever("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}sitemap.xml\n")

modo = "WhatsApp + sacola" if WHATS else "Instagram (copiar resumo)"
print(f"Gerado: index, {len(PRODS)} produtos, {len(POLITICAS)} políticas, 404, sitemap, robots · pedido assistido via {modo}")
for p in PRODS:
    print(f"  {p['id']:22s} {brl(p['preco']):>10s}  Shopee {(brl(p['shopee']) if p.get('shopee') else '—'):>10s}  economia {p['eco']}%")
