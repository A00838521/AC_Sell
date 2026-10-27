from datetime import timedelta

import plotly.graph_objects as go
import streamlit as st

from arca import perfiles, ui

ui.exigir_datos()
corte = ui.corte()
st.title("Perfiles de tienda")
st.caption("Dos ejes: qué vende la tienda (mezcla de arquetipos, puede pertenecer a varios) y cómo le va a Arca "
           "con ella. Los pesos se actualizan cada semana con memoria.")

tiendas = ui.consulta("SELECT * FROM perfil_tienda WHERE arquetipo_nombre IS NOT NULL")
arquetipos = ui.consulta("SELECT * FROM arquetipos ORDER BY arquetipo")
mascara, _ = ui.filtros_tienda("perf", tiendas, ("zone_d", "territory_d", "size"))
t = tiendas[mascara]
st.caption(f"{len(t):,} tiendas con perfil")

columnas = st.columns(3)
for i, a in arquetipos.iterrows():
    grupo = t[t["arquetipo_dom"] == a["arquetipo"]]
    with columnas[i % 3].container(border=True):
        st.markdown(f"<span style='color:{ui.color_arquetipo(a['arquetipo'])}'>■</span> **{a['nombre']}**",
                    unsafe_allow_html=True)
        st.caption(a["descripcion"])
        c1, c2, c3 = st.columns(3)
        c1.metric("Tiendas", f"{len(grupo):,}")
        c2.metric("Arca", ui.pct(grupo["share_ac_aj"].mean()), help="Participación promedio de Arca")
        c3.metric("Peso", ui.pct(grupo["peso_dom"].mean()), help="Qué tanto domina el arquetipo en sus tiendas")

tabla = (t.pivot_table(index="arquetipo_nombre", columns="relacion", values="store_id", aggfunc="count",
                       fill_value=0)
          .reindex(columns=[r for r in perfiles.RELACIONES if r in t["relacion"].unique()]))
fig = go.Figure(go.Heatmap(z=tabla.values, x=list(tabla.columns), y=tabla.index, colorscale=ui.AZULES,
                           text=tabla.values, texttemplate="%{text:,}", showscale=False, xgap=2, ygap=2,
                           hovertemplate="%{y}<br>%{x}: %{z:,} tiendas<extra></extra>"))
fig.update_xaxes(tickangle=0)
fig.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)")
ui.grafica(ui.estilo(fig, 340, leyenda=False, titulo="Tiendas por arquetipo y relación con Arca"))

mezcla = t.groupby("territory_d")[[f"a{k}" for k in arquetipos["arquetipo"]]].mean()
mezcla = mezcla.div(mezcla.sum(axis=1), axis=0).sort_index(ascending=False)
fig = go.Figure()
for _, a in arquetipos.iterrows():
    fig.add_trace(go.Bar(y=mezcla.index, x=mezcla[f"a{a['arquetipo']}"], orientation="h", name=a["nombre"],
                         marker_color=ui.color_arquetipo(a["arquetipo"]), marker_line=dict(color="#fcfcfb", width=1),
                         hovertemplate="%{y}<br>%{x:.0%}<extra>%{fullData.name}</extra>"))
fig.update_layout(barmode="stack", barcornerradius=0, legend_traceorder="normal")
fig.update_xaxes(tickformat=".0%", showgrid=True, gridcolor=ui.REJILLA)
ui.grafica(ui.estilo(fig, 160 + 22 * len(mezcla), titulo="Mezcla promedio de arquetipos por territorio",
                     leyenda_abajo=True))

evol = ui.consulta("""
    SELECT year_week, arquetipo, count(*) AS tiendas FROM (
        SELECT store_id, year_week, arg_max(arquetipo, peso) AS arquetipo FROM perfil_hist GROUP BY ALL)
    GROUP BY ALL ORDER BY 1""")
evol = evol[evol["year_week"] >= evol["year_week"].max() - timedelta(weeks=52)]
fig = go.Figure()
for _, a in arquetipos.iterrows():
    e = evol[evol["arquetipo"] == a["arquetipo"]]
    fig.add_trace(go.Scatter(x=e["year_week"], y=e["tiendas"], name=a["nombre"], mode="lines",
                             line=dict(color=ui.color_arquetipo(a["arquetipo"]), width=2),
                             hovertemplate="%{y:,} tiendas"))
fig.update_layout(hovermode="x unified")
ui.grafica(ui.estilo(fig, 380, titulo="Tiendas por arquetipo dominante, semana a semana (todas las zonas)",
                     leyenda_abajo=True))

st.subheader("Tiendas que cambiaron")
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
                      lag(relacion) OVER (PARTITION BY store_id ORDER BY year_week) AS previa,
                      lag(year_week) OVER (PARTITION BY store_id ORDER BY year_week) AS semana_previa
               FROM relacion_hist)
    SELECT store_id, previa, relacion, semana_previa FROM r
    WHERE year_week = (SELECT max(year_week) FROM relacion_hist) AND previa IS NOT NULL AND previa <> relacion""")
nombres = ui.nombres_arquetipos()
izq, der = st.columns(2)
with izq:
    st.markdown(f"**Arquetipo dominante** (contra {hace4:%d/%m/%Y})")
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
st.caption("Para ver el detalle de una tienda, copia su id en Ficha de tienda.")
