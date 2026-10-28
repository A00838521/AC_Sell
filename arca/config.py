from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FUENTE = RAIZ.parent / "parquet" / "limpio"
DATOS = RAIZ / "data"
LAGO = DATOS / "lago"
SUBIDAS = DATOS / "subidas"
BD = DATOS / "arca.duckdb"
MODELOS = RAIZ / "modelos"
DEMO = RAIZ / "demo_semanas"
ASSETS = RAIZ / "assets"
PUBLICADO = RAIZ / "publicado"
BD_PUBLICADA = PUBLICADO / "tablero.duckdb"

CORTE_INICIAL = date(2025, 9, 29)
VENTANA = 13
MIN_SEMANAS = 8
K_ARQUETIPOS = 6
N_GEMELAS = 20
PEER = 0.60
CUANTIL = 0.75
K_ENCOGIMIENTO = 8
REAJUSTE_ARQUETIPOS = 4
PASO_CORTES = 4
TOP_N = 3
SEMANAS_SIMULACION = 13
RAMPA = 4
CATS_MARGINALES = ("SALSA PICANTE", "MODULO PARENT")

PARAMETROS = {"vida_media": 26.0, "alfa_perfil": 0.3}

MEMORIA_DUCKDB = "3GB"
