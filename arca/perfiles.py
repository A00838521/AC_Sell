"""Perfiles de tienda en dos ejes.

Qué vende: NMF sobre la raíz de la mezcla de venta por categoría (todas las marcas). Cada tienda
queda como una mezcla de arquetipos y esa mezcla se actualiza cada semana con memoria
(perfil_t = alfa * perfil_semana + (1 - alfa) * perfil_t-1).

Relación con Arca: reglas sobre participación de Arca, tendencia y evidencia.
"""
import warnings
from datetime import timedelta

import numpy as np
import pandas as pd
from sklearn.decomposition import NMF
from sklearn.exceptions import ConvergenceWarning
from sklearn.neighbors import NearestNeighbors

from . import config, features

warnings.filterwarnings("ignore", category=ConvergenceWarning)

RELACIONES = ["Leal", "Mixta", "Dominio de competencia", "En crecimiento", "En riesgo", "Poca evidencia"]


def asignar(modelo, mix):
    W = modelo.transform(np.sqrt(mix[modelo.categorias_].values))
    suma = W.sum(axis=1, keepdims=True)
    W = np.divide(W, suma, out=np.full_like(W, 1 / W.shape[1]), where=suma > 0)
    return pd.DataFrame(W, index=mix.index, columns=range(W.shape[1]))


def ajustar_arquetipos(mix, k=config.K_ARQUETIPOS, previo=None):
    X = np.sqrt(mix.values)
    if previo is None:
        modelo = NMF(k, init="nndsvda", max_iter=1000, random_state=0)
        modelo.fit(X)
    else:
        W0 = previo.transform(np.sqrt(mix[previo.categorias_].values))
        modelo = NMF(k, init="custom", max_iter=1000, random_state=0)
        modelo.fit_transform(X, W=np.ascontiguousarray(W0), H=previo.components_.copy())
    modelo.categorias_ = list(mix.columns)
    _nombrar(modelo, mix)
    return modelo


def _nombrar(modelo, mix):
    W = asignar(modelo, mix)
    dominante = W.values.argmax(axis=1)
    media = mix.mean()
    nombres, descripciones = [], []
    for k in range(W.shape[1]):
        grupo = mix[dominante == k]
        perfil = grupo.mean() if len(grupo) else pd.Series(modelo.components_[k], index=mix.columns) ** 2
        dif = (perfil - media).sort_values(ascending=False)
        top = [dif.index[0]]
        for c in dif.index[1:]:
            if c.split()[0] != top[0].split()[0]:
                top.append(c)
                break
        nombre = f"{top[0].capitalize()} / {top[1].lower()}"
        while nombre in nombres:
            nombre += " (2)"
        nombres.append(nombre)
        descripciones.append(", ".join(f"{c.capitalize()} {perfil[c]:.0%}" for c in dif.index[:4]))
    modelo.nombres_ = nombres
    modelo.descripciones_ = descripciones


def tabla_arquetipos(modelo, version):
    return pd.DataFrame({"arquetipo": range(len(modelo.nombres_)), "nombre": modelo.nombres_,
                         "descripcion": modelo.descripciones_, "version": version})


def perfil_en(con, semana):
    df = con.execute("""
        SELECT store_id, arquetipo, peso FROM perfil_hist
        WHERE year_week = (SELECT max(year_week) FROM perfil_hist WHERE year_week <= ?)""", [semana]).df()
    if df.empty:
        return pd.DataFrame()
    return df.pivot(index="store_id", columns="arquetipo", values="peso")


def actualizar_historial(con, modelo, semanas, alfa):
    if not semanas:
        return
    previo = perfil_en(con, semanas[0] - timedelta(weeks=1))
    for s in semanas:
        mix = features.mix_semana(con, s)
        nuevo = previo.copy()
        if not mix.empty:
            W = asignar(modelo, mix)
            if previo.empty:
                nuevo = W
            else:
                comunes = W.index.intersection(previo.index)
                nuevo.loc[comunes] = alfa * W.loc[comunes] + (1 - alfa) * previo.loc[comunes]
                nuevo = pd.concat([nuevo, W.loc[W.index.difference(previo.index)]])
        largo = nuevo.rename_axis("store_id").reset_index().melt(
            id_vars="store_id", var_name="arquetipo", value_name="peso")
        largo["arquetipo"] = largo["arquetipo"].astype(int)
        largo["year_week"] = s
        con.execute("DELETE FROM perfil_hist WHERE year_week = ?", [s])
        con.register("_largo", largo[["store_id", "year_week", "arquetipo", "peso"]])
        con.execute("INSERT INTO perfil_hist SELECT * FROM _largo")
        con.unregister("_largo")
        previo = nuevo


def calcular_gemelas(perfil, base, n=config.N_GEMELAS):
    datos = perfil.join(base.set_index("store_id")[["tamano_ord", "rev_sem", "semanas_v"]], how="inner")
    log_rev = np.log1p(datos["rev_sem"].clip(lower=0))
    z = (log_rev - log_rev.mean()) / (log_rev.std() or 1)
    X = np.hstack([datos[perfil.columns].values,
                   0.3 * datos[["tamano_ord"]].values / 4,
                   0.1 * z.values[:, None]])
    candidatas = (datos["semanas_v"] >= config.MIN_SEMANAS).values
    vecinos = NearestNeighbors(n_neighbors=n + 1).fit(X[candidatas])
    dist, idx = vecinos.kneighbors(X)
    ids_cand = datos.index[candidatas].values
    filas = []
    for i, tienda in enumerate(datos.index):
        orden = 0
        for d, j in zip(dist[i], idx[i]):
            gemela = ids_cand[j]
            if gemela == tienda or orden == n:
                continue
            orden += 1
            filas.append((tienda, gemela, orden, float(d)))
    return pd.DataFrame(filas, columns=["store_id", "gemela", "orden", "distancia"])


def etiquetar_relacion(base, gemelas):
    b = base.copy()
    evidencia = b["semanas_v"] >= config.MIN_SEMANAS
    ref_global = b.loc[evidencia, "share_ac"].median()
    ref = (gemelas.merge(b[["store_id", "share_ac"]].rename(columns={"store_id": "gemela"}), on="gemela")
                  .groupby("store_id")["share_ac"].mean())
    b["share_gemelas"] = b["store_id"].map(ref).fillna(ref_global)
    b["share_ac_aj"] = features.encoger(b["share_ac"].fillna(b["share_gemelas"]), b["semanas_v"],
                                        b["share_gemelas"])
    tend_med = b.loc[evidencia & b["tendencia"].notna(), "tendencia"].median()
    b["tendencia_rel"] = b["tendencia"] / tend_med
    alto, bajo = b.loc[evidencia, "share_ac_aj"].quantile([0.67, 0.33])
    b["relacion"] = np.select(
        [~evidencia, b["tendencia_rel"] < 0.7, b["tendencia_rel"] > 1.4,
         b["share_ac_aj"] >= alto, b["share_ac_aj"] <= bajo],
        ["Poca evidencia", "En riesgo", "En crecimiento", "Leal", "Dominio de competencia"],
        default="Mixta")
    return b


def resumen_perfil(perfil, modelo):
    dom = perfil.values.argmax(axis=1)
    return pd.DataFrame({"store_id": perfil.index, "arquetipo_dom": dom,
                         "peso_dom": perfil.values.max(axis=1),
                         "arquetipo_nombre": [modelo.nombres_[k] for k in dom]})
