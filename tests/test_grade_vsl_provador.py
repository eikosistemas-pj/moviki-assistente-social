# -*- coding: utf-8 -*-
"""
VSL do provador virtual na grade (18/12/2026).

- `chamada_facebook` por video: "" tira a chamada do Messenger do funil LIVE
  (o video vende o provador de R$ 39,90, nao a live).
- `canais: ["instagram"]` deixa de ser so enfeite: o reel nao e espelhado no
  Facebook (a versao "Comente PROVADOR" so funciona no ManyChat do Instagram).
"""
import json

from src import compliance, config, freio, grade, pecas
from src.social import facebook as fb_mod
from src.social import instagram as ig_mod
from src.social.facebook import Facebook

from .test_chamada_facebook import Graph, _fb
from .test_grade import item


# ------------------------------------------------------------------ Facebook
def test_chamada_vazia_tira_a_chamada_do_messenger():
    assert Facebook.com_chamada("Texto.", "") == "Texto."


def test_chamada_propria_vai_no_fim():
    assert Facebook.com_chamada("Texto.", "Chama no direct.") == "Texto.\n\nChama no direct."


def test_sem_chamada_propria_fica_a_padrao():
    assert Facebook.com_chamada("Texto.", None) == f"Texto.\n\n{config.CHAMADA_FACEBOOK}"


def test_chamada_desligada_vale_tambem_para_a_propria(monkeypatch):
    monkeypatch.setattr(config, "CHAMADA_FACEBOOK", "")
    assert Facebook.com_chamada("Texto.", "Chama no direct.") == "Texto."


def test_reel_publica_sem_chamada_quando_a_peca_pede():
    g = Graph()
    assert _fb(g).reel("https://x/v.mp4", "Legenda do reel.", "") == "v1"
    assert g.chamadas[1][1]["description"] == "Legenda do reel."


# ------------------------------------------------------------------ grade
def test_chamada_facebook_valida_e_vai_para_a_peca():
    it = item(chamada_facebook="")
    assert grade.validar(it) == []
    assert grade.peca(it)["chamada_fb"] == ""
    assert grade.peca(item())["chamada_fb"] is None


def test_chamada_facebook_errada_barra():
    assert any("chamada_facebook" in e for e in grade.validar(item(chamada_facebook=3)))
    assert any("chamada_facebook" in e for e in grade.validar(item(chamada_facebook="x" * 161)))


def test_peca_leva_os_canais():
    assert grade.peca(item(canais=["instagram"]))["canais"] == ["instagram"]


# ------------------------------------------------------------------ publicar
def _publicar(monkeypatch, peca):
    espelhos = []
    monkeypatch.setattr(config, "DRY_RUN", False)
    monkeypatch.setattr(freio, "no_instagram", lambda formato: True)
    monkeypatch.setattr(freio, "sucesso", lambda *a, **k: None)
    monkeypatch.setattr(pecas, "url_publica", lambda p: p["url"])
    monkeypatch.setattr(pecas, "marcar", lambda *a, **k: None)
    monkeypatch.setattr(pecas, "_reel_instagram", lambda *a, **k: "ig1")
    monkeypatch.setattr(ig_mod, "Instagram", lambda **k: object())
    monkeypatch.setattr(fb_mod, "espelhar_formato",
                        lambda formato, midia, url, leg="", chamada=None: espelhos.append((leg, chamada)) or "fb1")
    assert pecas.publicar(peca) == "ig1"
    return espelhos


def test_so_instagram_nao_espelha_no_facebook(monkeypatch):
    p = grade.peca(item(canais=["instagram"]))
    assert _publicar(monkeypatch, p) == []


def test_instagram_e_facebook_espelha_com_a_chamada_da_peca(monkeypatch):
    p = grade.peca(item(chamada_facebook=""))
    assert _publicar(monkeypatch, p) == [(p["legenda_fb"], "")]


def test_peca_fora_da_grade_continua_espelhando(monkeypatch):
    p = grade.peca(item())
    p.pop("canais")
    assert _publicar(monkeypatch, p) == [(p["legenda_fb"], None)]


# ------------------------------------------------------------------ conteudo
def _json(nome):
    return json.loads((config.CONTEUDO_DIR / nome).read_text(encoding="utf-8"))


PROIBIDO = ("grátis", "gratis", "por mês", "/mês", "30 dias", "live", "trial", "exato", "garantid")


def _limpo(txt):
    baixo = txt.lower()
    return not [p for p in PROIBIDO if p in baixo] and compliance.violacoes(txt) == []


def test_vsl_do_provador_na_grade_com_a_oferta_aprovada():
    itens = {i["id"]: i for i in _json("grade.json")["itens"]}
    com, lnk = itens["vsl-provador-comente"], itens["vsl-provador-link"]
    for it in (com, lnk):
        assert grade.validar(it) == []
        assert "Por apenas R$ 39,90 você já tem acesso" in it["legenda"]
        assert _limpo(it["legenda"]) and _limpo(it["titulo"])
        assert it["cartela"] is False and it["vende_live"] is False
    assert com["canais"] == ["instagram"] and "PROVADOR" in com["chamada"]
    assert lnk["canais"] == ["instagram", "facebook"] and lnk["chamada"] == "" and lnk["chamada_facebook"] == ""


def test_vsl_do_provador_no_youtube_e_no_tiktok():
    yt = _json("youtube.json")
    fila = {f["id"]: f for f in yt["fila"]}
    assert yt["fila"][0]["id"] == "vsl-provador-link"
    assert _limpo(fila["vsl-provador-link"]["descricao"]) and _limpo(fila["vsl-provador-link"]["titulo"])
    assert "vsl-provador-comente" in yt["pular"]
    tt = {i["id"]: i for i in _json("tiktok_novos.json")["itens"]}["vsl-provador"]
    assert tt["video"].endswith("material%2Fvsl-provador-link.mp4?alt=media")
    assert _limpo(tt["legenda"])
