"""Features por tienda y por tienda x categoría a una fecha de corte.

Todo se calcula con datos hasta el corte. Las ventas de la ventana se promedian por semana
observada (semanas en que la tienda reportó sell-out) para no castigar a las tiendas que
no reportan todas las semanas.
"""
from datetime import timedelta

import numpy as np
import pandas as pd

from . import config

TAMANOS = {"MICRO": 0, "PEQUEÑO": 1, "MEDIANO": 2, "GRANDE": 3, "EXTRA GRANDE": 4, "SIN TAMAÑO": 2}


def inicio_ventana(corte, semanas=config.VENTANA):
    return corte - timedelta(weeks=semanas - 1)


def peso_temporal(edad_semanas, vida_media):
    return 0.5 ** (np.asarray(edad_semanas, dtype=float) / vida_media)


def encoger(valor, n, referencia, k=config.K_ENCOGIMIENTO):
    return (n * valor + k * referencia) / (n + k)


def categorias(con):
    return [r[0] for r in con.execute("SELECT category FROM categorias ORDER BY 1").fetchall()]


def categorias_ac(con, corte):
    marginales = ", ".join(f"'{c}'" for c in config.CATS_MARGINALES)
    return [r[0] for r in con.execute(f"""
        SELECT category FROM agg_sellout
        WHERE year_week <= ? AND category NOT IN ({marginales})
        GROUP BY 1 HAVING sum(rev_ac) > 0 ORDER BY 1""", [corte]).fetchall()]


def _lista(valores):
    return ", ".join("'" + v.replace("'", "''") + "'" for v in valores)


def tienda_base(con, corte):
    ini = inicio_ventana(corte)
    ini4 = inicio_ventana(corte, 4)
    cats = _lista(categorias_ac(con, corte))
    df = con.execute(f"""
        WITH sem AS (
            SELECT store_id, year_week, sum(rev_tot) AS rev, sum(rev_ac) AS rev_ac,
                   coalesce(sum(rev_tot) FILTER (WHERE category IN ({cats})), 0) AS rev_cats_ac,
                   count(*) FILTER (WHERE rev_ac > 0) AS cats_ac
            FROM agg_sellout WHERE year_week <= $corte GROUP BY ALL),
        res AS (
            SELECT store_id,
                   count(*) AS semanas_obs,
                   count(*) FILTER (WHERE year_week >= $ini) AS semanas_v,
                   avg(rev) FILTER (WHERE year_week >= $ini) AS rev_sem,
                   avg(rev - rev_ac) FILTER (WHERE year_week >= $ini) AS rev_no_ac_sem,
                   avg(rev_ac) FILTER (WHERE year_week >= $ini) AS rev_ac_sem,
                   sum(rev_ac) FILTER (WHERE year_week >= $ini)
                     / nullif(sum(rev_cats_ac) FILTER (WHERE year_week >= $ini), 0) AS share_ac,
                   avg(rev_ac) FILTER (WHERE year_week >= $ini4)
                     / nullif(avg(rev_ac) FILTER (WHERE year_week >= $ini AND year_week < $ini4), 0) AS tendencia
            FROM sem GROUP BY 1),
        ncat AS (
            SELECT store_id, count(DISTINCT category) AS n_cats_ac FROM agg_sellout
            WHERE year_week BETWEEN $ini AND $corte AND rev_ac > 0 GROUP BY 1)
        SELECT t.*, coalesce(r.semanas_obs, 0) AS semanas_obs, coalesce(r.semanas_v, 0) AS semanas_v,
               coalesce(r.rev_sem, 0) AS rev_sem, coalesce(r.rev_no_ac_sem, 0) AS rev_no_ac_sem,
               coalesce(r.rev_ac_sem, 0) AS rev_ac_sem, r.share_ac, r.tendencia,
               coalesce(n.n_cats_ac, 0) AS n_cats_ac
        FROM dim_tiendas t LEFT JOIN res r USING (store_id) LEFT JOIN ncat n USING (store_id)
        """, {"corte": corte, "ini": ini, "ini4": ini4}).df()
    df["tamano_ord"] = df["size"].map(TAMANOS).fillna(2)
    return df


