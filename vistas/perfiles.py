from datetime import timedelta

import streamlit as st

from arca import perfiles, ui

ui.exigir_datos()
corte = ui.corte()
ui.encabezado("Perfiles de tienda", "Qué vende cada tienda (mezcla de arquetipos) y cómo le va a Arca con ella. "
                                    "Los pesos se actualizan cada semana con memoria.")

tiendas = ui.consulta("SELECT * FROM perfil_tienda WHERE arquetipo_nombre IS NOT NULL")
arquetipos = ui.consulta("SELECT * FROM arquetipos ORDER BY arquetipo")
mascara, _ = ui.filtros_tienda("perf", tiendas, ("zone_d", "territory_d", "size"))
t = tiendas[mascara]

columnas = st.columns(3)
for i, a in arquetipos.iterrows():
    grupo = t[t["arquetipo_dom"] == a["arquetipo"]]
    with columnas[i % 3].container(border=True):
        st.markdown(f"**{a['nombre']}**")
        st.caption(a["descripcion"])
        c1, c2, c3 = st.columns(3)
        c1.metric("Tiendas", f"{len(grupo):,}")
        c2.metric("Arca", ui.pct(grupo["share_ac_aj"].mean()), help="Participación promedio de Arca")
        c3.metric("Peso", ui.pct(grupo["peso_dom"].mean()), help="Qué tanto domina el arquetipo en sus tiendas")

relacion = (t.pivot_table(index="arquetipo_nombre", columns="relacion", values="store_id", aggfunc="count",
                          fill_value=0)
             .reindex(columns=[r for r in perfiles.RELACIONES if r in t["relacion"].unique()]))
ui.grafica(ui.mapa_calor(relacion, f"Tiendas por arquetipo y relación con Arca ({len(t):,} tiendas)", 320,
                         hover="%{y}<br>%{x}: %{z:,} tiendas"))

nombres = ui.nombres_arquetipos()
mezcla = t.groupby("territory_d")[[f"a{k}" for k in nombres]].mean()
mezcla = mezcla.div(mezcla.sum(axis=1), axis=0)
mezcla.columns = [nombres[int(c[1:])].replace(" / ", "<br>") for c in mezcla.columns]
ui.grafica(ui.mapa_calor(mezcla, "Mezcla promedio de arquetipos por territorio", 110 + 26 * len(mezcla),
                         formato=".0%", hover="%{y}<br>%{x}: %{z:.0%}"))

st.subheader("Tiendas que cambiaron", anchor=False)
hace4 = corte - timedelta(weeks=4)
cambios = ui.consulta("""
    WITH ahora AS (SELECT store_id, arg_max(arquetipo, peso) AS dom FROM perfil_hist
                   WHERE year_week = (SELECT max(year_week) FROM perfil_hist) GROUP BY 1),
         antes AS (SELECT store_id, arg_max(arquetipo, peso) AS dom FROM perfil_hist
                   WHERE year_week = (SELECT max(year_week) FROM perfil_hist WHERE year_week <= ?) GROUP BY 1)
    SELECT ahora.store_id, antes.dom AS antes, ahora.dom AS ahora FROM ahora JOIN antes USING (store_id)
    WHERE ahora.dom <> antes.dom""", [hace4])
rel = ui.consulta("""
    WITH r AS (SELECT store_id, year_week, relacion,
                      lag(relacion) OVER (PARTITION BY store_id ORDER BY year_week) AS previa
               FROM relacion_hist)
    SELECT store_id, previa, relacion FROM r
    WHERE year_week = (SELECT max(year_week) FROM relacion_hist) AND previa IS NOT NULL AND previa <> relacion""")
izq, der = st.columns(2)
with izq:
    st.markdown(f"**Arquetipo dominante** (contra el {hace4:%d/%m/%Y})")
    cambios = cambios.merge(t[["store_id", "territory_d"]], on="store_id")
    cambios["antes"] = cambios["antes"].map(nombres)
    cambios["ahora"] = cambios["ahora"].map(nombres)
    st.dataframe(cambios[["store_id", "territory_d", "antes", "ahora"]], hide_index=True, width="stretch",
                 height=300, column_config={"store_id": "Tienda", "territory_d": "Territorio",
                                            "antes": "Antes", "ahora": "Ahora"})
with der:
    st.markdown("**Relación con Arca** (contra la carga anterior)")
    if rel.empty:
        st.caption("Aparece cuando se procesa al menos una semana después de la historia inicial.")
    else:
        rel = rel.merge(t[["store_id", "territory_d"]], on="store_id")
        st.dataframe(rel[["store_id", "territory_d", "previa", "relacion"]], hide_index=True, width="stretch",
                     height=300, column_config={"store_id": "Tienda", "territory_d": "Territorio",
                                                "previa": "Antes", "relacion": "Ahora"})
