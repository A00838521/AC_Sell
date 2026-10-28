"""Flujo completo: inicialización con la historia y procesamiento de cada semana nueva."""
import shutil
from datetime import date, datetime

from . import config, db, evaluacion, features, ingesta, oportunidades, perfiles, registro, simulador


def inicializar(corte=config.CORTE_INICIAL, progreso=print):
    for ruta in [config.BD, config.BD.with_suffix(".duckdb.wal")]:
        ruta.unlink(missing_ok=True)
    shutil.rmtree(config.LAGO, ignore_errors=True)
    shutil.rmtree(config.MODELOS, ignore_errors=True)
    config.DATOS.mkdir(parents=True, exist_ok=True)

    con = db.conectar()
    db.crear_esquema(con)
    progreso("Cargando catálogos")
    ingesta.cargar_dimensiones(con)
    progreso(f"Cargando sell-out hasta {corte}")
    ingesta.cargar_archivo(con, config.FUENTE / "sellout_semanal.parquet", "sellout", "historia inicial", hasta=corte)
    progreso(f"Cargando sell-in hasta {corte}")
    ingesta.cargar_archivo(con, config.FUENTE / "sellin_semanal.parquet", "sellin", "historia inicial", hasta=corte)
    procesar(con, progreso)
    return con


def procesar(con, progreso=print, forzar=False):
    corte = ingesta.ultima_semana(con)
    vida_media = db.parametro(con, "vida_media")
    alfa = db.parametro(con, "alfa_perfil")
    ultimo = db.leer_estado(con, "ultimo_corte")
    ultimo = date.fromisoformat(ultimo) if ultimo else None
    nuevas = [s for s in ingesta.semanas_cargadas(con) if ultimo is None or s > ultimo]
    if not nuevas and not forzar:
        progreso("No hay semanas nuevas de sell-out para procesar")
        return None

    if ultimo is not None and nuevas and db.existe_tabla(con, "oportunidades"):
        progreso("Midiendo aciertos de las recomendaciones anteriores")
        evaluacion.medir_aciertos(con, nuevas)

    version_nmf, nmf = registro.activo(con, "arquetipos")
    ajuste = db.leer_estado(con, "ajuste_arquetipos")
    if nmf is None or (corte - date.fromisoformat(ajuste)).days >= 7 * config.REAJUSTE_ARQUETIPOS:
        progreso("Ajustando arquetipos de tienda")
        mix = features.mix_ponderado(con, corte, vida_media)
        nmf = perfiles.ajustar_arquetipos(mix, previo=nmf)
        version_nmf = registro.registrar(con, "arquetipos", nmf, corte, "error_reconstruccion",
                                         float(nmf.reconstruction_err_), None, True, len(mix))
        db.guardar_estado(con, "ajuste_arquetipos", corte)
        db.reemplazar_tabla(con, "arquetipos", perfiles.tabla_arquetipos(nmf, version_nmf))
    progreso("Actualizando perfiles con memoria")
    perfiles.actualizar_historial(con, nmf, nuevas, alfa)

    progreso("Calculando features y tiendas gemelas")
    df, base, perfil, gemelas = oportunidades.armar_dataset(con, corte)
    tienda = (perfiles.etiquetar_relacion(base, gemelas)
              .merge(perfiles.resumen_perfil(perfil, nmf), on="store_id", how="left")
              .merge(perfil.add_prefix("a").rename_axis("store_id").reset_index(), on="store_id", how="left"))
    tienda["corte"] = corte
    db.reemplazar_tabla(con, "perfil_tienda", tienda)
    db.reemplazar_tabla(con, "gemelas", gemelas)
    con.execute("DELETE FROM relacion_hist WHERE year_week = ?", [corte])
    con.register("_rel", tienda[["store_id", "corte", "relacion", "arquetipo_dom"]])
    con.execute("INSERT INTO relacion_hist SELECT store_id, corte, relacion, arquetipo_dom FROM _rel")
    con.unregister("_rel")

    progreso("Entrenando modelo de potencial (retador)")
    version_campeon, campeon = registro.activo(con, "potencial")
    modelo, val_retador, val_campeon, filas = oportunidades.entrenar_potencial(
        con, corte, vida_media, campeon, actual=df)
    activar = val_campeon is None or val_retador <= val_campeon
    version = registro.registrar(con, "potencial", modelo, corte, "pinball_q75", val_retador, val_campeon,
                                 activar, filas)
    if not activar:
        modelo, version = campeon, version_campeon

    progreso("Calculando oportunidades, SKU sugeridos y tasas de captura")
    opps = oportunidades.calcular_oportunidades(df, modelo)
    opps["version_modelo"] = version
    db.reemplazar_tabla(con, "oportunidades", opps)
    db.reemplazar_tabla(con, "opp_skus", oportunidades.sugerir_skus(con, corte, opps, gemelas))
    db.reemplazar_tabla(con, "tasas_captura", simulador.tasas_captura(con, corte, opps))
    db.reemplazar_tabla(con, "importancias", oportunidades.importancias(modelo))
    guardar_venta_semana(con)
    db.guardar_estado(con, "ultimo_corte", corte)
    db.guardar_estado(con, "procesado_en", datetime.now().isoformat(timespec="seconds"))
    progreso("Publicando la copia de consulta")
    db.publicar(con)
    progreso("Listo")
    return {"corte": corte, "nuevas": nuevas, "version": version, "activado": activar,
            "val_retador": val_retador, "val_campeon": val_campeon}


def guardar_venta_semana(con):
    con.execute("""
        CREATE OR REPLACE TABLE venta_semana AS
        WITH c AS (SELECT DISTINCT category, true AS de_arca FROM oportunidades)
        SELECT s.store_id, s.year_week,
               sum(s.rev_ac) FILTER (WHERE c.de_arca) AS arca,
               sum(s.rev_tot - s.rev_ac) FILTER (WHERE c.de_arca) AS competencia
        FROM agg_sellout s LEFT JOIN c USING (category) GROUP BY ALL""")
