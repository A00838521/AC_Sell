"""Potencial y oportunidades por tienda x categoría.

El potencial es lo que vende de Arca en la categoría una tienda parecida que lo hace bien:
un LightGBM cuantílico (q = 0.75) entrenado con varios cortes pasados (uno cada 4 semanas),
cada uno ponderado por su antigüedad. Las variables no incluyen la venta de Arca de la propia
tienda. Un 20% fijo de tiendas nunca entra al entrenamiento y sirve para comparar el modelo
nuevo (retador) contra el activo (campeón).

La brecha es potencial menos lo real. El tipo de hueco sigue el orden de la cascada, pero
comparando contra las tiendas gemelas en lugar de grupos fijos de canal x tamaño x zona.
"""
from datetime import timedelta

import lightgbm as lgb
import numpy as np
import pandas as pd

from . import config, features, ingesta, perfiles

CATEGORICAS = ["category", "size", "channel", "zone_d"]
NUMERICAS = ["semanas_v", "semanas_obs", "tamano_ord", "log_rev_no_ac", "log_rev_terceros", "sem_terceros",
             "pct_gem_cat", "pct_gem_ac", "log_prom_gem_ac", "pct_si_terr"]
ACCIONABLES = ["Oportunidad · aumento", "Oportunidad · captura", "Oportunidad · expansión"]
ACCIONES = {
    "Oportunidad · aumento": "Impulsar: Arca ya vende, pero por debajo de tiendas parecidas",
    "Oportunidad · captura": "Ofrecer: la tienda vende la categoría con otros proveedores",
    "Oportunidad · expansión": "Introducir: la tienda no vende la categoría y sus gemelas sí venden Arca",
}


def es_validacion(store_ids):
    return pd.Series(store_ids).map(lambda s: int(s[:8], 16) % 5 == 0).values


def armar_dataset(con, corte, perfil=None):
    base = features.tienda_base(con, corte)
    tc = features.tienda_categoria(con, corte)
    if perfil is None:
        perfil = perfiles.perfil_en(con, corte)
    gemelas = perfiles.calcular_gemelas(perfil, base)

    g = gemelas[["store_id", "gemela"]].merge(tc.rename(columns={"store_id": "gemela"}), on="gemela")
    g["vende_cat"] = g["rev_cat"] > 0
    g["vende_ac"] = g["rev_ac"] > 0
    agg = g.groupby(["store_id", "category"]).agg(
        pct_gem_cat=("vende_cat", "mean"), pct_gem_ac=("vende_ac", "mean"), prom_gem_ac=("rev_ac", "mean"))
    p25 = g[g["vende_cat"]].groupby(["store_id", "category"])["rev_cat"].quantile(0.25).rename("p25_gem_cat")

    columnas_base = ["store_id", "ac_id", "channel", "size", "zone_d", "territory_d", "semanas_obs",
                     "tamano_ord", "rev_no_ac_sem"]
    df = (tc.merge(base[columnas_base], on="store_id")
            .merge(agg.reset_index(), on=["store_id", "category"], how="left")
            .merge(p25.reset_index(), on=["store_id", "category"], how="left")
            .merge(features.disponibilidad_territorio(con, corte), on=["territory_d", "category"], how="left")
            .merge(_sellin_propio(con, corte), on=["ac_id", "category"], how="left"))
    df["si_propio"] = df["si_propio"].fillna(0)
    df["pct_si_terr"] = df["pct_si_terr"].fillna(0)
    df["tiendas_ac_terr"] = df["tiendas_ac_terr"].fillna(0)
    df["log_rev_no_ac"] = np.log1p(df["rev_no_ac_sem"].clip(lower=0))
    df["log_rev_terceros"] = np.log1p(df["rev_terceros"])
    df["log_prom_gem_ac"] = np.log1p(df["prom_gem_ac"].fillna(0))
    pesos = perfil.add_prefix("a").reset_index().rename(columns={"index": "store_id"})
    df = df.merge(pesos, on="store_id", how="left")
    df["corte"] = corte
    return df, base, perfil, gemelas


