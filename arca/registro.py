"""Registro de modelos: cada versión se guarda en modelos/ y en la tabla model_runs."""
from datetime import datetime

import joblib

from . import config


def siguiente_version(con, tipo):
    return con.execute("SELECT coalesce(max(version), 0) + 1 FROM model_runs WHERE tipo = ?",
                       [tipo]).fetchone()[0]


def registrar(con, tipo, modelo, datos_hasta, metrica, valor_retador, valor_campeon, activo, filas):
    version = siguiente_version(con, tipo)
    config.MODELOS.mkdir(parents=True, exist_ok=True)
    ruta = config.MODELOS / f"{tipo}_v{version}.joblib"
    joblib.dump(modelo, ruta)
    if activo:
        con.execute("UPDATE model_runs SET activo = false WHERE tipo = ?", [tipo])
    con.execute("INSERT INTO model_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [tipo, version, datetime.now(), datos_hasta, metrica, valor_retador, valor_campeon,
                 activo, str(ruta), filas])
    return version


def activo(con, tipo):
    fila = con.execute("SELECT version, ruta FROM model_runs WHERE tipo = ? AND activo", [tipo]).fetchone()
    if not fila:
        return None, None
    return fila[0], joblib.load(fila[1])
