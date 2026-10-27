import plotly.graph_objects as go
import streamlit as st

from arca import config, features, simulador, ui

ui.exigir_datos()
corte = ui.corte()
tasas_df = ui.consulta("SELECT * FROM tasas_captura")
version = ui.consulta("SELECT version FROM model_runs WHERE tipo = 'potencial' AND activo")
n_semanas = ui.consulta("SELECT count(DISTINCT year_week) AS n FROM agg_sellout")["n"].iloc[0]

st.title("Oportunidades en punto de venta")
st.caption(f"Datos hasta la semana del {corte:%d/%m/%Y} · {n_semanas} semanas cargadas · "
           f"modelo de potencial v{version['version'].iloc[0] if len(version) else '—'} · "
           "montos en unidades indexadas")

tiendas = ui.consulta("SELECT * FROM perfil_tienda")
opps = ui.consulta("""
    SELECT o.*, s.skus FROM oportunidades o
    LEFT JOIN (SELECT store_id, category, string_agg(etiqueta, ' | ' ORDER BY orden) AS skus
               FROM opp_skus GROUP BY ALL) s USING (store_id, category)
    WHERE o.accionable ORDER BY o.prioridad DESC""")
ini = features.inicio_ventana(corte)
share = ui.consulta("""
    SELECT sum(rev_ac) / sum(rev_tot) AS share FROM agg_sellout
    WHERE year_week BETWEEN ? AND ? AND category IN (SELECT DISTINCT category FROM oportunidades)""",
                    [ini, corte])["share"].iloc[0]
con_evidencia = tiendas["semanas_v"] >= config.MIN_SEMANAS
valor = {e: simulador.total_incremental(opps, tasas_df, e) for e in simulador.ESCENARIOS}

c = st.columns(5)
c[0].metric("Tiendas con datos", f"{con_evidencia.sum():,}", border=True,
            help=f"De {len(tiendas):,} tiendas, las que reportaron sell-out en al menos {config.MIN_SEMANAS} "
                 "de las últimas 13 semanas.")
c[1].metric("Venta Arca semanal", ui.corto(tiendas["rev_ac_sem"].sum()), border=True,
            help="Suma del promedio semanal de cada tienda en las últimas 13 semanas.")
c[2].metric("Participación Arca", ui.pct(share, 1), border=True,
            help="En las categorías donde Arca vende, últimas 13 semanas.")
c[3].metric("Oportunidades", f"{len(opps):,}", border=True,
            help=f"Accionables (aumento, captura y expansión) en {opps['store_id'].nunique():,} tiendas.")
c[4].metric("Valor a 13 semanas", ui.corto(valor["Medio"]), border=True,
            help=f"Valor estimado si se ejecutan las oportunidades (escenario medio). Rango: "
                 f"{ui.corto(valor['Conservador'])} a {ui.corto(valor['Optimista'])}.")

izq, der = st.columns([3, 2])
with izq:
    serie = ui.consulta("""
        SELECT year_week, sum(rev_ac) / count(DISTINCT store_id) AS arca,
               sum(rev_tot - rev_ac) / count(DISTINCT store_id) AS competencia
        FROM agg_sellout WHERE category IN (SELECT DISTINCT category FROM oportunidades)
        GROUP BY 1 ORDER BY 1""")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=serie["year_week"], y=serie["arca"], name="Arca",
                             line=dict(color=ui.SERIES[0], width=2)))
    fig.add_trace(go.Scatter(x=serie["year_week"], y=serie["competencia"], name="Competencia",
                             line=dict(color=ui.SERIES[1], width=2)))
    fig.update_traces(hovertemplate="%{y:,.0f}")
    fig.update_layout(hovermode="x unified")
    ui.grafica(ui.estilo(fig, 330, titulo="Venta por tienda que reporta, en las categorías donde participa Arca"))

with der:
    por_tipo = (opps.groupby("tipo")["brecha"].sum() * ui.tasas().get("Medio", 0) * simulador.suma_rampa()
                ).rename("valor").reset_index().sort_values("valor", ascending=False)
    fig = go.Figure(go.Bar(x=por_tipo["valor"], y=por_tipo["tipo"].str.replace("Oportunidad · ", "").str.capitalize(),
                           orientation="h", marker_color=[ui.COLOR_TIPO[t] for t in por_tipo["tipo"]],
                           texttemplate="%{x:,.3~s}", textposition="outside", cliponaxis=False,
                           hovertemplate="%{y}<br>%{x:,.0f}<extra></extra>"))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(showgrid=True, gridcolor=ui.REJILLA, showticklabels=False,
                     range=[0, por_tipo["valor"].max() * 1.2])
    ui.grafica(ui.estilo(fig, 330, leyenda=False, titulo="Valor a 13 semanas por tipo (escenario medio)"))

por_cat = (opps.assign(valor=opps["brecha"] * ui.tasas().get("Medio", 0) * simulador.suma_rampa())
               .pivot_table(index="category", columns="tipo", values="valor", aggfunc="sum", fill_value=0))
por_cat = por_cat.loc[por_cat.sum(axis=1).sort_values(ascending=False).index[:10]]
fig = go.Figure()
for tipo in ui.COLOR_TIPO:
    if tipo in por_cat:
        fig.add_trace(go.Bar(y=por_cat.index.str.capitalize(), x=por_cat[tipo], orientation="h",
                             name=tipo.replace("Oportunidad · ", "").capitalize(), marker_color=ui.COLOR_TIPO[tipo],
                             marker_line=dict(color="#fcfcfb", width=2),
                             hovertemplate="%{y}<br>%{x:,.0f}<extra>%{fullData.name}</extra>"))
fig.update_layout(barmode="stack", legend_traceorder="normal")
fig.update_yaxes(autorange="reversed")
ui.grafica(ui.estilo(fig, 360, titulo="Valor a 13 semanas por categoría (10 principales)"))

st.subheader("Oportunidades con más prioridad")
pestanas = st.tabs([t.replace("Oportunidad · ", "").capitalize() for t in ui.COLOR_TIPO])
for pestana, tipo in zip(pestanas, ui.COLOR_TIPO):
    with pestana:
        top = opps[opps["tipo"] == tipo].head(10)
        st.dataframe(
            top[["store_id", "territory_d", "category", "accion", "actual", "potencial", "valor_trimestral",
                 "confianza", "skus"]].round({"actual": 1, "potencial": 1, "valor_trimestral": 0}),
            hide_index=True, width="stretch",
            column_config={
                "store_id": "Tienda", "territory_d": "Territorio", "category": "Categoría",
                "accion": "Acción sugerida",
                "actual": st.column_config.NumberColumn("Venta Arca semanal", format="localized"),
                "potencial": st.column_config.NumberColumn("Potencial semanal", format="localized"),
                "valor_trimestral": st.column_config.NumberColumn("Brecha a 13 semanas", format="localized"),
                "confianza": st.column_config.ProgressColumn("Confianza", min_value=0, max_value=1, format="%.2f"),
                "skus": "SKU sugeridos"})

with st.expander("Cómo se calcula"):
    st.markdown(
        "**Potencial.** Lo que vende de Arca en la categoría una tienda parecida que lo hace bien "
        "(percentil 75 de un LightGBM cuantílico). **Brecha.** Potencial menos la venta actual de Arca. "
        "**Confianza.** Porcentaje de tiendas gemelas que venden Arca en la categoría, por la evidencia de la "
        "tienda. **Prioridad.** Brecha a 13 semanas por confianza. **Valor trimestral estimado.** Brecha por la "
        "tasa de captura histórica (escenario medio), con una rampa de 4 semanas.")
