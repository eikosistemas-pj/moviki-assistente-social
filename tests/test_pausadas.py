# -*- coding: utf-8 -*-
"""31/12/2026: o teste gratis acabou para conta nova. Peca que mostra a oferta
fica segurada, sem ser apagada, ate a arte ser refeita."""
import json
import re
from datetime import date

from src import config, grade, material, youtube


def test_peca_segurada_nao_sai_e_volta_com_arquivo_novo(monkeypatch):
    monkeypatch.setattr(material, "carregar_pausadas", lambda: {"x": "material/story/x.jpg"})
    it = {"id": "x", "tipo": "story", "titulo": "X", "arquivo": "material/story/x.jpg", "w": 1080, "h": 1920}
    assert material.pecas({"itens": [it]}, "story", excluir=set()) == []
    novo = dict(it, arquivo="material/story/x-2.jpg")
    assert [p["id"] for p in material.pecas({"itens": [novo]}, "story", excluir=set())] == ["x"]


def test_lista_real_carrega():
    p = material.carregar_pausadas()
    assert len(p) > 100 and "balcao-de-live-checklist" not in p


def test_video_pausado_da_grade_nao_sai_em_lugar_nenhum():
    itens, ruins = grade.validos()
    assert not ruins
    pausados = [i for i in itens if i.get("pausado")]
    assert pausados
    dia = date(2027, 1, 2)
    assert all(grade.situacao(i, dia) == "pausado" for i in pausados)
    assert not set(youtube._fontes([], pausados, dia))


def test_nenhum_texto_que_vai_ao_ar_promete_teste_gratis():
    ruim = re.compile(r"30 dias gr[aá]tis|teste gr[aá]tis", re.I)
    for i in grade.carregar()["itens"]:
        assert not ruim.search(i["legenda"]), i["id"]
    y = json.loads((config.CONTEUDO_DIR / "youtube.json").read_text(encoding="utf-8"))
    for q in y["fila"]:
        assert not ruim.search(q.get("descricao", "") + (q.get("comentario") or "")), q["id"]
    assert not ruim.search(youtube.COMENTARIO_PADRAO + youtube.reserva_descricao())
