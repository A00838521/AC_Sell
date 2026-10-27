"""Evaluación de las recomendaciones.

Una adopción es una tienda x categoría donde Arca empieza a vender después de 13 semanas sin
venta (con la tienda reportando). Medimos cuántas adopciones estaban en el top 3 de huecos que
recomendaba el sistema y lo comparamos contra otras formas de recomendar.

medir_aciertos se corre con cada semana nueva (antes de reentrenar).
backtest se corre una vez al inicializar: modelos con datos hasta el corte y adopciones de las
13 semanas siguientes, leídas directo de los parquet originales.
"""
import json
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans

from . import config, db, features, simulador


def candidatos(opps):
    return opps[(opps["sem_ac"] == 0) & (opps["semanas_v"] >= config.MIN_SEMANAS)].copy()


def popularidad(opps):
    con_evidencia = opps[opps["semanas_v"] >= config.MIN_SEMANAS]
    return con_evidencia.assign(v=con_evidencia["sem_ac"] > 0).groupby("category")["v"].mean()


def top_n(cand, columnas, n=config.TOP_N):
    orden = cand.sort_values(columnas, ascending=False)
    return orden.groupby("store_id").head(n)[["store_id", "category"]].assign(recomendado=True)


def recomendaciones_modelo(cand):
    return top_n(cand, ["accionable", "prioridad"])


def recomendaciones_popular(cand, pop):
    return top_n(cand.assign(score=cand["category"].map(pop)), ["score"])


def adopciones_semana(con, semana):
    return con.execute("""
        WITH previas AS (
            SELECT store_id, count(DISTINCT year_week) AS n FROM agg_sellout
            WHERE year_week BETWEEN $ini AND $fin GROUP BY 1),
        ac_previo AS (
            SELECT DISTINCT store_id, category FROM agg_sellout
            WHERE year_week BETWEEN $ini AND $fin AND rev_ac > 0)
        SELECT a.store_id, a.category, a.rev_ac FROM agg_sellout a JOIN previas p USING (store_id)
        WHERE a.year_week = $semana AND a.rev_ac > 0 AND p.n >= $minimo
          AND NOT EXISTS (SELECT 1 FROM ac_previo x WHERE x.store_id = a.store_id AND x.category = a.category)
        """, {"semana": semana, "ini": semana - timedelta(weeks=config.VENTANA),
              "fin": semana - timedelta(weeks=1), "minimo": config.MIN_SEMANAS}).df()


def medir_aciertos(con, semanas):
    opps = con.execute("SELECT * FROM oportunidades").df()
    version = int(opps["version_modelo"].iloc[0]) if len(opps) else None
    cand = candidatos(opps)
    modelo = recomendaciones_modelo(cand)
    popular = recomendaciones_popular(cand, popularidad(opps))
    llaves = cand[["store_id", "category"]]
    for s in semanas:
        adop = adopciones_semana(con, s).merge(llaves, on=["store_id", "category"])
        aciertos_m = len(adop.merge(modelo, on=["store_id", "category"]))
        aciertos_p = len(adop.merge(popular, on=["store_id", "category"]))
        con.execute("DELETE FROM metricas_semana WHERE year_week = ?", [s])
        con.execute("INSERT INTO metricas_semana VALUES (?, ?, ?, ?, ?)",
                    [s, len(adop), aciertos_m, aciertos_p, version])


def _futuro(corte, semanas):
    fin = corte + timedelta(weeks=semanas)
    fuente = config.FUENTE / "sellout_semanal.parquet"
    con = db.conectar(":memory:")
    df = con.execute(f"""
        WITH f AS (
            SELECT store_id, category, year_week,
                   coalesce(sum(total_revenue) FILTER (WHERE is_ac), 0) AS rev_ac
            FROM read_parquet('{fuente}') WHERE year_week > $corte AND year_week <= $fin GROUP BY ALL),
        obs AS (SELECT DISTINCT store_id, year_week FROM f),
        par AS (
            SELECT store_id, category, count(*) FILTER (WHERE rev_ac > 0) AS sem_ac_fut,
                   sum(rev_ac) AS rev_ac_fut, min(year_week) FILTER (WHERE rev_ac > 0) AS primera
            FROM f GROUP BY ALL)
        SELECT p.store_id, p.category, p.sem_ac_fut, p.rev_ac_fut,
               p.rev_ac_fut / nullif(count(o.year_week), 0) AS post_sem
        FROM par p LEFT JOIN obs o ON o.store_id = p.store_id AND o.year_week >= p.primera
        GROUP BY p.store_id, p.category, p.sem_ac_fut, p.rev_ac_fut""", {"corte": corte, "fin": fin}).df()
    con.close()
    return df