def tienda_categoria(con, corte):
    ini = inicio_ventana(corte)
    cats = categorias_ac(con, corte)
    return con.execute(f"""
        WITH obs AS (
            SELECT store_id, count(DISTINCT year_week) AS semanas_v FROM agg_sellout
            WHERE year_week BETWEEN $ini AND $corte GROUP BY 1),
        tc AS (
            SELECT store_id, category, sum(rev_tot) AS rev_cat, sum(rev_ac) AS rev_ac,
                   sum(rev_tot - rev_ac) AS rev_terceros,
                   count(*) FILTER (WHERE rev_ac > 0) AS sem_ac,
                   count(*) FILTER (WHERE rev_tot - rev_ac > 0.001) AS sem_terceros
            FROM agg_sellout
            WHERE year_week BETWEEN $ini AND $corte AND category IN ({_lista(cats)})
            GROUP BY ALL)
        SELECT o.store_id, c.category, o.semanas_v,
               coalesce(tc.rev_cat, 0) / o.semanas_v AS rev_cat,
               coalesce(tc.rev_ac, 0) / o.semanas_v AS rev_ac,
               greatest(coalesce(tc.rev_terceros, 0), 0) / o.semanas_v AS rev_terceros,
               coalesce(tc.sem_ac, 0) AS sem_ac, coalesce(tc.sem_terceros, 0) AS sem_terceros
        FROM obs o CROSS JOIN (SELECT unnest($cats) AS category) c
        LEFT JOIN tc USING (store_id, category)
        """, {"ini": ini, "corte": corte, "cats": cats}).df()


def disponibilidad_territorio(con, corte):
    ini = inicio_ventana(corte)
    return con.execute("""
        WITH si AS (
            SELECT t.territory_d, s.category, count(DISTINCT s.ac_id) AS clientes_si
            FROM agg_sellin s JOIN dim_tiendas t USING (ac_id)
            WHERE s.year_week BETWEEN $ini AND $corte AND s.si_rev > 0 GROUP BY ALL),
        so AS (
            SELECT t.territory_d, a.category, count(DISTINCT a.store_id) AS tiendas_ac
            FROM agg_sellout a JOIN dim_tiendas t USING (store_id)
            WHERE a.year_week BETWEEN $ini AND $corte AND a.rev_ac > 0 GROUP BY ALL),
        tot AS (SELECT territory_d, count(*) AS tiendas FROM dim_tiendas GROUP BY 1)
        SELECT coalesce(si.territory_d, so.territory_d) AS territory_d,
               coalesce(si.category, so.category) AS category,
               coalesce(si.clientes_si, 0) / tot.tiendas AS pct_si_terr,
               coalesce(so.tiendas_ac, 0) AS tiendas_ac_terr
        FROM si FULL JOIN so ON si.territory_d = so.territory_d AND si.category = so.category
        JOIN tot ON tot.territory_d = coalesce(si.territory_d, so.territory_d)
        """, {"ini": ini, "corte": corte}).df()


def _pivotear(df, cats):
    if df.empty:
        return pd.DataFrame(columns=cats)
    mix = (df.pivot_table(index="store_id", columns="category", values="v", aggfunc="sum", fill_value=0)
             .reindex(columns=cats, fill_value=0).clip(lower=0))
    total = mix.sum(axis=1)
    mix = mix[total > 0]
    return mix.div(total[total > 0], axis=0)


def mix_semana(con, semana):
    df = con.execute("SELECT store_id, category, rev_tot AS v FROM agg_sellout WHERE year_week = ?",
                     [semana]).df()
    return _pivotear(df, categorias(con))


def mix_ponderado(con, corte, vida_media):
    df = con.execute("""
        SELECT store_id, category,
               sum(rev_tot * pow(0.5, datediff('day', year_week, $corte) / 7 / $vm)) AS v
        FROM agg_sellout WHERE year_week <= $corte GROUP BY ALL
        """, {"corte": corte, "vm": vida_media}).df()
    return _pivotear(df, categorias(con))
