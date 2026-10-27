"""Carga semanal de sell-out y sell-in.

Cada archivo se valida, se limpia con las mismas reglas de la Entrega 1 (sin duplicados,
year_week a fecha, ALCHOLICAS corregido), se guarda como un parquet por semana en data/lago
y se recalculan los agregados tienda x categoría x semana solo de esas semanas.
"""
from datetime import date, datetime, timedelta

from . import config

COLUMNAS = {
    "sellout": {"store_id": "VARCHAR", "ac_id": "VARCHAR", "sku_id": "VARCHAR", "year_week": "DATE",
                "family": "VARCHAR", "category": "VARCHAR", "company": "VARCHAR", "brand": "VARCHAR",
                "is_ac": "BOOLEAN", "total_volume": "DOUBLE", "total_revenue": "DOUBLE",
                "num_tickets": "BIGINT", "avg_unit_price": "DOUBLE"},
    "sellin": {"customer_id": "VARCHAR", "sku_id": "VARCHAR", "year_week": "DATE", "brand": "VARCHAR",
               "category": "VARCHAR", "total_uni_boxes": "DOUBLE", "total_phy_boxes": "DOUBLE",
               "total_bottles": "DOUBLE", "total_net_revenue": "DOUBLE", "total_gross_income": "DOUBLE",
               "total_promo_amount": "DOUBLE"},
}
TABLA_AGG = {"sellout": "agg_sellout", "sellin": "agg_sellin"}


def _origen(ruta):
    ruta = str(ruta)
    if ruta.endswith(".parquet"):
        return f"read_parquet('{ruta}')"
    return f"read_csv('{ruta}', all_varchar=true, header=true)"


def _expresion(col, tipo_sql):
    if col == "year_week":
        return "TRY_CAST(left(CAST(year_week AS VARCHAR), 10) AS DATE) AS year_week"
    if col == "family":
        return "replace(CAST(family AS VARCHAR), 'ALCHOLICAS', 'ALCOHOLICAS') AS family"
    if tipo_sql == "VARCHAR":
        return f"CAST({col} AS VARCHAR) AS {col}"
    return f"TRY_CAST({col} AS {tipo_sql}) AS {col}"


def consulta_limpia(ruta, tipo, semana=None, hasta=None):
    cols = ", ".join(_expresion(c, t) for c, t in COLUMNAS[tipo].items())
    filtro = "year_week IS NOT NULL"
    if semana is not None:
        filtro += f" AND year_week = DATE '{semana}'"
    if hasta is not None:
        filtro += f" AND year_week <= DATE '{hasta}'"
    return f"SELECT DISTINCT * FROM (SELECT {cols} FROM {_origen(ruta)}) WHERE {filtro}"


def cargar_dimensiones(con):
    for tabla, archivo in [("dim_tiendas", "dim_tiendas"), ("dim_prod_sellout", "dim_productos_sellout"),
                           ("dim_prod_sellin", "dim_productos_sellin")]:
        con.execute(f"CREATE OR REPLACE TABLE {tabla} AS SELECT DISTINCT * FROM "
                    f"read_parquet('{config.FUENTE / (archivo + '.parquet')}')")
    con.execute("""CREATE OR REPLACE TABLE dim_tiendas AS
        SELECT * REPLACE (coalesce(zone_d, 'S/A') AS zone_d, coalesce(territory_d, 'S/A') AS territory_d)
        FROM dim_tiendas""")
    con.execute("""CREATE OR REPLACE TABLE categorias AS
        SELECT DISTINCT category FROM dim_prod_sellout WHERE category IS NOT NULL ORDER BY 1""")


