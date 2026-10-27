import duckdb

from . import config

ESQUEMA = """
CREATE TABLE IF NOT EXISTS agg_sellout (
    store_id VARCHAR, category VARCHAR, year_week DATE,
    rev_tot DOUBLE, rev_ac DOUBLE, skus_ac INTEGER);
CREATE TABLE IF NOT EXISTS agg_sellin (
    ac_id VARCHAR, category VARCHAR, year_week DATE,
    si_rev DOUBLE, si_promo DOUBLE, si_skus INTEGER);
CREATE TABLE IF NOT EXISTS cargas (
    id INTEGER, tipo VARCHAR, archivo VARCHAR, semanas VARCHAR,
    filas BIGINT, duplicados BIGINT, cargado_en TIMESTAMP);
CREATE TABLE IF NOT EXISTS parametros (clave VARCHAR PRIMARY KEY, valor DOUBLE);
CREATE TABLE IF NOT EXISTS estado (clave VARCHAR PRIMARY KEY, valor VARCHAR);
CREATE TABLE IF NOT EXISTS perfil_hist (
    store_id VARCHAR, year_week DATE, arquetipo INTEGER, peso DOUBLE);
CREATE TABLE IF NOT EXISTS relacion_hist (
    store_id VARCHAR, year_week DATE, relacion VARCHAR, arquetipo_dom INTEGER);
CREATE TABLE IF NOT EXISTS model_runs (
    tipo VARCHAR, version INTEGER, creado TIMESTAMP, datos_hasta DATE,
    metrica VARCHAR, valor_retador DOUBLE, valor_campeon DOUBLE,
    activo BOOLEAN, ruta VARCHAR, filas BIGINT);
CREATE TABLE IF NOT EXISTS metricas_semana (
    year_week DATE, adopciones INTEGER, aciertos_modelo INTEGER,
    aciertos_popular INTEGER, version_modelo INTEGER);
"""


def conectar(ruta=None):
    con = duckdb.connect(str(ruta or config.BD))
    con.execute(f"SET memory_limit='{config.MEMORIA_DUCKDB}'")
    con.execute("SET preserve_insertion_order=false")
    return con


def crear_esquema(con):
    con.execute(ESQUEMA)
    for clave, valor in config.PARAMETROS.items():
        con.execute("INSERT OR IGNORE INTO parametros VALUES (?, ?)", [clave, valor])


def parametro(con, clave):
    fila = con.execute("SELECT valor FROM parametros WHERE clave = ?", [clave]).fetchone()
    return fila[0] if fila else config.PARAMETROS[clave]


def guardar_parametro(con, clave, valor):
    con.execute("INSERT OR REPLACE INTO parametros VALUES (?, ?)", [clave, float(valor)])


def leer_estado(con, clave, defecto=None):
    fila = con.execute("SELECT valor FROM estado WHERE clave = ?", [clave]).fetchone()
    return fila[0] if fila else defecto


def guardar_estado(con, clave, valor):
    con.execute("INSERT OR REPLACE INTO estado VALUES (?, ?)", [clave, str(valor)])


def reemplazar_tabla(con, nombre, df):
    con.register("_df", df)
    con.execute(f"CREATE OR REPLACE TABLE {nombre} AS SELECT * FROM _df")
    con.unregister("_df")


def existe_tabla(con, nombre):
    return con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [nombre]
    ).fetchone()[0] > 0