def _sellin_propio(con, corte):
    return con.execute("""
        SELECT ac_id, category, sum(si_rev) / $semanas AS si_propio FROM agg_sellin
        WHERE year_week BETWEEN $ini AND $corte GROUP BY ALL""",
        {"ini": features.inicio_ventana(corte), "corte": corte, "semanas": config.VENTANA}).df()


def variables(df):
    return CATEGORICAS + NUMERICAS + sorted(c for c in df.columns if c[:1] == "a" and c[1:].isdigit())


def _matriz(df, columnas):
    X = df[columnas].copy()
    for c in CATEGORICAS:
        X[c] = X[c].astype("category")
    return X


def pinball(y, pred, q=config.CUANTIL):
    d = y - pred
    return float(np.mean(np.maximum(q * d, (q - 1) * d)))


def entrenar_potencial(con, corte, vida_media, campeon=None, actual=None):
    semanas = ingesta.semanas_cargadas(con)
    primero = semanas[0] + timedelta(weeks=config.VENTANA - 1)
    partes = []
    c = corte
    while c >= primero:
        parte = actual if (c == corte and actual is not None) else armar_dataset(con, c)[0]
        parte = parte[parte["semanas_v"] >= config.MIN_SEMANAS].copy()
        parte["peso"] = features.peso_temporal((corte - c).days / 7, vida_media)
        partes.append(parte)
        c -= timedelta(weeks=config.PASO_CORTES)
    datos = pd.concat(partes, ignore_index=True)

    columnas = variables(datos)
    X = _matriz(datos, columnas)
    y = np.log1p(datos["rev_ac"].clip(lower=0)).values
    valid = es_validacion(datos["store_id"])
    ultimo = (datos["corte"] == corte).values

    modelo = lgb.LGBMRegressor(objective="quantile", alpha=config.CUANTIL, n_estimators=400,
                               learning_rate=0.05, num_leaves=31, min_child_samples=40,
                               subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                               random_state=0, verbose=-1)
    modelo.fit(X[~valid], y[~valid], sample_weight=datos.loc[~valid, "peso"].values)
    modelo.columnas_ = columnas

    prueba = valid & ultimo
    val_retador = pinball(y[prueba], modelo.predict(X[prueba]))
    val_campeon = None
    if campeon is not None and campeon.columnas_ == columnas:
        val_campeon = pinball(y[prueba], campeon.predict(_matriz(datos[prueba], columnas)))
    return modelo, val_retador, val_campeon, int((~valid).sum())


def predecir(modelo, df):
    return np.expm1(modelo.predict(_matriz(df, modelo.columnas_))).clip(min=0)


def clasificar_hueco(df):
    vende_ac = df["sem_ac"] > 0
    condiciones = [
        df["semanas_v"] < config.MIN_SEMANAS,
        vende_ac & (df["brecha"] > 0) & (df["brecha"] >= 0.2 * df["potencial"]),
        vende_ac,
        (df["pct_si_terr"] == 0) & (df["tiendas_ac_terr"] == 0),
        df["pct_gem_cat"].fillna(0) < config.PEER,
        df["pct_gem_ac"].fillna(0) < config.PEER,
        (df["sem_terceros"] > 0) & (df["rev_terceros"] < df["p25_gem_cat"].fillna(0)),
        df["sem_terceros"] > 0,
    ]
    tipos = ["Sin evidencia", "Oportunidad · aumento", "En potencial", "No disponible", "Perfil de tienda",
             "Terreno de la competencia", "Baja demanda", "Oportunidad · captura"]
    return np.select(condiciones, tipos, default="Oportunidad · expansión")


