import plotly.graph_objects as go
import streamlit as st

from arca import oportunidades as O, simulador, ui

ui.exigir_datos()
st.title("Oportunidades y simulador")

datos = ui.consulta("""
    SELECT o.*, p.arquetipo_nombre, p.relacion, s.skus FROM oportunidades o
    JOIN perfil_tienda p USING (store_id)
    LEFT JOIN (SELECT store_id, category, string_agg(etiqueta, ' | ' ORDER BY orden) AS skus
               FROM opp_skus GROUP BY ALL) s USING (store_id, category)
    WHERE o.tipo NOT IN ('Sin evidencia', 'En potencial') ORDER BY o.prioridad DESC""")
tasas_df = ui.consulta("SELECT * FROM tasas_captura")
tasas = ui.tasas()

st.caption("Filtros comunes para la lista y el simulador")
m1, _ = ui.filtros_tienda("opp1", datos, ("zone_d", "territory_d", "category"))
m2, sel = ui.filtros_tienda("opp2", datos, ("tipo", "arquetipo_nombre", "relacion"))
if not sel["tipo"]:
    m2 &= datos["tipo"].isin(O.ACCIONABLES)
filtrado = datos[m1 & m2]

lista, simular = st.tabs(["Lista de oportunidades", "Simulador de impacto"])

with lista:
    rango = {e: simulador.total_incremental(filtrado, tasas_df, e) for e in simulador.ESCENARIOS}
    c = st.columns(4)
    c[0].metric("Oportunidades", f"{len(filtrado):,}", border=True,
                help="Sin filtro de tipo se muestran solo las accionables.")
    c[1].metric("Tiendas", f"{filtrado['store_id'].nunique():,}", border=True)
    c[2].metric("Brecha a 13 semanas", ui.corto(filtrado["valor_trimestral"].sum()), border=True,
                help="Si todas llegaran a su potencial.")
    c[3].metric("Valor estimado", ui.corto(rango["Medio"]), border=True,
                help=f"A 13 semanas, escenario medio. Conservador {ui.corto(rango['Conservador'])}, "
                     f"optimista {ui.corto(rango['Optimista'])}.")

    por_cat = (filtrado.groupby("category")["valor_trimestral"].sum().sort_values(ascending=False)
                       .head(12).rename("valor").reset_index())
    por_cat["category"] = por_cat["category"].str.capitalize()
    if len(por_cat):
        ui.grafica(ui.barras_h(por_cat, "valor", "category", titulo="Brecha a 13 semanas por categoría"))

    tabla = filtrado[["store_id", "territory_d", "category", "tipo", "valor_trimestral", "confianza", "prioridad",
                      "accion", "skus", "actual", "potencial", "brecha", "arquetipo_nombre", "relacion"]]
    st.dataframe(
        tabla.round({"actual": 1, "potencial": 1, "brecha": 1, "valor_trimestral": 0, "prioridad": 0}),
        hide_index=True, width="stretch", height=420,
        column_config={
            "store_id": "Tienda", "territory_d": "Territorio", "arquetipo_nombre": "Arquetipo",
            "relacion": "Relación", "category": "Categoría", "tipo": "Tipo", "accion": "Acción sugerida",
            "actual": st.column_config.NumberColumn("Venta Arca semanal", format="localized"),
            "potencial": st.column_config.NumberColumn("Potencial semanal", format="localized"),
            "brecha": st.column_config.NumberColumn("Brecha semanal", format="localized"),
            "confianza": st.column_config.ProgressColumn("Confianza", min_value=0, max_value=1, format="%.2f"),
            "valor_trimestral": st.column_config.NumberColumn("Brecha 13 sem", format="localized"),
            "prioridad": st.column_config.NumberColumn("Prioridad", format="localized"),
            "skus": "SKU sugeridos"})
    st.download_button("Descargar CSV para vendedores", tabla.to_csv(index=False).encode("utf-8-sig"),
                       "oportunidades.csv", "text/csv", icon=":material/download:")

with simular:
    st.caption("Estimado con tiendas comparables: si la tienda ejecuta la acción, vende brecha x tasa de captura. "
               "Las tasas salen de tiendas que sí empezaron a vender Arca en la categoría. No es un efecto causal.")
    izq, der = st.columns([1, 2])
    alcance = izq.radio("Qué simular", ["Las oportunidades filtradas", "Una tienda"], horizontal=False)
    if alcance == "Una tienda":
        tienda = izq.selectbox("Tienda", filtrado["store_id"].unique())
        base = filtrado[filtrado["store_id"] == tienda]
    else:
        base = filtrado
    if len(base) > 1:
        top = izq.slider("Ejecutar las N con más prioridad", 1, len(base), min(len(base), 500))
    else:
        top = len(base)
    elegidas = base.head(top)
    with der:
        t = tasas_df.set_index("escenario")
        st.markdown("**Tasas de captura históricas**")
        st.caption(" · ".join(f"{e}: {ui.pct(t.loc[e, 'tasa'])} de la brecha" for e in simulador.ESCENARIOS)
                   + f" · basadas en {int(t['n'].iloc[0]):,} adopciones observadas")

    if len(elegidas):
        resumen, curva, por_tienda = simulador.simular(elegidas, tasas_df)
        base_13 = resumen["Sin acción"]
        c = st.columns(4)
        c[0].metric("Venta Arca sin acción · 13 sem", ui.corto(base_13), border=True)
        for col, esc in zip(c[1:], simulador.ESCENARIOS):
            col.metric(f"Incremental · {esc.lower()}", ui.corto(resumen[esc]), border=True,
                       delta=f"{resumen[esc] / base_13:+.0%}" if base_13 else None)

        fig = go.Figure()
        fig.add_trace(go.Scatter(x=curva["semana"], y=curva["Optimista"], mode="lines", line=dict(width=0), showlegend=False,
                                 hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=curva["semana"], y=curva["Conservador"], mode="lines", fill="tonexty",
                                 fillcolor="rgba(42,120,214,0.15)", line=dict(width=0),
                                 name="Rango conservador a optimista", hovertemplate="%{y:,.0f}"))
        fig.add_trace(go.Scatter(x=curva["semana"], y=curva["Medio"], mode="lines", name="Con acción (medio)",
                                 line=dict(color=ui.SERIES[0], width=2), hovertemplate="%{y:,.0f}"))
        fig.add_trace(go.Scatter(x=curva["semana"], y=curva["Sin acción"], mode="lines", name="Sin acción",
                                 line=dict(color=ui.GRIS, width=2, dash="dot"), hovertemplate="%{y:,.0f}"))
        fig.update_layout(hovermode="x unified")
        fig.update_xaxes(title="Semanas después de ejecutar", dtick=1)
        ui.grafica(ui.estilo(fig, 340, titulo="Venta semanal de Arca en las oportunidades elegidas"))

        st.markdown("**Dónde está el incremental**")
        top_t = (por_tienda.groupby(["store_id"])[list(simulador.ESCENARIOS)].sum()
                           .sort_values("Medio", ascending=False).head(50).reset_index())
        st.dataframe(top_t.round(0), hide_index=True, width="stretch", height=300,
                     column_config={"store_id": "Tienda",
                                    **{e: st.column_config.NumberColumn(f"Semanal · {e.lower()}", format="localized")
                                       for e in simulador.ESCENARIOS}})
