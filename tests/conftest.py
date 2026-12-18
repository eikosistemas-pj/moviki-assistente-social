# -*- coding: utf-8 -*-
"""Teste nunca le o conteudo/tiktok_novos.json de verdade: ele faz HEAD no
Firebase e mudaria a contagem de videos dos testes do Kit TikTok."""
import pytest

from src import tiktok


@pytest.fixture(autouse=True)
def _sem_tiktok_novos_real(monkeypatch):
    monkeypatch.setattr(tiktok, "NOVOS", "tiktok_novos-nao-existe-em-teste.json")
