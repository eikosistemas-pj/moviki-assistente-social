# -*- coding: utf-8 -*-
"""
Escolha da peca de cada publicacao — feed, story e reel — entre as fontes.

FONTES (22/09/2026; grade em 30/09/2026)
  grade    = conteudo/grade.json (src/grade.py). Video AGENDADO para hoje sai
             antes de tudo; fora do dia, entra no rodizio da casa.
  casa     = Material de apoio do parceiro (src/material.py)
             + banco de Reels do repo (conteudo/reels.md), so para reel
             + videos da grade liberados para rodizio (so reel)
  criador  = pecas de influenciador AUTORIZADAS por ele e APROVADAS pelo
             Moviki (src/criadores.py). Desligada ate existir CRIADORES_URL.

MISTURA
  Com peca de criador disponivel, ela fica com CRIADORES_PARTICIPACAO dos
  ultimos 4 posts daquele formato (padrao: metade). O resto sai da casa. Sem
  peca de criador, 100% casa — a brecha fechada nao muda nada no robo.

ROTACAO
  Peca inedita primeiro; depois a usada ha mais tempo. Nunca o mesmo ramo
  (casa) nem o mesmo criador duas vezes seguidas quando houver alternativa.
"""
import io
import re

from PIL import Image, ImageDraw

from . import arte, config, conteudo, criadores, estado, grade, hospedagem, ia, material, triagem
from . import util_net as net

JANELA = 500


# ------------------------------------------------------------------ banco de reels
def banco_reels():
    """Reels do conteudo/reels.md (asset de release), no formato comum."""
    caminho = config.CONTEUDO_DIR / "reels.md"
    if not caminho.exists():
        return []
    texto = conteudo.sem_comentarios(caminho.read_text(encoding="utf-8"))
    saida = []
    for bloco in re.split(r"^##\s+", texto, flags=re.M)[1:]:
        linhas = bloco.strip().splitlines()
        if not linhas:
            continue
        r = {"id": linhas[0].strip()}
        for linha in linhas[1:]:
            m = re.match(r"^\s*(\w+)\s*:\s*(.+)$", linha)
            if m and m.group(1).lower() in ("tipo", "url", "capa", "titulo", "angulo"):
                r[m.group(1).lower()] = m.group(2).strip()
        url = r.get("url", "")
        if not url.startswith("https://") or "<owner>" in url:
            continue
        saida.append({
            "id": f"banco:{r['id']}", "origem": "banco", "formato": "reel", "midia": "video",
            "url": url, "capa": r.get("capa") if str(r.get("capa", "")).startswith("https://") else None,
            "titulo": r.get("titulo", r["id"]), "angulo": r.get("angulo", ""),
            "tipo_pauta": r.get("tipo", "educativo"), "categoria": "geral",
            "legenda_ig": None, "legenda_fb": None, "criador": None,
        })
    return saida


# ------------------------------------------------------------------ fontes
def candidatas(formato):
    """{'casa': [...], 'criador': [...]} para o formato. Fonte que falha nao
    derruba as outras."""
    casa, cria = [], []
    try:
        casa = triagem.filtrar(material.pecas(material.carregar_catalogo(), formato))
    except Exception as e:  # noqa: BLE001
        print(f"AVISO: material de apoio indisponivel ({e})")
    if formato == "reel":
        casa += banco_reels()
        try:
            casa += grade.rodizio(formato)
        except Exception as e:  # noqa: BLE001
            print(f"AVISO: grade indisponivel ({e}) -> segue sem ela")
    if criadores.ativa():
        try:
            cria = criadores.pecas(criadores.carregar(), formato)
        except Exception as e:  # noqa: BLE001
            print(f"AVISO: pecas de criadores indisponiveis ({e}) -> so material")
    casa = [p for p in casa if not ja_saiu_uma_vez(formato, p["id"])]
    print(f"{formato}: {len(casa)} pecas da casa | {len(cria)} de criadores")
    return {"casa": casa, "criador": cria}


# ------------------------------------------------------------------ so uma vez
UMA_VEZ = "pecas_uma_vez.json"


