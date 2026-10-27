import plotly.graph_objects as go
import streamlit as st

from arca import simulador, ui

ui.exigir_datos()
st.title("Ficha de tienda")

tiendas = ui.consulta("""
    SELECT p.*, coalesce(o.valor, 0) AS valor_opps FROM perfil_tienda p
    LEFT JOIN (SELECT store_id, sum(prioridad) AS valor FROM oportunidades WHERE accionable GROUP BY 1) o
    USING (store_id) ORDER BY valor_opps DESC""")
opciones = tiendas["store_id"].tolist()
inicial = st.query_params.get("tienda")
indice = opciones.index(inicial) if inicial in opciones else 0
etiquetas = dict(zip(tiendas["store_id"], tiendas["store_id"] + " · " + tiendas["territory_d"].fillna("")
                     + " · " + tiendas["size"].fillna("")))
tienda_id = st.selectbox("Tienda (ordenadas por valor de sus oportunidades)", opciones, index=indice,
                         format_func=lambda s: etiquetas[s])
st.query_params["tienda"] = tienda_id
t = tiendas.set_index("store_id").loc[tienda_id]
nombres = ui.nombres_arquetipos()

st.caption(f"Canal {t['channel'].capitalize()} · tamaño {str(t['size']).capitalize()} · zona {t['zone_d']} · "
           f"territorio {t['territory_d']} · CP {t['postal_code_prefix']}xx · ac_id {t['ac_id']}")
arquetipo = t["arquetipo_nombre"] if isinstance(t["arquetipo_nombre"], str) else "Sin perfil"
st.markdown(f":blue-badge[:material/category: {arquetipo} · {ui.pct(t['peso_dom'])} de su mezcla] "
            f":orange-badge[:material/handshake: {t['relacion']}]")
c = st.columns(5)
c[0].metric("Participación Arca", ui.pct(t["share_ac"]), border=True,
            help=f"Ajustada hacia sus gemelas: {ui.pct(t['share_ac_aj'])}. Gemelas: {ui.pct(t['share_gemelas'])}.")
c[1].metric("Tendencia", ui.num(t["tendencia_rel"], 2), border=True,
            help="Venta Arca de las últimas 4 semanas contra las 9 anteriores, dividida entre la tendencia "
                 "nacional. Mayor a 1 crece más que el resto.")
c[2].metric("Semanas con datos", f"{int(t['semanas_v'])}/13", border=True,
            help=f"{int(t['semanas_obs'])} semanas en total")
c[3].metric("Venta semanal", ui.corto(t["rev_sem"]), border=True, help="Todas las marcas, promedio de 13 semanas")
c[4].metric("Venta Arca semanal", ui.corto(t["rev_ac_sem"]), border=True)

izq, der = st.columns([2, 3])
with izq:
    pesos = [(k, t.get(f"a{k}")) for k in nombres]
    fig = go.Figure(go.Bar(x=[p for _, p in pesos], y=[nombres[k] for k, _ in pesos], orientation="h",
                           marker_color=[ui.color_arquetipo(k) for k, _ in pesos],
                           texttemplate="%{x:.0%}", textposition="outside", cliponaxis=False,
                           hovertemplate="%{y}<br>%{x:.1%}<extra></extra>"))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(showticklabels=False, showgrid=True, gridcolor=ui.REJILLA, range=[0, 1])
    ui.grafica(ui.estilo(fig, 300, leyenda=False, titulo="Mezcla de arquetipos"))
with der:
    hist = ui.consulta("SELECT year_week, arquetipo, peso FROM perfil_hist WHERE store_id = ? ORDER BY 1",
                       [tienda_id])
    fig = go.Figure()
    for k, nombre in nombres.items():
        h = hist[hist["arquetipo"] == k]
        fig.add_trace(go.Scatter(x=h["year_week"], y=h["peso"], name=nombre, mode="lines",
                                 line=dict(color=ui.color_arquetipo(k), width=2), hovertemplate="%{y:.0%}"))
    fig.update_layout(hovermode="x unified")
    fig.update_yaxes(tickformat=".0%")
    ui.grafica(ui.estilo(fig, 340, titulo="Cómo ha cambiado la mezcla (con memoria)", leyenda_abajo=True))

