# -*- coding: utf-8 -*-
"""Kit TikTok: material novo primeiro e conteudo/tiktok_novos.json (18/12/2026), sem rede."""
import json
import tempfile
from datetime import date, timedelta
from pathlib import Path

from src import config, estado, tiktok

B = "https://firebasestorage.googleapis.com/v0/b/moviki-app.firebasestorage.app/o/material%2F"
HOJE = date(2026, 12, 18)


def _tmp(monkeypatch):
    monkeypatch.setattr(config, "ESTADO_DIR", Path(tempfile.mkdtemp()))
    monkeypatch.setattr(config, "CARTELA_TIKTOK", False)


def _v(i, cat="moda"):
    return {"id": f"video-{i}", "url": f"https://app.moviki.com.br/material/video-{i}.mp4",
            "titulo": f"Vídeo {i}", "categoria": cat, "legenda_ig": "Vídeo bom.\n\nConheça pelo link da bio."}


def _item(k, **kw):
    b = {"id": f"pv-{k}", "titulo": f"Peça {k}", "ramo": "moda",
         "video": B + f"pv-anuncio-{k}.mp4?alt=media", "capa": B + f"pv-anuncio-{k}-capa.jpg?alt=media",
         "legenda": "A cliente vê a peça nela.\n\nConheça pelo link da bio."}
    b.update(kw)
    return b


def test_item_valido_vira_video_e_sem_arquivo_fica_esperando():
    vids, esp, rec = tiktok.videos_novos([_item("a"), _item("b")], existe=lambda u: "pv-anuncio-a" in u)
    assert [v["id"] for v in vids] == ["pv-a"]
    assert vids[0]["capa"].endswith("pv-anuncio-a-capa.jpg?alt=media")
    assert [e["id"] for e in esp] == ["pv-b"] and rec == []


def test_endereco_fora_do_storage_do_moviki_e_recusado():
    ruins = [_item("x", video="https://exemplo.com/material%2Fx.mp4?alt=media"),
             _item("y", video=B + "y.mov?alt=media"),
             _item("z", id="Z maiusculo"),
             _item("w", legenda="")]
    vids, esp, rec = tiktok.videos_novos(ruins, existe=lambda u: True)
    assert vids == [] and esp == [] and len(rec) == 4


def test_ativo_false_fica_de_fora():
    vids, esp, rec = tiktok.videos_novos([_item("a", ativo=False)], existe=lambda u: True)
    assert vids == [] and esp == [] and rec == []


def test_arquivo_com_defeito_nao_derruba(tmp_path):
    p = tmp_path / "x.json"
    p.write_text("{quebrado", encoding="utf-8")
    assert tiktok.carregar_novos(p) == []


def test_novo_toma_o_lugar_de_repeticao_mas_hoje_nao_muda():
    vids = [_v(i, cat=f"c{i}") for i in range(1, 9)]
    # semana passada usou 1..7; a semana atual repete 1..7
    agenda = {(HOJE - timedelta(days=7 - n)).isoformat(): f"video-{n + 1}" for n in range(7)}
    agenda.update({(HOJE + timedelta(days=n)).isoformat(): f"video-{n + 1}" for n in range(7)})
    nova = tiktok.planejar(vids, HOJE, agenda)
    assert nova[HOJE.isoformat()] == "video-1"                    # hoje fica
    semana = [nova[(HOJE + timedelta(days=n)).isoformat()] for n in range(7)]
    assert "video-8" in semana[1:]                                  # o novo entrou ja nesta semana
    assert len(set(semana)) == 7


def test_semana_sem_repeticao_nao_muda():
    vids = [_v(i, cat=f"c{i}") for i in range(1, 9)]
    agenda = {(HOJE + timedelta(days=n)).isoformat(): f"video-{n + 1}" for n in range(7)}
    nova = tiktok.planejar(vids, HOJE, agenda)
    assert {d: nova[d] for d in agenda} == agenda


def test_atualizar_junta_novos_marca_novo_e_lista_a_fila(monkeypatch):
    _tmp(monkeypatch)
    vids = [_v(i, cat=f"c{i}") for i in range(1, 8)]
    agenda = {(HOJE - timedelta(days=7 - n)).isoformat(): f"video-{n + 1}" for n in range(7)}
    agenda.update({(HOJE + timedelta(days=n)).isoformat(): f"video-{n + 1}" for n in range(7)})
    estado.gravar_lista("tiktok.json", {"agenda": agenda})
    novos = [_item(k, ramo=r) for k, r in zip("abcdefgh", ("moda", "moda", "beleza", "joalheria", "moda", "moda", "beleza", "moda"))]
    tk = tiktok.atualizar(vids, HOJE, novos=novos, existe=lambda u: True)
    dias = tk["dias"]
    assert dias[0]["id"] == "video-1" and dias[0]["novo"] is False
    assert all(d["novo"] for d in dias[1:])                         # 6 repeticoes trocadas por novos
    assert len(tk["fila"]) == 2 and all(f["id"].startswith("pv-") for f in tk["fila"])
    assert tk["fila"][0]["legenda"].startswith(config.CHAMADA_TIKTOK)
    assert tk["esperando_arquivo"] == [] and tk["recusados"] == []


def test_arquivo_do_repositorio_e_valido():
    dados = json.loads((config.CONTEUDO_DIR / "tiktok_novos.json").read_text(encoding="utf-8"))
    vids, esp, rec = tiktok.videos_novos(dados["itens"], existe=lambda u: True)
    assert rec == [] and len(vids) == len(dados["itens"])
