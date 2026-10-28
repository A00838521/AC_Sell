"""Crea la base desde cero con la historia hasta el corte inicial, corre el backtest
y deja listos los archivos semanales de la demo.

Uso:  .venv/bin/python scripts/inicializar.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arca import config, db, evaluacion, pipeline  # noqa: E402
from preparar_demo import preparar  # noqa: E402

if __name__ == "__main__":
    inicio = time.time()
    paso = lambda m: print(f"[{time.time() - inicio:6.1f}s] {m}", flush=True)
    paso("Preparando archivos semanales de la demo")
    preparar(config.CORTE_INICIAL)
    con = pipeline.inicializar(config.CORTE_INICIAL, paso)
    paso("Backtest contra las 13 semanas siguientes")
    res = evaluacion.backtest(con, config.CORTE_INICIAL)
    db.publicar(con)
    for m in res["metodos"]:
        print(f"  {m['metodo']:<30} AUC {m['auc']:.3f}  precisión top {m['precision_top']:.1%}  "
              f"valor top {m['valor_top']:.1%}  acierto top 1 por tienda {m['recall_1']:.1%}")
    s = res["simulador"]
    print(f"  Simulador: {s['dentro_rango']:.0%} de {s['pares']} adopciones dentro del rango; "
          f"real semanal {s['real_semanal']:,.0f} vs estimado medio {s['estimado_medio']:,.0f}")
    con.close()
    paso("Listo. Ahora: .venv/bin/streamlit run app.py")