venta = ui.consulta("""
    WITH s AS (SELECT DISTINCT year_week FROM agg_sellout),
    r AS (SELECT DISTINCT year_week FROM agg_sellout WHERE store_id = $t),
    v AS (SELECT year_week, sum(rev_ac) AS arca, sum(rev_tot - rev_ac) AS competencia FROM agg_sellout
          WHERE store_id = $t AND category IN (SELECT DISTINCT category FROM oportunidades) GROUP BY 1)
    SELECT s.year_week,
           CASE WHEN r.year_week IS NULL THEN NULL ELSE coalesce(v.arca, 0) END AS arca,
           CASE WHEN r.year_week IS NULL THEN NULL ELSE coalesce(v.competencia, 0) END AS competencia
    FROM s LEFT JOIN r USING (year_week) LEFT JOIN v USING (year_week) ORDER BY 1""", {"t": tienda_id})
fig = go.Figure()
fig.add_trace(go.Scatter(x=venta["year_week"], y=venta["arca"], name="Arca", mode="lines+markers",
                         line=dict(color=ui.SERIES[0], width=2), marker=dict(size=6)))
fig.add_trace(go.Scatter(x=venta["year_week"], y=venta["competencia"], name="Competencia", mode="lines+markers",
                         line=dict(color=ui.SERIES[1], width=2), marker=dict(size=6)))
fig.update_traces(hovertemplate="%{y:,.0f}")
fig.update_layout(hovermode="x unified")
ui.grafica(ui.estilo(fig, 280, titulo="Venta semanal en categorías donde participa Arca (semanas sin punto: no reportó)"))

st.subheader("Oportunidades de la tienda")
opps = ui.consulta("""
    SELECT o.*, s.skus FROM oportunidades o
    LEFT JOIN (SELECT store_id, category, string_agg(etiqueta, ' | ' ORDER BY orden) AS skus
               FROM opp_skus GROUP BY ALL) s USING (store_id, category)
    WHERE o.store_id = ? ORDER BY o.accionable DESC, o.prioridad DESC""", [tienda_id])
acc = opps[opps["accionable"]]
if len(acc):
    resumen, _, _ = simulador.simular(acc, ui.consulta("SELECT * FROM tasas_captura"))
    c = st.columns(3)
    for col, esc in zip(c, simulador.ESCENARIOS):
        col.metric(f"Incremental a 13 semanas · {esc.lower()}", ui.corto(resumen[esc]), border=True,
                   help="Si se ejecutan todas las oportunidades accionables de la tienda.")
solo_acc = st.toggle("Solo accionables", value=True)
vista = acc if solo_acc else opps
st.dataframe(
    vista[["category", "tipo", "accion", "actual", "potencial", "brecha", "pct_gem_ac", "confianza", "skus"]]
        .round({"actual": 1, "potencial": 1, "brecha": 1}),
    hide_index=True, width="stretch",
    column_config={"category": "Categoría", "tipo": "Tipo", "accion": "Acción sugerida",
                   "actual": st.column_config.NumberColumn("Venta Arca semanal", format="localized"),
                   "potencial": st.column_config.NumberColumn("Potencial semanal", format="localized"),
                   "brecha": st.column_config.NumberColumn("Brecha semanal", format="localized"),
                   "pct_gem_ac": st.column_config.ProgressColumn("Gemelas con Arca", min_value=0, max_value=1,
                                                                 format="percent"),
                   "confianza": st.column_config.ProgressColumn("Confianza", min_value=0, max_value=1,
                                                                format="%.2f"),
                   "skus": "SKU sugeridos"})

st.subheader("Tiendas gemelas")
st.caption("Las tiendas más parecidas por mezcla de arquetipos, tamaño y venta. Son la referencia del potencial "
           "y de los SKU sugeridos.")
gem = ui.consulta("""
    SELECT g.orden, g.gemela, p.territory_d, p.size, p.arquetipo_nombre, p.relacion, p.share_ac, p.rev_sem,
           g.distancia
    FROM gemelas g JOIN perfil_tienda p ON p.store_id = g.gemela
    WHERE g.store_id = ? ORDER BY g.orden""", [tienda_id])
st.dataframe(gem.round({"rev_sem": 0, "distancia": 3}), hide_index=True, width="stretch",
             column_config={"orden": "#", "gemela": "Tienda", "territory_d": "Territorio", "size": "Tamaño",
                            "arquetipo_nombre": "Arquetipo", "relacion": "Relación con Arca",
                            "share_ac": st.column_config.ProgressColumn("Participación Arca", min_value=0,
                                                                        max_value=1, format="percent"),
                            "rev_sem": st.column_config.NumberColumn("Venta semanal", format="localized"),
                            "distancia": "Distancia"})
