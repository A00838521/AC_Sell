"""Simulador de impacto.

La tasa de captura sale de los datos: buscamos tienda x categoría que pasaron de no vender
Arca (8 semanas observadas seguidas en cero) a venderlo, y medimos su venta promedio en las
8 semanas siguientes contra el potencial que les da el modelo. Los percentiles 25, 50 y 75 de
esa tasa son los escenarios conservador, medio y optimista.

La tasa se topa en 1 (no se captura más que la brecha). Incremental semanal = brecha x tasa,
con una rampa lineal de 4 semanas hasta llegar al total.
"""
import numpy as np
import pandas as pd

from . import config, features

ESCENARIOS = {"Conservador": 0.25, "Medio": 0.50, "Optimista": 0.75}


def adopciones_historicas(con, corte):
    cats = features.categorias_ac(con, corte)
    return con.execute("""
        WITH obs AS (SELECT DISTINCT store_id, year_week FROM agg_sellout WHERE year_week <= $corte),
        s AS (
            SELECT o.store_id, o.year_week, c.category, coalesce(a.rev_ac, 0) AS rev_ac
            FROM obs o CROSS JOIN (SELECT unnest($cats) AS category) c
            LEFT JOIN agg_sellout a USING (store_id, year_week, category)),
        w AS (
            SELECT *,
                   sum(rev_ac) OVER previas AS ac_previo, count(*) OVER previas AS n_previo,
                   min(year_week) OVER previas AS inicio_previo,
                   avg(rev_ac) OVER siguientes AS post, count(*) OVER siguientes AS n_post
            FROM s
            WINDOW previas AS (PARTITION BY store_id, category ORDER BY year_week
                               ROWS BETWEEN 8 PRECEDING AND 1 PRECEDING),
                   siguientes AS (PARTITION BY store_id, category ORDER BY year_week
                                  ROWS BETWEEN CURRENT ROW AND 7 FOLLOWING))
        SELECT store_id, category, year_week AS adopcion, post FROM w
        WHERE rev_ac > 0 AND ac_previo = 0 AND n_previo = 8 AND n_post = 8
          AND inicio_previo >= year_week - INTERVAL 12 WEEK
        QUALIFY row_number() OVER (PARTITION BY store_id, category ORDER BY year_week) = 1
        """, {"corte": corte, "cats": cats}).df()


def tasas_captura(con, corte, opps):
    adop = adopciones_historicas(con, corte)
    if adop.empty:
        return pd.DataFrame({"escenario": list(ESCENARIOS), "tasa": [0.2, 0.4, 0.7], "n": 0})
    adop = adop.merge(opps[["store_id", "category", "potencial_modelo"]], on=["store_id", "category"])
    adop = adop[adop["potencial_modelo"] > 1]
    tasa = (adop["post"] / adop["potencial_modelo"]).clip(0, 1)
    return pd.DataFrame({"escenario": list(ESCENARIOS),
                         "tasa": [float(tasa.quantile(q)) for q in ESCENARIOS.values()],
                         "n": len(tasa)})


def simular(opps, tasas, semanas=config.SEMANAS_SIMULACION, rampa=config.RAMPA):
    tasas = dict(zip(tasas["escenario"], tasas["tasa"]))
    base = float(opps["actual"].sum())
    por_tienda = opps[["store_id", "category", "tipo", "actual", "brecha"]].copy()
    for esc, t in tasas.items():
        por_tienda[esc] = por_tienda["brecha"] * t
    curvas = []
    for j in range(1, semanas + 1):
        factor = min(1.0, j / rampa)
        fila = {"semana": j, "Sin acción": base}
        for esc in tasas:
            fila[esc] = base + por_tienda[esc].sum() * factor
        curvas.append(fila)
    curva = pd.DataFrame(curvas)
    resumen = {esc: float((curva[esc] - curva["Sin acción"]).sum()) for esc in tasas}
    resumen["Sin acción"] = base * semanas
    return resumen, curva, por_tienda.sort_values("Medio", ascending=False)


def suma_rampa(semanas=config.SEMANAS_SIMULACION, rampa=config.RAMPA):
    return sum(min(1.0, j / rampa) for j in range(1, semanas + 1))


def resumen_tasas(tasas):
    return {r.escenario: r.tasa for r in tasas.itertuples()} if len(tasas) else {}


def total_incremental(opps, tasas, escenario="Medio"):
    t = resumen_tasas(tasas).get(escenario, np.nan)
    return float((opps["brecha"] * t).sum() * suma_rampa())