def so_uma_vez(formato, pid):
    return pid in config.MATERIAL_SO_UMA_VEZ.get(formato, set())


def ja_saiu_uma_vez(formato, pid, hist=None, gravadas=None):
    """Peca marcada SO UMA VEZ neste formato e que ja foi publicada (18/10/2026).
    Confere o registro proprio e, por garantia, o historico."""
    if not so_uma_vez(formato, pid):
        return False
    gravadas = estado.ler_lista(UMA_VEZ) if gravadas is None else gravadas
    if f"{formato}:{pid}" in gravadas:
        return True
    hist = estado.ler_lista("historico.json") if hist is None else hist
    return any(h.get("formato") == formato and h.get("peca") == pid for h in hist)


def _ultimas_origens(formato, n=4):
    ult = [h for h in estado.ler_lista("historico.json") if h.get("formato") == formato]
    return [h.get("origem", "casa") for h in ult[:n]]


def escolher_origem(formato, grupos, historico_origens=None):
    if not grupos["criador"]:
        return "casa"
    if not grupos["casa"]:
        return "criador"
    ult = _ultimas_origens(formato) if historico_origens is None else historico_origens
    fatia = (ult.count("criador") / len(ult)) if ult else 0.0
    return "criador" if fatia < config.CRIADORES_PARTICIPACAO else "casa"


def _estado(formato):
    return f"pecas_{formato}"


def escolher(lista, recentes):
    """Inedita primeiro; senao a mais antiga. Evita repetir ramo/criador."""
    if not lista:
        return None
    ultima = next((p for p in lista if recentes and p["id"] == recentes[0]), None)

    def idade(p):
        return len(recentes) + 1 if p["id"] not in recentes else recentes.index(p["id"])

    def repete(p):
        if not ultima:
            return False
        if p["origem"] == "criador" and ultima["origem"] == "criador":
            return (p["criador"] or {}).get("uid") == (ultima["criador"] or {}).get("uid")
        return p.get("categoria") not in (None, "geral") and p.get("categoria") == ultima.get("categoria")

    ordem = sorted(lista, key=idade, reverse=True)
    for p in ordem:
        if not repete(p):
            return p
    return ordem[0]


def ramo_da_vez(lista, formato, hist=None):
    """Reel (17/10/2026): cada dia um ramo DIFERENTE, em sequencia. Fica so com
    as pecas do ramo que esta ha mais tempo sem sair neste formato (ramo
    nunca usado vem antes). Com um ramo so na lista, nao filtra."""
    if not lista:
        return lista
    hist = estado.ler_lista("historico.json") if hist is None else hist
    ordem = []
    for h in hist:
        if h.get("formato") == formato:
            r = h.get("ramo") or "geral"
            if r not in ordem:
                ordem.append(r)
    ramos = sorted({p.get("categoria") or "geral" for p in lista})
    if len(ramos) < 2:
        return lista

    def idade(r):
        return len(ordem) + 1 if r not in ordem else ordem.index(r)

    alvo = max(ramos, key=idade)
    return [p for p in lista if (p.get("categoria") or "geral") == alvo]


def escolher_peca(formato, forcar_origem=None):
    # Grade (30/09/2026): o video marcado para hoje vence o sorteio e a fatia
    # dos criadores. Forcar "criador" no workflow pula a grade de proposito.
    if forcar_origem != "criador":
        try:
            ag = grade.agendada_hoje(formato)
        except Exception as e:  # noqa: BLE001
            ag = None
            print(f"AVISO: grade indisponivel ({e}) -> sorteio normal")
        if ag:
            print(f"{formato}: peca {ag['id']} (grade, agendada para hoje)")
            return ag
    grupos = candidatas(formato)
    origem = forcar_origem or escolher_origem(formato, grupos)
    lista = grupos.get(origem) or []
    if not lista and not forcar_origem:
        origem = "casa" if origem == "criador" else "criador"
        lista = grupos.get(origem) or []
    # 23/10/2026: tema sazonal (Black Friday...) no maximo 1 por formato e 2
    # no perfil por dia, nunca em seguida; e peca com estreia marcada na grade
    # nao sai antes pelo sorteio (src/tema.py).
    from . import tema
    if formato == "reel":
        lista = tema.sem_estreia(lista)
    lista = tema.filtrar(lista, formato)
    if formato == "reel":
        lista = ramo_da_vez(lista, formato)
    peca = escolher(lista, estado.recentes(_estado(formato)))
    if peca:
        print(f"{formato}: peca {peca['id']} ({peca['origem']}, {peca.get('categoria')})")
    return peca