def calcular_oportunidades(df, modelo):
    o = df.copy()
    o["potencial_modelo"] = predecir(modelo, o)
    o["potencial"] = features.encoger(o["potencial_modelo"], o["semanas_obs"], o["prom_gem_ac"].fillna(0))
    o["actual"] = o["rev_ac"]
    o["brecha"] = (o["potencial"] - o["actual"]).clip(lower=0)
    o["tipo"] = clasificar_hueco(o)
    o["accionable"] = o["tipo"].isin(ACCIONABLES) & (o["brecha"] > 0)
    o["accion"] = o["tipo"].map(ACCIONES).fillna("")
    activar = (o["tipo"] == "Oportunidad · expansión") & (o["si_propio"] > 0)
    o.loc[activar, "accion"] = "Activar: Arca ya le factura la categoría, pero no se ve en el sell-out"
    o["confianza"] = o["pct_gem_ac"].fillna(0) * (o["semanas_v"] / config.VENTANA).clip(upper=1)
    o["valor_trimestral"] = o["brecha"] * config.SEMANAS_SIMULACION
    o["prioridad"] = o["valor_trimestral"] * o["confianza"]
    columnas = ["store_id", "category", "corte", "channel", "size", "zone_d", "territory_d", "semanas_v",
                "actual", "rev_terceros", "potencial_modelo", "potencial", "brecha", "tipo", "accionable",
                "accion", "pct_gem_cat", "pct_gem_ac", "confianza", "valor_trimestral", "prioridad",
                "sem_ac", "si_propio"]
    return o[columnas].sort_values("prioridad", ascending=False).reset_index(drop=True)


def importancias(modelo):
    return (pd.DataFrame({"variable": modelo.columnas_, "importancia": modelo.booster_.feature_importance("gain")})
              .assign(importancia=lambda d: d["importancia"] / d["importancia"].sum())
              .sort_values("importancia", ascending=False))


def _lista(rutas):
    return "[" + ", ".join(f"'{r}'" for r in rutas) + "]"


def sugerir_skus(con, corte, opps, gemelas, n=config.TOP_N):
    ini = features.inicio_ventana(corte)
    so = ingesta.archivos_lago("sellout", ini, corte)
    si = ingesta.archivos_lago("sellin", ini, corte)
    objetivo = opps.loc[opps["accionable"], ["store_id", "category"]]
    if objetivo.empty or not so:
        return pd.DataFrame(columns=["store_id", "category", "orden", "sku_id", "etiqueta", "n_gemelas",
                                     "rev_gemelas"])
    territorio_si = (f"""SELECT DISTINCT t.territory_d, s.sku_id FROM read_parquet({_lista(si)}) s
                         JOIN dim_tiendas t ON t.ac_id = s.customer_id WHERE s.total_net_revenue > 0 UNION """
                     if si else "")
    con.register("_opp", objetivo)
    con.register("_gem", gemelas[["store_id", "gemela"]])
    df = con.execute(f"""
        WITH so AS (
            SELECT store_id, sku_id, category, sum(total_revenue) AS rev
            FROM read_parquet({_lista(so)}) WHERE is_ac GROUP BY ALL),
        terr AS (
            {territorio_si}
            SELECT DISTINCT t.territory_d, so.sku_id FROM so JOIN dim_tiendas t USING (store_id)),
        cand AS (
            SELECT o.store_id, o.category, so.sku_id, count(DISTINCT so.store_id) AS n_gemelas,
                   sum(so.rev) / {config.VENTANA} AS rev_gemelas
            FROM _opp o JOIN _gem g USING (store_id)
            JOIN so ON so.store_id = g.gemela AND so.category = o.category
            GROUP BY ALL)
        SELECT c.store_id, c.category,
               row_number() OVER (PARTITION BY c.store_id, c.category
                                  ORDER BY c.n_gemelas DESC, c.rev_gemelas DESC) AS orden,
               c.sku_id,
               coalesce(d.brand, '') || ' · ' ||
               coalesce(pi.segment || ' ' || pi.flavor || ' ' || pi.net_content_ml || ' ml ' || pi.container,
                        d.category) AS etiqueta,
               c.n_gemelas, c.rev_gemelas
        FROM cand c
        JOIN dim_tiendas t USING (store_id)
        LEFT JOIN dim_prod_sellout d USING (sku_id)
        LEFT JOIN dim_prod_sellin pi USING (sku_id)
        WHERE NOT EXISTS (SELECT 1 FROM so p WHERE p.store_id = c.store_id AND p.sku_id = c.sku_id)
          AND EXISTS (SELECT 1 FROM terr WHERE terr.territory_d = t.territory_d AND terr.sku_id = c.sku_id)
        QUALIFY orden <= {n}
        """).df()
    con.unregister("_opp")
    con.unregister("_gem")
    return df