def _ranking(cand, score, top_global):
    from sklearn.metrics import roc_auc_score
    c = cand.assign(score=score.fillna(0)).sort_values("score", ascending=False)
    adopto = c["adopto"]
    top = c.head(top_global)
    total_valor = c.loc[adopto, "rev_ac_fut"].sum()
    primero = c.groupby("store_id").head(1)
    return {"auc": float(roc_auc_score(adopto, c["score"])) if adopto.nunique() > 1 else 0.5,
            "precision_top": float(top["adopto"].mean()),
            "valor_top": float(top.loc[top["adopto"], "rev_ac_fut"].sum() / total_valor) if total_valor else 0.0,
            "recall_1": float(primero["adopto"].sum() / max(adopto.sum(), 1))}


def backtest(con, corte, semanas=config.VENTANA, top_global=1000):
    opps = con.execute("SELECT * FROM oportunidades").df()
    tiendas = con.execute("SELECT store_id, tamano_ord FROM perfil_tienda").df()
    tasas = simulador.resumen_tasas(con.execute("SELECT * FROM tasas_captura").df())
    cand = candidatos(opps)
    cand = (cand.merge(_futuro(corte, semanas), on=["store_id", "category"], how="left")
                .fillna({"sem_ac_fut": 0, "rev_ac_fut": 0}))
    cand["adopto"] = cand["sem_ac_fut"] >= 2

    con_evidencia = opps[opps["semanas_v"] >= config.MIN_SEMANAS].assign(v=lambda d: d["sem_ac"] > 0)
    mix = features.mix_ponderado(con, corte, db.parametro(con, "vida_media"))
    X = np.hstack([np.sqrt(mix.values),
                   tiendas.set_index("store_id").reindex(mix.index)[["tamano_ord"]].fillna(2).values / 4])
    cluster = pd.Series(KMeans(config.K_ARQUETIPOS, n_init=10, random_state=0).fit_predict(X), index=mix.index)
    con_evidencia["cluster"] = con_evidencia["store_id"].map(cluster)
    cand["cluster"] = cand["store_id"].map(cluster)
    pct_cluster = con_evidencia.groupby(["cluster", "category"])["v"].mean().rename("score_kmeans")
    pct_pares = con_evidencia.groupby(["channel", "size", "zone_d", "category"])["v"].mean().rename("score_pares")
    cand = (cand.merge(pct_cluster.reset_index(), on=["cluster", "category"], how="left")
                .merge(pct_pares.reset_index(), on=["channel", "size", "zone_d", "category"], how="left"))

    metodos = {
        "Modelo (prioridad)": cand["prioridad"],
        "Solo gemelas": cand["pct_gem_ac"],
        "Clusters KMeans": cand["score_kmeans"],
        "Pares canal x tamaño x zona": cand["score_pares"],
        "Más vendido global": cand["category"].map(popularidad(opps)),
    }
    resultados = [{"metodo": m, **_ranking(cand, s, top_global)} for m, s in metodos.items()]
    por_tipo = (cand.groupby("tipo")["adopto"].agg(["mean", "sum", "size"]).reset_index()
                    .rename(columns={"mean": "tasa_adopcion", "sum": "adopciones", "size": "huecos"}))

    sim = cand[cand["adopto"] & cand["accionable"]].copy()
    sim["bajo"] = sim["brecha"] * tasas.get("Conservador", 0)
    sim["medio"] = sim["brecha"] * tasas.get("Medio", 0)
    sim["alto"] = sim["brecha"] * tasas.get("Optimista", 0)
    hay = len(sim) > 0

    salida = {
        "corte": str(corte), "semanas_evaluadas": semanas, "top_global": top_global,
        "generado": datetime.now().isoformat(timespec="seconds"),
        "tiendas_evaluadas": int(cand["store_id"].nunique()), "huecos_candidatos": int(len(cand)),
        "adopciones": int(cand["adopto"].sum()), "metodos": resultados,
        "por_tipo": por_tipo.to_dict(orient="records"),
        "simulador": {
            "pares": int(len(sim)),
            "dentro_rango": float(sim["post_sem"].between(sim["bajo"], sim["alto"]).mean()) if hay else 0.0,
            "debajo": float((sim["post_sem"] < sim["bajo"]).mean()) if hay else 0.0,
            "encima": float((sim["post_sem"] > sim["alto"]).mean()) if hay else 0.0,
            "real_semanal": float(sim["post_sem"].sum()), "estimado_medio": float(sim["medio"].sum()),
            "estimado_bajo": float(sim["bajo"].sum()), "estimado_alto": float(sim["alto"].sum())},
    }
    config.BACKTEST.write_text(json.dumps(salida, ensure_ascii=False, indent=2))
    return salida
