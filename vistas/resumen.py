import streamlit as st

from arca import config, features, simulador, ui

ui.exigir_datos()
corte = ui.corte()
tasas_df = ui.consulta("SELECT * FROM tasas_captura")
version = ui.consulta("SELECT version FROM model_runs WHERE tipo = 'potencial' AND activo")
n_semanas = ui.consulta("SELECT count(DISTINCT year_week) AS n FROM venta_semana")["n"].iloc[0]

ui.encabezado("Oportunidades en punto de venta",
              f"Datos hasta el {corte:%d/%m/%Y} · {n_semanas} semanas · modelo de potencial "
              f"v{version['version'].iloc[0] if len(version) else '—'} · montos en unidades indexadas")

tiendas = ui.consulta("SELECT * FROM perfil_tienda")
opps = ui.consulta("""
    SELECT o.*, s.skus FROM oportunidades o
    LEFT JOIN (SELECT store_id, category, string_agg(etiqueta, ' | ' ORDER BY orden) AS skus
               FROM opp_skus GROUP BY ALL) s USING (store_id, category)
    WHERE o.accionable ORDER BY o.prioridad DESC""")
share = ui.consulta("""
    SELECT sum(arca) / (sum(arca) + sum(competencia)) AS share FROM venta_semana
    WHERE year_week BETWEEN ? AND ?""", [features.inicio_ventana(corte), corte])["share"].iloc[0]
con_evidencia = tiendas["semanas_v"] >= config.MIN_SEMANAS
valor = {e: simulador.total_incremental(opps, tasas_df, e) for e in simulador.ESCENARIOS}

c = st.columns(4)
c[0].metric("Tiendas con datos", f"{con_evidencia.sum():,}", border=True,
            help=f"De {len(tiendas):,} tiendas, las que reportaron sell-out en al menos {config.MIN_SEMANAS} "
                 "de las últimas 13 semanas.")
c[1].metric("Participación Arca", ui.pct(share, 1), border=True,
            help="En las categorías donde Arca vende, últimas 13 semanas.")
c[2].metric("Oportunidades", f"{len(opps):,}", border=True,
            help=f"Accionables (aumento, captura y expansión) en {opps['store_id'].nunique():,} tiendas.")
c[3].metric("Valor a 13 semanas", ui.corto(valor["Medio"]), border=True,
            help=f"Si se ejecutan las oportunidades (escenario medio). Rango: {ui.corto(valor['Conservador'])} "
                 f"a {ui.corto(valor['Optimista'])}.")

izq, der = st.columns([3, 2])
with izq:
    serie = ui.consulta("""
        SELECT year_week, sum(arca) / count(arca) AS arca, sum(competencia) / count(arca) AS competencia
        FROM venta_semana GROUP BY 1 ORDER BY 1""")
    ui.grafica(ui.lineas(serie, "year_week", {"arca": "Arca", "competencia": "Competencia"},
                         "Venta semanal por tienda en las categorías de Arca"))
with der:
    por_tipo = (opps.groupby("tipo")["brecha"].sum() * ui.tasas().get("Medio", 0) * simulador.suma_rampa()
                ).rename("valor").reset_index().sort_values("valor", ascending=False)
    por_tipo["tipo"] = por_tipo["tipo"].map(ui.tipo_corto)
    ui.grafica(ui.barras_h(por_tipo, "valor", "tipo", alto=320, titulo="Valor a 13 semanas por tipo"))

st.subheader("Oportunidades con más prioridad", anchor=False)
for pestana, tipo in zip(st.tabs([ui.tipo_corto(t) for t in ui.TIPOS]), ui.TIPOS):
    with pestana:
        top = opps[opps["tipo"] == tipo].head(10)
        st.dataframe(
            top[["store_id", "territory_d", "category", "accion", "valor_trimestral", "confianza", "skus"]]
                .assign(skus=top["skus"].fillna("")).round({"valor_trimestral": 0}),
            hide_index=True, width="stretch",
            column_config={
                "store_id": "Tienda", "territory_d": "Territorio", "category": "Categoría",
                "accion": "Acción sugerida",
                "valor_trimestral": st.column_config.NumberColumn("Brecha a 13 semanas", format="localized"),
                "confianza": st.column_config.ProgressColumn("Confianza", min_value=0, max_value=1, format="%.2f"),
                "skus": "SKU sugeridos"})

with st.expander("Cómo se calcula"):
    st.markdown(
        "**Potencial.** Lo que vende de Arca en la categoría una tienda parecida que lo hace bien "
        "(percentil 75 de un LightGBM cuantílico). **Brecha.** Potencial menos la venta actual de Arca. "
        "**Confianza.** Porcentaje de tiendas gemelas que venden Arca en la categoría, por la evidencia de la "
        "tienda. **Prioridad.** Brecha a 13 semanas por confianza. **Valor a 13 semanas.** Brecha por la "
        "tasa de captura histórica (escenario medio), con una rampa de 4 semanas.")