def validar_archivo(con, ruta, tipo):
    errores, avisos = [], []
    columnas = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {_origen(ruta)}").fetchall()]
    faltan = [c for c in COLUMNAS[tipo] if c not in columnas]
    if faltan:
        errores.append("Faltan columnas: " + ", ".join(faltan))
        return {"ok": False, "errores": errores, "avisos": avisos, "filas": 0, "duplicados": 0,
                "semanas": [], "reemplaza": []}

    con.execute(f"CREATE OR REPLACE TEMP TABLE _validar AS {consulta_limpia(ruta, tipo)}")
    filas = con.execute(f"SELECT count(*) FROM {_origen(ruta)}").fetchone()[0]
    limpias = con.execute("SELECT count(*) FROM _validar").fetchone()[0]
    sin_fecha = con.execute(f"SELECT count(*) FROM (SELECT {_expresion('year_week', 'DATE')} "
                            f"FROM {_origen(ruta)}) WHERE year_week IS NULL").fetchone()[0]
    semanas = [r[0] for r in con.execute("SELECT DISTINCT year_week FROM _validar ORDER BY 1").fetchall()]
    ya = {r[0] for r in con.execute(f"SELECT DISTINCT year_week FROM {TABLA_AGG[tipo]}").fetchall()}

    if limpias == 0:
        errores.append("El archivo no tiene filas con una semana válida.")
    if sin_fecha:
        avisos.append(f"{sin_fecha:,} filas con year_week inválido se descartan.")
    if any(s.weekday() != 0 for s in semanas):
        avisos.append("Hay semanas que no empiezan en lunes.")

    if tipo == "sellout":
        desconocidas = con.execute("""SELECT count(DISTINCT store_id) FROM _validar
            WHERE store_id NOT IN (SELECT store_id FROM dim_tiendas)""").fetchone()[0]
        skus = con.execute("""SELECT count(DISTINCT sku_id) FROM _validar
            WHERE sku_id NOT IN (SELECT sku_id FROM dim_prod_sellout)""").fetchone()[0]
        negativos = con.execute("SELECT count(*) FROM _validar WHERE total_revenue < 0").fetchone()[0]
        etiqueta = "tiendas"
    else:
        desconocidas = con.execute("""SELECT count(DISTINCT customer_id) FROM _validar
            WHERE customer_id NOT IN (SELECT ac_id FROM dim_tiendas)""").fetchone()[0]
        skus = con.execute("""SELECT count(DISTINCT sku_id) FROM _validar
            WHERE sku_id NOT IN (SELECT sku_id FROM dim_prod_sellin)""").fetchone()[0]
        negativos = con.execute("SELECT count(*) FROM _validar WHERE total_net_revenue < 0").fetchone()[0]
        etiqueta = "clientes"
    if desconocidas:
        avisos.append(f"{desconocidas:,} {etiqueta} no están en el catálogo de tiendas.")
    if skus:
        avisos.append(f"{skus:,} SKU no están en el catálogo de productos.")
    if negativos:
        avisos.append(f"{negativos:,} filas con venta negativa (devoluciones), se conservan.")
    con.execute("DROP TABLE IF EXISTS _validar")

    return {"ok": not errores, "errores": errores, "avisos": avisos, "filas": filas,
            "duplicados": filas - limpias - sin_fecha, "semanas": semanas,
            "reemplaza": [s for s in semanas if s in ya]}


def cargar_archivo(con, ruta, tipo, nombre=None, hasta=None, duplicados=0):
    filtro = "" if hasta is None else f" AND year_week <= DATE '{hasta}'"
    semanas = [r[0] for r in con.execute(
        f"SELECT DISTINCT year_week FROM (SELECT {_expresion('year_week', 'DATE')} FROM {_origen(ruta)}) "
        f"WHERE year_week IS NOT NULL{filtro} ORDER BY 1").fetchall()]
    carpeta = config.LAGO / tipo
    carpeta.mkdir(parents=True, exist_ok=True)
    filas = 0
    for s in semanas:
        destino = carpeta / f"{s}.parquet"
        con.execute(f"COPY ({consulta_limpia(ruta, tipo, semana=s)}) TO '{destino}' (FORMAT PARQUET)")
        filas += con.execute(f"SELECT count(*) FROM read_parquet('{destino}')").fetchone()[0]
    actualizar_agregados(con, tipo, semanas)
    siguiente = con.execute("SELECT coalesce(max(id), 0) + 1 FROM cargas").fetchone()[0]
    rango = f"{semanas[0]} a {semanas[-1]}" if len(semanas) > 1 else str(semanas[0])
    con.execute("INSERT INTO cargas VALUES (?, ?, ?, ?, ?, ?, ?)",
                [siguiente, tipo, nombre or str(ruta), rango, filas, duplicados, datetime.now()])
    return semanas


def actualizar_agregados(con, tipo, semanas):
    if not semanas:
        return
    archivos = "[" + ", ".join(f"'{config.LAGO / tipo / f'{s}.parquet'}'" for s in semanas) + "]"
    fechas = ", ".join(f"DATE '{s}'" for s in semanas)
    con.execute(f"DELETE FROM {TABLA_AGG[tipo]} WHERE year_week IN ({fechas})")
    if tipo == "sellout":
        con.execute(f"""INSERT INTO agg_sellout
            SELECT store_id, category, year_week, sum(total_revenue),
                   coalesce(sum(total_revenue) FILTER (WHERE is_ac), 0),
                   count(DISTINCT sku_id) FILTER (WHERE is_ac)
            FROM read_parquet({archivos}) GROUP BY ALL""")
    else:
        con.execute(f"""INSERT INTO agg_sellin
            SELECT s.customer_id, d.category, s.year_week, sum(s.total_net_revenue),
                   sum(s.total_promo_amount), count(DISTINCT s.sku_id)
            FROM read_parquet({archivos}) s JOIN dim_prod_sellout d USING (sku_id) GROUP BY ALL""")


def archivos_lago(tipo, desde, hasta):
    carpeta = config.LAGO / tipo
    salida = []
    s = desde
    while s <= hasta:
        archivo = carpeta / f"{s}.parquet"
        if archivo.exists():
            salida.append(str(archivo))
        s += timedelta(days=7)
    return salida


def semanas_cargadas(con, tipo="sellout"):
    return [r[0] for r in con.execute(
        f"SELECT DISTINCT year_week FROM {TABLA_AGG[tipo]} ORDER BY 1").fetchall()]


def ultima_semana(con):
    fila = con.execute("SELECT max(year_week) FROM agg_sellout").fetchone()
    return fila[0] if fila and fila[0] else None


