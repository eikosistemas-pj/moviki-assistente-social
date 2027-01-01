# -*- coding: utf-8 -*-
"""Oferta antiga nas legendas ja publicadas na Pagina (31/12/2026)."""
import pytest

from src import legendas_facebook as lf
from src.social.facebook import Facebook

ANTIGA = "30 dias grátis. Sem cartão, sem fidelidade — você só continua se fizer sentido."


class Graph:
    def __init__(self, falha=False):
        self.posts, self.falha = [], falha

    def get(self, caminho, params):
        if caminho == "PAG":
            return {"access_token": "tp"}
        if caminho == "PAG/videos":
            return {"data": [{"id": "v1", "description": f"Video.\n\n{ANTIGA}\n\n#live"}]}
        if caminho == "PAG/video_reels":
            return {"data": [{"id": "v1", "description": f"Video.\n\n{ANTIGA}\n\n#live"}]}
        if params.get("after") == "c1":
            return {"data": [{"id": "p3", "message": "Ganhe 30 dias de teste no Pro"}]}
        return {"data": [
            {"id": "p1", "message": f"Foto. {ANTIGA}"},
            {"id": "p2", "message": "Sem oferta."},
            {"id": "pv", "message": ANTIGA, "attachments": {"data": [{"target": {"id": "v1"}}]}},
        ], "paging": {"next": "x", "cursors": {"after": "c1"}}}

    def post(self, caminho, params):
        self.posts.append((caminho, params))
        return {"error": {"message": "nao pode"}} if self.falha else {"success": True}


def _fb(g):
    return Facebook(page_id="PAG", token="t", post_fn=g.post, get_fn=g.get)


@pytest.mark.parametrize("frase", [
    ANTIGA,
    "30 dias grátis, com a live liberada. Sem cartão, sem fidelidade — você só continua se fizer sentido.",
    "Teste grátis de 30 dias, sem cartão.",
    "Teste grátis de 30 dias, com 2 lives, sem cartão.",
    "Teste grátis pelo link da bio.",
])
def test_troca_a_frase_e_guarda_o_resto(frase):
    novo, achadas = lf.trocar(f"Gancho.\n\n{frase}\n\n#moviki")
    assert novo == f"Gancho.\n\n{lf.NOVA}\n\n#moviki"
    assert achadas == [frase] and not lf.sobrou(novo)


def test_duas_frases_viram_uma_oferta_so():
    novo, _ = lf.trocar(f"A. {ANTIGA}\n\nTeste grátis de 30 dias, sem cartão.\n\n#x")
    assert novo.count(lf.NOVA) == 1 and not lf.sobrou(novo)


def test_legenda_sem_a_oferta_nao_muda():
    assert lf.trocar("Entrega grátis no bairro.") == ("Entrega grátis no bairro.", [])
    assert not lf.sobrou("Entrega grátis no bairro.")


def test_ver_nao_escreve_nada():
    g = Graph()
    r = lf.rodar(_fb(g), diga=lambda *_: None)
    assert g.posts == [] and r["achadas"] == 2 and r["a_mao"] == 1 and r["lidas"] == 4


def test_corrigir_troca_video_no_video_e_foto_no_post():
    g = Graph()
    r = lf.rodar(_fb(g), corrigir=True, sleep_fn=lambda s: None, diga=lambda *_: None)
    assert r["trocadas"] == 2
    assert g.posts[0] == ("v1", {"description": f"Video.\n\n{lf.NOVA}\n\n#live"})
    assert g.posts[1] == ("p1", {"message": f"Foto. {lf.NOVA}"})


def test_erro_e_contado_e_nao_derruba():
    g = Graph(falha=True)
    r = lf.rodar(_fb(g), corrigir=True, sleep_fn=lambda s: None, diga=lambda *_: None)
    assert r["erros"] == 2 and r["trocadas"] == 0


def test_lista_com_erro_para_tudo():
    fb = Facebook(page_id="PAG", token="t", post_fn=lambda c, p: {},
                  get_fn=lambda c, p: {"error": {"message": "sem permissao"}})
    with pytest.raises(RuntimeError):
        lf.rodar(fb, corrigir=True, diga=lambda *_: None)


def _rodar_com_erros(monkeypatch, itens, erro_de):
    fb = _fb(Graph())
    monkeypatch.setattr(lf, "levantar", lambda _: [(i, "message", ANTIGA) for i in itens])

    def _post(i, _dados):
        if erro_de(i):
            raise RuntimeError(erro_de(i))
        return {"id": i}

    monkeypatch.setattr(fb, "_post", _post)
    return lf.rodar(fb, corrigir=True, sleep_fn=lambda s: None, diga=lambda *_: None)


def test_motivo_da_meta_aparece_no_erro(monkeypatch):
    from src import util_net

    class R:
        status_code = 500

        def __init__(self, corpo):
            self.corpo = corpo

        def json(self):
            if self.corpo is None:
                raise ValueError("sem json")
            return self.corpo

    monkeypatch.setattr(util_net.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match=r"HTTP 500 \(#368/7\) bloqueado"):
        util_net._tentar(lambda: R({"error": {"code": 368, "error_subcode": 7, "message": "bloqueado"}}))
    for corpo in (None, [], {"error": "texto"}):
        with pytest.raises(RuntimeError, match="HTTP 500$"):
            util_net._tentar(lambda c=corpo: R(c))


def test_limite_da_meta_para_na_hora(monkeypatch):
    r = _rodar_com_erros(monkeypatch, ["a", "b", "c"],
                         lambda i: "(#4) Application request limit reached")
    assert r["erros"] == 1 and r["trocadas"] == 0


def test_video_recusado_nao_impede_os_posts(monkeypatch):
    fb = _fb(Graph())
    itens = [(f"v{n}", "description", ANTIGA) for n in range(5)] + [("p1", "message", ANTIGA)]
    monkeypatch.setattr(lf, "levantar", lambda _: itens)
    pedidos = []

    def _post(i, _dados):
        pedidos.append(i)
        if i.startswith("v"):
            raise RuntimeError("HTTP 500")
        return {"id": i}

    monkeypatch.setattr(fb, "_post", _post)
    r = lf.rodar(fb, corrigir=True, sleep_fn=lambda s: None, diga=lambda *_: None)
    assert pedidos == ["v0", "v1", "v2", "p1"] and r["trocadas"] == 1 and r["erros"] == 3
