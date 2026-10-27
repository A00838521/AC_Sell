"""Separa las semanas posteriores al corte inicial en archivos semanales (como los mandaría Arca)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arca import config, db  # noqa: E402

ARCHIVOS = {"sellout": "sellout_semanal", "sellin": "sellin_semanal"}


def preparar(corte=config.CORTE_INICIAL):
    con = db.conectar(":memory:")
    for tipo, archivo in ARCHIVOS.items():
        fuente = config.FUENTE / f"{archivo}.parquet"
        semanas = [r[0] for r in con.execute(
            f"SELECT DISTINCT year_week FROM read_parquet('{fuente}') WHERE year_week > ? ORDER BY 1",
            [corte]).fetchall()]
        for s in semanas:
            carpeta = config.DEMO / str(s)
            carpeta.mkdir(parents=True, exist_ok=True)
            destino = carpeta / f"{tipo}_{s}.csv.gz"
            if destino.exists():
                continue
            con.execute(f"COPY (SELECT * FROM read_parquet('{fuente}') WHERE year_week = DATE '{s}') "
                        f"TO '{destino}' (HEADER, COMPRESSION gzip)")
            print("Demo:", destino.name)
    con.close()


if __name__ == "__main__":
    preparar()
