# -*- coding: utf-8 -*-
"""
Kit TikTok do dia (28/09/2026).

POR QUE NAO E AUTOMATICO
  A API de postagem do TikTok so publica em modo PUBLICO depois de uma
  auditoria, e as regras dela nao aprovam ferramenta que so posta na propria
  conta. Sem auditoria o video sai privado. Robo de navegador viola as regras
  e derruba a conta. Entao o robo prepara e o Paulo posta pelo app (1 minuto)
  — e, postando pelo app, ainda da pra por o som em alta, que a API nem tem.

O QUE O ROBO FAZ
  No relatorio das redes (~08h e ~22h) monta a agenda de 7 dias: um video
  por dia, tirado dos videos 9:16 do Material de apoio que ja passaram por
  TODAS as travas da pagina oficial (legenda sem voz de parceiro, sem live
  com LIVE_NA_PAGINA desligado, so_parceiro, triagem por imagem, compliance).
  A agenda fica em estado/tiktok.json e NAO muda entre as duas rodadas do
  dia: o video de hoje e o mesmo de manha e a noite.

ROTACAO
  Video nunca usado primeiro; depois o usado ha mais tempo. Nunca o mesmo
  ramo dois dias seguidos quando houver alternativa. Nunca o mesmo video
  duas vezes em 7 dias: com menos de 7 videos liberados, sobra dia sem kit. Video que saiu do
  catalogo (ou foi barrado) sai da agenda e o dia e preenchido de novo.

MATERIAL NOVO PRIMEIRO (18/12/2026, pedido do Paulo: "o TikTok nao pode
ficar de lado")
  Video que nunca foi para o kit nao espera a semana planejada acabar: ele
  toma o lugar de uma REPETICAO marcada de amanha em diante (hoje nunca muda,
  para o video da manha ser o mesmo da noite). O que nao couber nos 7 dias
  vai para `fila` no relatorio, com a legenda pronta, e o painel do dono
  mostra em "Material novo esperando vaga".

  Material que NAO passa pelo Material de apoio (anuncio, peca so da marca)
  entra pelo arquivo conteudo/tiktok_novos.json. Cada item aponta para um
  video ja no Firebase Storage (pasta material/). Enquanto o arquivo nao
  existir la, o item fica "esperando arquivo" e aparece sozinho na rodada
  seguinte ao upload.
"""
import json
import re
from datetime import timedelta

from . import compliance, config, conteudo, estado

ARQUIVO = "tiktok.json"
DIAS = 7            # hoje + 6
GUARDAR = 120       # dias de historico da agenda
NOVOS = "tiktok_novos.json"    # em conteudo/
FILA_MAX = 12       # quantos novos sem vaga o relatorio lista

_BASE = r"^https://firebasestorage\.googleapis\.com/v0/b/moviki-app\.firebasestorage\.app/o/material%2F[a-z0-9][a-z0-9_-]{1,80}"  # 19/12/2026: "_" aceito (Firebase renomeia envio repetido para <nome>_2)
_TOKEN = r"(&token=[A-Za-z0-9-]{10,80})?$"
VIDEO_OK = re.compile(_BASE + r"\.mp4\?alt=media" + _TOKEN)
CAPA_OK = re.compile(_BASE + r"\.(jpg|jpeg|png|webp)\?alt=media" + _TOKEN)
ID_OK = re.compile(r"^[a-z0-9][a-z0-9-]{2,60}$")


def _existe(url):
    """O video ja esta no Storage? Falha de rede conta como 'ainda nao'."""
    try:
        import requests
        r = requests.head(url, timeout=15, allow_redirects=True)
        if r.status_code == 405:
            r = requests.get(url, timeout=15, stream=True)
            r.close()
        return r.status_code == 200
    except Exception:  # noqa: BLE001
        return False


def carregar_novos(caminho=None):
    """Itens de conteudo/tiktok_novos.json. Arquivo ausente ou com defeito = []."""
    caminho = caminho or (config.CONTEUDO_DIR / NOVOS)
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    itens = dados.get("itens") if isinstance(dados, dict) else dados
    return [i for i in (itens or []) if isinstance(i, dict)]