def marcar(peca, media_id, rede, extra=None):
    estado.marcar_usado(_estado(peca["formato"]), peca["id"], janela=JANELA)
    if so_uma_vez(peca["formato"], peca["id"]):
        chave = f"{peca['formato']}:{peca['id']}"
        gravadas = estado.ler_lista(UMA_VEZ)
        if chave not in gravadas:
            estado.gravar_lista(UMA_VEZ, [chave] + gravadas)
    dados = {"origem": "criador" if peca["origem"] == "criador" else "casa",
             "peca": peca["id"], "rede": rede}
    if peca.get("criador"):
        dados["criador"] = peca["criador"].get("uid")
    if peca.get("categoria"):
        dados["ramo"] = peca["categoria"]
    if peca.get("origem") == "grade":
        dados["grade"] = True
        if peca.get("pilar"):
            dados["pilar"] = peca["pilar"]
    if extra:
        dados.update(extra)
    estado.registrar(peca["formato"], peca.get("titulo") or peca["id"], media_id, dados)


# ------------------------------------------------------------------ legendas
def legendas(peca, hashtags_tipo="conversao"):
    """(legenda_ig, legenda_fb). Banco de reels escreve pela IA na hora."""
    if peca.get("legenda_ig") and peca.get("legenda_fb"):
        return peca["legenda_ig"], peca["legenda_fb"]
    titulo = peca.get("titulo", "")
    res_ig = f"{titulo}\n\nO Moviki mostra onde os negócios estão agora.\nConheça pelo link da bio."
    res_fb = f"{titulo}\n\nO Moviki mostra onde os negócios estão agora.\nConheça em moviki.com.br"
    ig = ia.escrever(
        f"Escreva a legenda de um Reel do Moviki.\n\nAssunto do video: {titulo}\n"
        f"Angulo: {peca.get('angulo', '')}\n\nPrimeira linha precisa segurar a atencao "
        f"de quem esta rolando o feed. Feche com chamada pra acao mandando pro link da bio.",
        res_ig,
    )
    fb = re.sub(r"(pelo|no)\s+link\s+(d|n)a\s+bio\.?", "em moviki.com.br", ig, flags=re.I)
    fb = re.sub(r"link\s+(d|n)a\s+bio\.?", "moviki.com.br", fb, flags=re.I)
    from . import compliance
    return ig, compliance.garantir(fb, res_fb)


# ------------------------------------------------------------------ midia
def _baixar_imagem(url):
    r = net.get(url, timeout=40)
    if r.status_code != 200 or len(r.content) < 5000:
        raise RuntimeError(f"imagem: HTTP {r.status_code}")
    img = Image.open(io.BytesIO(r.content))
    img.load()
    img = img.convert("RGB")
    if img.width > 1440:
        img = img.resize((1440, int(img.height * 1440 / img.width)), Image.LANCZOS)
    return img


def _selo_credito(img, texto):
    """Chip discreto com o credito do criador, acima da area de resposta do story."""
    d = ImageDraw.Draw(img)
    f = arte._fonte(config.FONTE_FORTE, int(img.width * 0.03))
    w = arte._largura(d, texto, f)
    x0 = (img.width - w) // 2 - 28
    y0 = int(img.height * 0.82)
    d.rounded_rectangle((x0, y0, x0 + w + 56, y0 + f.size + 30), radius=(f.size + 30) // 2,
                        fill=(3, 16, 48))
    d.text((x0 + 28, y0 + 12), texto, font=f, fill=(255, 255, 255))
    return img


