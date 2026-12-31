# -*- coding: utf-8 -*-
"""Troca a oferta antiga nas legendas da Pagina. MODO=ver (padrao) so lista."""
import os
import sys

from src.legendas_facebook import rodar
from src.social.facebook import Facebook

if __name__ == "__main__":
    r = rodar(Facebook(), corrigir=os.environ.get("MODO", "ver") == "corrigir")
    sys.exit(1 if r["erros"] else 0)