def videos_novos(itens, existe=None):
    """Converte os itens do tiktok_novos.json para o formato dos videos do
    Material de apoio. Devolve (videos, esperando, recusados)."""
    existe = existe or _existe
    videos, esperando, recusados = [], [], []
    vistos = set()
    for it in itens:
        pid = str(it.get("id") or "").strip()
        url = str(it.get("video") or "").strip()
        capa = str(it.get("capa") or "").strip()
        titulo = str(it.get("titulo") or "").strip()
        legenda_txt = str(it.get("legenda") or "").strip()
        if it.get("ativo") is False:
            continue
        if not ID_OK.match(pid) or pid in vistos or not titulo or not legenda_txt or not VIDEO_OK.match(url):
            recusados.append(pid or "(sem id)")
            continue
        vistos.add(pid)
        if not existe(url):
            esperando.append({"id": pid, "titulo": titulo})
            continue
        reserva = f"{titulo.rstrip('.')}.\n\nConheça pelo link da bio."
        videos.append({
            "id": pid,
            "origem": "tiktok_novos",
            "url": url,
            "capa": capa if CAPA_OK.match(capa) else None,
            "titulo": titulo,
            "categoria": str(it.get("ramo") or "geral"),
            "legenda_ig": compliance.garantir(legenda_txt, reserva),
            "duracao": it.get("duracao"),
        })
    return videos, esperando, recusados


def legenda(peca, dia):
    """Legenda do TikTok: a do Instagram (ja na voz da marca, 'link da bio')
    + ate 5 hashtags do ramo e da data comemorativa."""
    base = (peca.get("legenda_ig") or "").strip()
    reserva = f"{(peca.get('titulo') or 'Seu negócio no mapa').strip().rstrip('.')}.\n\nConheça pelo link da bio."
    texto = compliance.garantir(base or reserva, reserva)
    # 09/10/2026: no TikTok so o direct dispara o funil do ManyChat (comentario
    # nao tem gatilho no Brasil). A chamada abre a legenda, antes da dobra.
    if config.CHAMADA_TIKTOK:
        texto = compliance.garantir(f"{config.CHAMADA_TIKTOK}\n\n{texto}", texto)
    tags = conteudo.hashtags("conversao", peca.get("categoria"), dia)
    return f"{texto}\n\n{tags}".strip(), tags


def _ultimo_uso(agenda, antes_de):
    uso = {}
    for d, pid in agenda.items():
        if d < antes_de and pid:
            uso[pid] = max(uso.get(pid, ""), d)
    return uso


def planejar(videos, hoje, agenda=None):
    """Agenda {AAAA-MM-DD: id} para hoje..hoje+6. Dias ja planejados com video
    ainda valido nao mudam."""
    agenda = dict(agenda or {})
    validos = {v["id"]: v for v in videos}
    dias = [(hoje + timedelta(days=n)).isoformat() for n in range(DIAS)]
    for d in dias:
        if agenda.get(d) not in validos:
            agenda.pop(d, None)
    if not validos:
        return agenda
    # 18/12/2026: material novo nao espera a semana planejada acabar. Dia de
    # amanha em diante marcado com REPETICAO (video que ja saiu antes) volta a
    # ficar livre enquanto houver video nunca usado sem lugar na semana.
    passado = {p for d, p in agenda.items() if d < dias[0] and p}
    nunca = [i for i in validos if i not in passado and i not in agenda.values()]
    for d in dias[1:]:
        if not nunca:
            break
        if agenda.get(d) in passado:
            agenda.pop(d, None)
            nunca.pop(0)
    for i, d in enumerate(dias):
        if d in agenda:
            continue
        uso = _ultimo_uso({k: v for k, v in agenda.items() if k != d}, "9999")
        ontem = agenda.get((hoje + timedelta(days=i - 1)).isoformat())
        amanha = agenda.get((hoje + timedelta(days=i + 1)).isoformat())
        vizinhos = {validos[x].get("categoria") for x in (ontem, amanha) if x in validos}
        semana = {agenda.get(x) for x in dias if x != d}

        def ordem(v):
            # 18/12/2026: video nunca usado vem antes da variedade de ramo, para o
            # material novo nao ficar para depois so por ser do mesmo ramo do vizinho.
            return (v["id"] in passado,
                    v.get("categoria") in vizinhos and v.get("categoria") not in (None, "geral"),
                    uso.get(v["id"], ""),                    # nunca usado ("") primeiro
                    v["id"])
        # Mesmo video duas vezes na mesma semana, nunca: o TikTok derruba o
        # alcance de conteudo repetido. Faltou video novo = dia sem kit.
        livres = [v for v in validos.values() if v["id"] not in semana]
        if livres:
            agenda[d] = sorted(livres, key=ordem)[0]["id"]
    corte = (hoje - timedelta(days=GUARDAR)).isoformat()
    return {d: p for d, p in sorted(agenda.items()) if d >= corte}


def kit(videos, hoje, agenda):
    validos = {v["id"]: v for v in videos}
    passado = {p for d, p in agenda.items() if d < hoje.isoformat() and p}
    saida = []
    for n in range(DIAS):
        dia = hoje + timedelta(days=n)
        v = validos.get(agenda.get(dia.isoformat()))
        if not v:
            continue
        texto, tags = legenda(v, dia)
        saida.append({
            "dia": dia.isoformat(),
            "hoje": n == 0,
            "id": v["id"],
            "titulo": v.get("titulo", ""),
            "ramo": v.get("categoria", ""),
            "video": v["url"],
            # "video_cartela" (09/10/2026): o mesmo video com a cartela
            # "Mande LIVE no direct" no fim; posto por cartela.kit_tiktok.
            "capa": v.get("capa_triagem") or v.get("capa") or "",
            "duracao": v.get("duracao"),
            "legenda": texto,
            "hashtags": tags,
            "novo": v["id"] not in passado,
        })
    return saida