def url_publica(peca):
    """URL que a Meta consegue baixar, no formato que ela aceita.

    - video: vai direto (a Meta baixa do endereco de origem).
    - story do material em JPG: vai direto (app.moviki.com.br e publico).
    - o resto (feed de qualquer fonte, story de criador): baixa, confere,
      regrava em JPEG — o Instagram so aceita JPEG — e hospeda em publicado/.
      Story de criador ganha o selo de credito.
    """
    if peca["midia"] == "video":
        return peca["url"]
    if (peca["formato"] == "story" and peca["origem"] == "material"
            and peca["url"].lower().endswith((".jpg", ".jpeg"))):
        return peca["url"]
    img = _baixar_imagem(peca["url"])
    if peca["formato"] == "story" and peca.get("credito"):
        img = _selo_credito(img, peca["credito"].split(" ", 1)[-1])
    caminho = arte.salvar(img, f"/tmp/{peca['formato']}-{peca['origem']}.jpg")
    if config.DRY_RUN:
        print(f"DRY_RUN: arte preparada em {caminho} (nao hospedada)")
        return caminho
    return hospedagem.publicar_arquivo(caminho, prefixo=f"{peca['formato']}-{peca['origem']}")


def imagem_local(peca):
    """Imagem RGB da peca (usada pelo feed, que ja tem o proprio fluxo de hospedagem)."""
    return _baixar_imagem(peca["url"])


# ------------------------------------------------------------------ parceria
def colaboradores(peca):
    """@ do criador para o convite de post em parceria (feed e reel)."""
    if not config.COLLAB_CRIADORES or peca.get("origem") != "criador":
        return []
    a = ((peca.get("criador") or {}).get("arroba") or "").strip()
    return [a] if a else []


