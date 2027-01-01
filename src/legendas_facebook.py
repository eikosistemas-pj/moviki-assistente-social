# -*- coding: utf-8 -*-
"""
Troca, nas legendas ja publicadas na Pagina do Facebook, a frase da oferta que
acabou (o teste) pela oferta de hoje (31/12/2026).

So mexe em frase CONHECIDA. Legenda que fala da oferta antiga com outras
palavras entra na lista "conferir a mao" e fica como esta. Nada e apagado.
"""
import re
import time

from . import util_net as net

MAX_SEGUIDOS = 3   # erros seguidos antes de desistir da rodada
NOVA = "Live de vendas por R$ 69,90. Aproveite."

_ANTIGAS = re.compile(
    r"30 dias grátis(?:, com a live liberada)?\.\s+Sem cartão, sem fidelidade\s*[—–-]\s*"
    r"você só continua se fizer sentido\."
    r"|Teste grátis de 30 dias(?:, com 2 lives)?, sem cartão\."
    r"|Teste grátis pelo link da bio\."
    r"|E o melhor: você pode começar grátis, sem precisar de cartão de crédito e sem "
    r"instalar outro aplicativo para começar\.", re.I)
_SOBRA = re.compile(r"teste gr[aá]tis|30 dias gr[aá]tis|gr[aá]tis por 30 dias|30 dias de teste"
                    r"|come(?:ce|çar|ce a usar) gr[aá]tis|sem (?:precisar de )?cart[aã]o", re.I)


def trocar(texto):
    """(texto novo, frases antigas encontradas). A oferta nova entra uma vez so."""
    achadas = []

    def _um(m):
        achadas.append(m.group(0))
        return NOVA if len(achadas) == 1 and NOVA not in (texto or "") else ""

    novo = _ANTIGAS.sub(_um, texto or "")
    if len(achadas) > 1 or (achadas and NOVA in (texto or "")):
        novo = re.sub(r"[ \t]{2,}", " ", novo)
        novo = re.sub(r"\n{3,}", "\n\n", novo).strip()
    return novo, achadas


def sobrou(texto):
    return bool(_SOBRA.search(texto or ""))


def _listar(fb, borda, campos, paginas=30):
    """Todas as paginas da lista. Erro da Meta para tudo: lista pela metade
    faria parecer que acabou."""
    itens, depois = [], None
    for _ in range(paginas):
        params = {"fields": campos, "limit": 50, "access_token": fb.token_pagina()}
        if depois:
            params["after"] = depois
        r = fb._ok(_get_pagina(fb, f"{fb._pagina()}/{borda}", params), f"lista {borda}")
        itens += r.get("data") or []
        pag = r.get("paging") or {}
        depois = (pag.get("cursors") or {}).get("after") if pag.get("next") else None
        if not depois:
            return itens
    raise RuntimeError(f"facebook lista {borda}: passou de {paginas} paginas")


def _get_pagina(fb, caminho, params):
    """Leitura com o token da Pagina (o _get da classe usa o do sistema)."""
    if fb._get_fn is not None:
        return fb._get_fn(caminho, params)
    from . import config
    return net.get(f"{config.GRAPH}/{caminho}", params=params).json()


def levantar(fb):
    """[(id, campo, texto antigo)] de fotos/posts e de videos, sem repetir."""
    videos = {v["id"]: v.get("description") or "" for v in _listar(fb, "videos", "id,description")}
    for v in _listar(fb, "video_reels", "id,description"):
        videos[v["id"]] = v.get("description") or ""
    itens = [(i, "description", t) for i, t in videos.items()]
    campos = "id,message,attachments{media_type,target{id}}"
    for p in _listar(fb, "published_posts", campos):
        anexos = (p.get("attachments") or {}).get("data") or []
        alvo = {(a.get("target") or {}).get("id") for a in anexos}
        if alvo & set(videos):
            continue   # o texto do video se troca no proprio video
        itens.append((p["id"], "message", p.get("message") or ""))
    return itens


def rodar(fb, corrigir=False, pausa=3, sleep_fn=time.sleep, diga=print):
    itens = levantar(fb)
    a_trocar, a_mao = [], []
    for i, campo, texto in itens:
        novo, frases = trocar(texto)
        if frases:
            a_trocar.append((i, campo, novo, frases))
        if sobrou(novo):
            a_mao.append(i)
    diga(f"publicacoes lidas: {len(itens)} | com a frase antiga: {len(a_trocar)} | conferir a mao: {len(a_mao)}")
    for i in a_mao:
        diga(f"conferir a mao: {i}")
    feitos, erros, seguidos = 0, 0, {}   # seguidos: por tipo (video ou post)
    for i, campo, novo, frases in a_trocar:
        diga(f"{i} | antes: {' / '.join(frases)}")
        if not corrigir or seguidos.get(campo, 0) >= MAX_SEGUIDOS:
            continue
        try:
            fb._ok(fb._post(i, {campo: novo}), "trocar legenda")
            feitos, seguidos[campo] = feitos + 1, 0
        except Exception as e:  # noqa: BLE001
            erros, seguidos[campo] = erros + 1, seguidos.get(campo, 0) + 1
            diga(f"nao trocou {i}: {net.sem_segredo(e)}")
            # Limite da Meta: insistir so atrasa a volta.
            if "(#4)" in str(e):
                diga("parei: limite da Meta")
                break
            if seguidos[campo] >= MAX_SEGUIDOS:
                diga(f"parei com {campo}: erros demais seguidos; sigo com o outro tipo")
        sleep_fn(pausa)
    diga(f"trocadas: {feitos} | erros: {erros}" if corrigir else "so olhei, nada foi trocado")
    return {"lidas": len(itens), "achadas": len(a_trocar), "trocadas": feitos,
            "erros": erros, "a_mao": len(a_mao)}
