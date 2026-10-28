import streamlit as st

from arca import config, db, evaluacion, ingesta, pipeline, ui

ui.encabezado("Carga semanal", "Cada semana se suben el sell-out y el sell-in. El sistema valida, guarda la "
                               "semana, mide los aciertos anteriores, actualiza perfiles y reentrena el modelo.")


def mostrar_reporte(nombre, rep):
    with st.container(border=True):
        st.markdown(f"**{nombre}**")
        if rep["ok"]:
            semanas = ", ".join(f"{s:%d/%m/%Y}" for s in rep["semanas"])
            st.success(f"{rep['filas']:,} filas, {rep['duplicados']:,} duplicadas · semanas: {semanas}",
                       icon=":material/check_circle:")
        for e in rep["errores"]:
            st.error(e, icon=":material/error:")
        if rep["reemplaza"]:
            st.warning("Estas semanas ya estaban cargadas y se reemplazan: "
                       + ", ".join(f"{s:%d/%m/%Y}" for s in rep["reemplaza"]), icon=":material/sync:")
        for a in rep["avisos"]:
            st.info(a, icon=":material/info:")


def cargar_y_procesar(archivos, etiqueta):
    con = ui.conexion()
    with st.status(f"Procesando {etiqueta}", expanded=True) as estado:
        for ruta, tipo, nombre, duplicados in archivos:
            st.write(f"Guardando {tipo}: {nombre}")
            ingesta.cargar_archivo(con, ruta, tipo, nombre, duplicados=duplicados)
        hay_nuevas = ingesta.ultima_semana(con) > ui.corte() if ui.listo() else True
        res = pipeline.procesar(con, progreso=st.write, forzar=not hay_nuevas)
        estado.update(label=f"{etiqueta}: listo", state="complete", expanded=False)
    st.cache_data.clear()
    return res


def mostrar_resultado(res):
    if not res:
        return
    if res["val_campeon"] is None:
        texto = f"Se activó el modelo v{res['version']} (pinball {res['val_retador']:.4f})."
    elif res["activado"]:
        texto = (f"El retador v{res['version']} mejoró al campeón ({res['val_retador']:.4f} contra "
                 f"{res['val_campeon']:.4f}) y quedó activo.")
    else:
        texto = (f"El retador no mejoró al campeón ({res['val_retador']:.4f} contra {res['val_campeon']:.4f}); "
                 f"se mantiene el modelo v{res['version']}.")
    st.success(f"Datos procesados hasta {res['corte']:%d/%m/%Y}. {texto}", icon=":material/task_alt:")



def reiniciar():
    with st.expander("Reiniciar demo" if ui.listo() else "Crear la base", icon=":material/restart_alt:",
                     expanded=not ui.listo()):
        st.write(f"Carga la historia hasta el {config.CORTE_INICIAL:%d/%m/%Y} (semana 40) desde "
                 f"{config.FUENTE}, entrena los modelos y corre el backtest. Tarda un par de minutos.")
        confirmo = st.checkbox("Entiendo que se borran las semanas cargadas y las versiones de modelos")
        if st.button("Reiniciar", disabled=not confirmo, icon=":material/restart_alt:"):
            ui.conexion().close()
            ui.conexion.clear()
            with st.status("Reiniciando", expanded=True) as estado:
                con = pipeline.inicializar(config.CORTE_INICIAL, st.write)
                st.write("Backtest contra las 13 semanas siguientes")
                evaluacion.backtest(con, config.CORTE_INICIAL)
                db.publicar(con)
                con.close()
                estado.update(label="Base reiniciada", state="complete", expanded=False)
            st.cache_data.clear()
            st.rerun()


def historial():
    st.subheader("Historial de cargas", anchor=False)
    st.dataframe(ui.consulta("SELECT * FROM cargas ORDER BY id DESC"), hide_index=True, width="stretch",
                 column_config={"id": None, "tipo": "Tipo", "archivo": "Archivo", "semanas": "Semanas",
                                "filas": st.column_config.NumberColumn("Filas", format="localized"),
                                "duplicados": st.column_config.NumberColumn("Duplicados", format="localized"),
                                "cargado_en": st.column_config.DatetimeColumn("Cargado", format="DD/MM/YYYY HH:mm")})


if ui.solo_consulta():
    st.info("Esta copia del tablero es de solo consulta: muestra los resultados publicados en "
            f"publicado/tablero.duckdb con datos hasta el {ui.corte():%d/%m/%Y}. Para cargar semanas hace falta "
            "la carpeta parquet/limpio del reto junto a esta carpeta.", icon=":material/visibility:")
    if config.FUENTE.exists():
        reiniciar()
    historial()
    st.stop()