# ------------------------------------------------------------------ alarme
def alarme_instagram(formato, erro):
    """Instagram falhou e o post saiu so na Pagina. Deixa um bilhete que o
    ultimo passo do workflow transforma em job VERMELHO (e-mail do GitHub).
    O post nao se perde e o estado e salvo antes — o alarme so avisa."""
    msg = f"Instagram falhou no {formato}: {erro}. O post saiu so no Facebook (plano B)."
    try:
        with open(config.ALERTA_INSTAGRAM, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except OSError as e:  # noqa: BLE001
        print(f"aviso: nao gravou o alarme ({e})")
    print(f"ALARME: {msg}")


# ------------------------------------------------------------------ publicacao
def publicar(peca, hashtags=""):
    """Publica story ou reel no canal certo e registra. Devolve o id.

    Instagram desligado p/ o formato (SO_FACEBOOK, IG_FORMATOS) -> Pagina do
                          Facebook e o canal (falha derruba).
    Ligado             -> Instagram principal; Facebook espelho best-effort;
                          Instagram falhou -> Facebook como plano B + alarme
                          (job vermelho, e-mail do GitHub).
    """
    from . import freio
    from .social.facebook import Facebook, espelhar_formato
    from .social.instagram import Instagram

    formato, midia = peca["formato"], peca["midia"]
    no_ig = freio.no_instagram(formato)
    leg_ig = leg_fb = ""
    if formato == "reel":
        leg_ig, leg_fb = legendas(peca)
    url = url_publica(peca)

    print(f"--- {formato} | {peca['origem']} | {peca['id']} ---")
    print(f"midia: {url}")
    if formato == "reel":
        print("--- legenda (Instagram) ---" if no_ig else "--- legenda (Facebook) ---")
        print(leg_ig if no_ig else leg_fb)
        if no_ig and hashtags:
            print(f"hashtags no fim da legenda: {hashtags}")
        print("--------------------------")

    if config.DRY_RUN:
        if formato == "reel" and no_ig:
            from . import cartela
            local, _ = cartela.reel_com_cartela(url) if peca.get("cartela", True) else (None, None)   # ensaio: monta e nao sobe
            print(f"DRY_RUN: reel com cartela em {local}" if local else "DRY_RUN: sem cartela")
        print("DRY_RUN ligado -> nada foi publicado.")
        return None

    def no_facebook():
        fb = Facebook()
        if formato == "reel":
            return fb.reel(url, leg_fb, peca.get("chamada_fb"))
        return fb.story_video(url) if midia == "video" else fb.story_foto(url)

    # Miniatura para o painel do dono (28/09/2026): a propria peca — imagem
    # publica ou capa do video. Nunca a URL do CDN da Meta (expira e a CSP
    # do painel bloqueia).
    mini = {"miniatura": url if midia != "video" else (peca.get("capa") or "")}

    print(f"canal: {'Instagram + espelho no Facebook' if no_ig else 'somente Facebook'}")
    if not no_ig:
        mid = no_facebook()
        marcar(peca, mid, "facebook", mini)
        print(f"OK -> Facebook | {formato} | {peca['id']} | id: {mid}")
        return mid

    try:
        ig = Instagram(ia=peca.get("origem") != "criador")
        if formato == "reel":
            mid = _reel_instagram(ig, peca, url, leg_ig, hashtags)
        else:
            mid = ig.story_video(url) if midia == "video" else ig.story(url)
    except Exception as e:  # noqa: BLE001
        print(f"AVISO: Instagram falhou ({e}) -> publicando no Facebook.")
        mid = no_facebook()
        marcar(peca, mid, "facebook", dict(mini, planoB=True, erroInstagram=str(e)[:200]))
        freio.falhou(formato, e)
        alarme_instagram(formato, e)
        return mid

    freio.sucesso()
    if getattr(ig, "collab_enviado", None):
        mini = dict(mini, collab="@" + ig.collab_enviado[0])
        print(f"parceria: convite enviado para @{ig.collab_enviado[0]} (ele aceita no app)")
    print(f"OK -> Instagram | {formato} | {peca['id']} | id: {mid}")
    # Espelho ANTES de registrar: o id do post na Pagina vai junto no historico
    # e o painel do dono mostra curtidas e comentarios das duas redes.
    # 18/12/2026: peca da grade so com canais ["instagram"] (ex.: pede "Comente
    # PROVADOR", gatilho que so existe no Instagram) nao espelha no Facebook.
    if "facebook" in (peca.get("canais") or ["facebook"]):
        fid = espelhar_formato(formato, midia, url, leg_fb, peca.get("chamada_fb"))
    else:
        fid = None
        print("canais: so Instagram -> sem espelho no Facebook")
    marcar(peca, mid, "instagram", dict(mini, fb=fid) if fid else mini)
    # 17/10/2026: acabou o story estatico "Responda LIVE" depois de toda arte
    # (repetia 2x por dia). A chamada agora vai embutida no story montado,
    # um sim e outro nao (src/story.py). _story_cartela fica so como reserva.
    return mid


# ------------------------------------------------------------------ cartela (08/10/2026)
def _reel_instagram(ig, peca, url, leg_ig, hashtags):
    """Reel no Instagram com a cartela "Comente LIVE" no fim (src/cartela.py).
    Cartela falhou em qualquer ponto -> o reel original, como antes."""
    from . import cartela
    ch = peca.get("chamada")   # 28/10/2026: chamada propria (Guias FARO); None = padrao
    url_c, asset = cartela.reel_com_cartela(url) if peca.get("cartela", True) else (None, None)
    if url_c:
        try:
            mid = ig.reel(url_c, leg_ig, hashtags, capa_url=peca.get("capa"),
                          colaboradores=colaboradores(peca), chamada=ch)
            print("cartela: reel publicado com a cartela 'Comente LIVE'")
            return mid
        except Exception as e:  # noqa: BLE001
            print(f"cartela: o Instagram recusou o reel com cartela ({e}) -> original.")
        finally:
            cartela.apagar(asset)
    return ig.reel(url, leg_ig, hashtags, capa_url=peca.get("capa"),
                   colaboradores=colaboradores(peca), chamada=ch)


def _story_cartela(ig):
    """Segundo story, logo depois da arte: "Responda LIVE". So no Instagram
    (o Facebook nao esta ligado ao ManyChat). Falha nao mexe no story do dia."""
    from . import cartela
    url_c = cartela.story_cartela()
    if not url_c:
        return
    try:
        sid = ig.story(url_c)
        print(f"cartela: story 'Responda LIVE' publicado | id: {sid}")
    except Exception as e:  # noqa: BLE001
        print(f"cartela: story 'Responda LIVE' falhou ({e})")