def fila(videos, hoje, agenda):
    """Videos nunca usados que nao couberam nos 7 dias, com a legenda pronta,
    para o Paulo postar um a mais no dia se quiser."""
    usados = {p for p in agenda.values() if p}
    saida = []
    for v in videos:
        if v["id"] in usados:
            continue
        texto, tags = legenda(v, hoje)
        saida.append({
            "id": v["id"], "titulo": v.get("titulo", ""), "ramo": v.get("categoria", ""),
            "video": v["url"], "capa": v.get("capa_triagem") or v.get("capa") or "",
            "duracao": v.get("duracao"), "legenda": texto, "hashtags": tags, "novo": True,
        })
        if len(saida) >= FILA_MAX:
            break
    return saida


def legenda_grade(item, dia):
    """Legenda do TikTok para video da grade (Guias FARO): a chamada do direct
    com a palavra do proprio guia abre a legenda (o 'Mande LIVE' nao entra)."""
    palavra = item["tiktok"]["palavra"]
    chamada = f"\U0001f4e9 Mande {palavra} no direct que eu te mando o link do Guia FARO."
    base = str(item.get("legenda") or "").strip()
    reserva = f"{str(item.get('titulo') or 'Guia FARO').strip().rstrip('.')}."
    texto = compliance.garantir(f"{chamada}\n\n{base}", f"{chamada}\n\n{reserva}")
    tags = conteudo.hashtags("conversao", item.get("ramo"), dia)
    return f"{texto}\n\n{tags}".strip(), tags


def com_grade(dias, hoje, itens_do_dia=None):
    """Troca o video do Material de apoio pelo da grade nos dias em que um Guia
    FARO tem versao TikTok marcada. Esse video ja traz o proprio fim
    ('Mande <PALAVRA> no direct'), entao nao ganha a cartela 'Mande LIVE'."""
    from . import grade
    itens_do_dia = itens_do_dia or grade.tiktok_do_dia
    por_dia = {d["dia"]: d for d in dias}
    for n in range(DIAS):
        dia = hoje + timedelta(days=n)
        achados = itens_do_dia(dia)
        if not achados:
            continue
        it = achados[0]
        texto, tags = legenda_grade(it, dia)
        por_dia[dia.isoformat()] = {
            "dia": dia.isoformat(), "hoje": n == 0, "id": "grade:" + it["id"],
            "titulo": it.get("titulo", ""), "ramo": it.get("ramo", ""),
            "video": it["tiktok"]["video"], "capa": it.get("capa") or "",
            "duracao": None, "legenda": texto, "hashtags": tags,
            "sem_cartela": True, "palavra": it["tiktok"]["palavra"],
        }
    return [por_dia[k] for k in sorted(por_dia)]


def atualizar(videos, hoje, novos=None, existe=None):
    """Le a agenda salva, completa os 7 dias, grava e devolve o bloco do relatorio.
    `novos`: itens do conteudo/tiktok_novos.json (None = le o arquivo)."""
    novos = carregar_novos() if novos is None else novos
    extra, esperando, recusados = videos_novos(novos, existe)
    ids = {v["id"] for v in videos}
    extra = [v for v in extra if v["id"] not in ids]
    # Fila: os mais novos no topo (tiktok_novos.json, depois o fim do catalogo).
    ordem_fila = extra + list(reversed(list(videos)))
    videos = extra + list(videos)
    salvo = estado.ler_lista(ARQUIVO)
    salvo = salvo if isinstance(salvo, dict) else {}
    agenda = planejar(videos, hoje, salvo.get("agenda"))
    estado.gravar_lista(ARQUIVO, {"agenda": agenda})
    dias = kit(videos, hoje, agenda)
    try:
        dias = com_grade(dias, hoje)
    except Exception as e:  # noqa: BLE001
        print(f"kit tiktok: grade fora ({str(e)[:120]}) -> so o Material de apoio.")
    try:
        from . import cartela
        dias = cartela.kit_tiktok(dias, hoje.isoformat())
    except Exception as e:  # noqa: BLE001
        print(f"kit tiktok: cartela fora ({str(e)[:120]}) -> video original.")
    return {
        "videos_disponiveis": len(videos),
        "live_na_pagina": config.LIVE_NA_PAGINA,
        "dias": dias,
        "fila": fila(ordem_fila, hoje, agenda),
        "esperando_arquivo": esperando,
        "recusados": recusados,
    }