if ui.listo():
    con = ui.cursor()
    so = ingesta.semanas_cargadas(con, "sellout")
    si = ingesta.semanas_cargadas(con, "sellin")
    c = st.columns(3)
    c[0].metric("Semanas de sell-out", len(so), border=True, help=f"{so[0]:%d/%m/%Y} a {so[-1]:%d/%m/%Y}")
    c[1].metric("Semanas de sell-in", len(si), border=True, help=f"{si[0]:%d/%m/%Y} a {si[-1]:%d/%m/%Y}" if si else None)
    c[2].metric("Procesado hasta", f"{ui.corte():%d/%m/%Y}", border=True,
                help=f"Último proceso: {db.leer_estado(con, 'procesado_en', '—')}")

    demo = sorted(p.name for p in config.DEMO.iterdir() if p.is_dir()) if config.DEMO.exists() else []
    cargadas = {str(s) for s in so}
    pendientes = [s for s in demo if s not in cargadas]

    st.subheader("Demo: subir la siguiente semana", anchor=False)
    if pendientes:
        st.caption(f"Quedan {len(pendientes)} semanas de la demo (de {pendientes[0]} a {pendientes[-1]}). "
                   "Cada una son los archivos de sell-out y sell-in de esa semana, igual que los mandaría Arca.")
        izq, der = st.columns([1, 3])
        cuantas = izq.number_input("Semanas a cargar", 1, len(pendientes), 1)
        if der.button(f"Cargar y procesar desde {pendientes[0]}", type="primary", icon=":material/play_arrow:"):
            for semana in pendientes[:cuantas]:
                carpeta = config.DEMO / semana
                archivos = []
                for tipo in ["sellout", "sellin"]:
                    ruta = carpeta / f"{tipo}_{semana}.csv.gz"
                    if ruta.exists():
                        rep = ingesta.validar_archivo(ui.conexion(), ruta, tipo)
                        if rep["ok"]:
                            archivos.append((ruta, tipo, ruta.name, rep["duplicados"]))
                res = cargar_y_procesar(archivos, f"semana {semana}")
                mostrar_resultado(res)
    else:
        st.caption("Ya se cargaron todas las semanas de la demo.")

st.subheader("Subir archivos", anchor=False)
st.caption("CSV, CSV.GZ o Parquet con las mismas columnas que los archivos reto_sellout_semanal_mx y "
           "reto_sellin_semanal_mx.")
izq, der = st.columns(2)
subidos = {"sellout": izq.file_uploader("Sell-out semanal", type=["csv", "gz", "parquet"], key="up_sellout"),
           "sellin": der.file_uploader("Sell-in semanal", type=["csv", "gz", "parquet"], key="up_sellin")}
listos = []
if ui.listo():
    for tipo, archivo in subidos.items():
        if archivo is None:
            continue
        config.SUBIDAS.mkdir(parents=True, exist_ok=True)
        ruta = config.SUBIDAS / archivo.name
        clave = f"rep_{tipo}_{archivo.file_id}"
        if clave not in st.session_state:
            ruta.write_bytes(archivo.getbuffer())
            st.session_state[clave] = ingesta.validar_archivo(ui.conexion(), ruta, tipo)
        rep = st.session_state[clave]
        mostrar_reporte(f"{'Sell-out' if tipo == 'sellout' else 'Sell-in'} · {archivo.name}", rep)
        listos.append((ruta, tipo, archivo.name, rep["duplicados"], rep["ok"]))
    if listos:
        todo_ok = all(ok for *_, ok in listos)
        if st.button("Cargar y procesar", type="primary", disabled=not todo_ok, icon=":material/upload:"):
            res = cargar_y_procesar([x[:4] for x in listos], "archivos subidos")
            mostrar_resultado(res)
elif any(subidos.values()):
    st.info("Primero crea la base.")

if ui.listo():
    st.subheader("Memoria del modelo", anchor=False)
    st.caption("Cada semana pasada pesa 0.5^(semanas atrás / vida media) al entrenar, y el perfil de cada tienda "
               "se actualiza como alfa x perfil de la semana + (1 - alfa) x perfil anterior.")
    con = ui.cursor()
    izq, der, boton = st.columns([2, 2, 1])
    vida = izq.slider("Vida media (semanas)", 4, 52, int(db.parametro(con, "vida_media")))
    alfa = der.slider("Alfa del perfil", 0.05, 0.9, float(db.parametro(con, "alfa_perfil")), 0.05)
    boton.write("")
    if boton.button("Guardar y reentrenar", icon=":material/save:"):
        db.guardar_parametro(ui.conexion(), "vida_media", vida)
        db.guardar_parametro(ui.conexion(), "alfa_perfil", alfa)
        mostrar_resultado(cargar_y_procesar([], "reentrenamiento"))

    historial()

reiniciar()
