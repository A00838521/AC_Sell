import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from arca import ui

ui.exigir_datos()
st.title("Modelos")
st.caption("Versiones, aciertos semana a semana y comparación contra otras formas de recomendar.")

runs = ui.consulta("SELECT * FROM model_runs ORDER BY tipo, version")
pot = runs[runs["tipo"] == "potencial"].copy()
pot["valor_campeon"] = pd.to_numeric(pot["valor_campeon"])
activo = pot[pot["activo"]]
metricas = ui.consulta("SELECT * FROM metricas_semana ORDER BY year_week")

c = st.columns(4)
c[0].metric("Modelo de potencial activo", f"v{int(activo['version'].iloc[0])}" if len(activo) else "—", border=True,
            help=f"Entrenado con datos hasta {activo['datos_hasta'].iloc[0]:%d/%m/%Y}" if len(activo) else None)
reemplazos = int((pot["valor_campeon"].notna() & (pot["valor_retador"] <= pot["valor_campeon"])).sum())
c[1].metric("Versiones entrenadas", len(pot), border=True,
            help=f"{reemplazos} veces el retador reemplazó al campeón.")
if len(metricas):
    tot = metricas[["adopciones", "aciertos_modelo", "aciertos_popular"]].sum()
    c[2].metric("Aciertos del sistema", ui.pct(tot["aciertos_modelo"] / max(tot["adopciones"], 1)), border=True,
                delta=f"{(tot['aciertos_modelo'] - tot['aciertos_popular']) / max(tot['adopciones'], 1) * 100:+.1f} pts "
                      "vs. más vendido",
                help="De las tiendas que empezaron a vender Arca en una categoría, cuántas la tenían en su top 3.")
    c[3].metric("Adopciones medidas", f"{int(tot['adopciones']):,}", border=True,
                help=f"En {len(metricas)} semanas cargadas después de la historia inicial.")
else:
    c[2].metric("Aciertos del sistema", "—", border=True, help="Se mide al cargar semanas nuevas.")
    c[3].metric("Adopciones medidas", "0", border=True)

st.subheader("Aciertos semana a semana")
if metricas.empty:
    st.caption("Todavía no hay semanas nuevas. Carga semanas de la demo en Carga semanal para ver cómo se miden.")
else:
    m = metricas.copy()
    acum = m[["adopciones", "aciertos_modelo", "aciertos_popular"]].cumsum()
    m["sistema"] = acum["aciertos_modelo"] / acum["adopciones"].clip(lower=1)
    m["popular"] = acum["aciertos_popular"] / acum["adopciones"].clip(lower=1)
    m["semana"] = pd.to_datetime(m["year_week"]).dt.strftime("%d/%m/%y")
    izq, der = st.columns([3, 2])
    with izq:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=m["semana"], y=m["sistema"], name="Sistema (top 3 por prioridad)",
                                 mode="lines+markers", line=dict(color=ui.SERIES[0], width=2), marker=dict(size=8)))
        fig.add_trace(go.Scatter(x=m["semana"], y=m["popular"], name="Lo más vendido (top 3)",
                                 mode="lines+markers", line=dict(color=ui.GRIS, width=2), marker=dict(size=8)))
        fig.update_traces(hovertemplate="%{y:.1%}")
        fig.update_layout(hovermode="x unified")
        fig.update_xaxes(type="category")
        fig.update_yaxes(tickformat=".0%", range=[0, 1])
        ui.grafica(ui.estilo(fig, 300, titulo="Porcentaje acumulado de adopciones que estaban en el top 3"))
    with der:
        st.dataframe(metricas.sort_values("year_week", ascending=False), hide_index=True, width="stretch",
                     height=min(300, 38 + 35 * len(metricas)), column_config={
                         "year_week": st.column_config.DateColumn("Semana", format="DD/MM/YYYY"),
                         "adopciones": "Adopciones", "aciertos_modelo": "Aciertos sistema",
                         "aciertos_popular": "Aciertos más vendido", "version_modelo": "Versión"})

st.subheader("Campeón contra retador")
st.caption("En cada carga se entrena un modelo nuevo. Ambos se evalúan con un 20% fijo de tiendas que nunca "
           "entra al entrenamiento (pérdida pinball del percentil 75, menor es mejor). El nuevo solo se activa si "
           "no es peor.")
if len(pot):
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=pot["version"], y=pot["valor_retador"], name="Retador", mode="lines+markers",
                             line=dict(color=ui.SERIES[0], width=2), marker=dict(size=8)))
    fig.add_trace(go.Scatter(x=pot["version"], y=pot["valor_campeon"], name="Campeón en ese momento",
                             mode="markers", marker=dict(size=10, color=ui.SERIES[1], symbol="diamond")))
    fig.update_traces(hovertemplate="%{y:.4f}")
    fig.update_layout(hovermode="x unified")
    fig.update_xaxes(dtick=1, title="Versión")
    izq, der = st.columns([3, 2])
    with izq:
        ui.grafica(ui.estilo(fig, 300, titulo="Pérdida en tiendas de validación"))
    with der:
        st.dataframe(pot[["version", "datos_hasta", "valor_retador", "valor_campeon", "activo", "filas"]]
                     .sort_values("version", ascending=False).round({"valor_retador": 4, "valor_campeon": 4}),
                     hide_index=True, width="stretch", height=min(300, 38 + 35 * len(pot)),
                     column_config={"version": "Versión",
                                    "datos_hasta": st.column_config.DateColumn("Datos hasta", format="DD/MM/YYYY"),
                                    "valor_retador": "Retador", "valor_campeon": "Campeón", "activo": "Activo",
                                    "filas": st.column_config.NumberColumn("Filas", format="localized")})

bt = ui.backtest()
st.subheader("Backtest: ¿es mejor que los clusters?")
if bt is None:
    st.caption("No hay backtest. Se genera al inicializar.")
else:
    st.caption(f"Entrenamos con datos hasta {pd.to_datetime(bt['corte']):%d/%m/%Y} y vimos qué huecos se "
               f"llenaron en las {bt['semanas_evaluadas']} semanas siguientes: {bt['adopciones']:,} adopciones "
               f"en {bt['huecos_candidatos']:,} huecos de {bt['tiendas_evaluadas']:,} tiendas. Comparamos el orden "
               "de prioridad del sistema contra otras formas de ordenar.")
    met = pd.DataFrame(bt["metodos"])
    izq, der = st.columns(2)
    with izq:
        d = met.sort_values("valor_top", ascending=False)
        colores = [ui.SERIES[0] if x.startswith("Modelo") else ui.GRIS for x in d["metodo"]]
        ui.grafica(ui.barras_h(d.assign(v=d["valor_top"]), "v", "metodo", color=colores, formato=".0%",
                               titulo=f"Valor adoptado capturado en el top {bt['top_global']:,}"))
    with der:
        d = met.sort_values("auc", ascending=False)
        colores = [ui.SERIES[0] if x.startswith("Modelo") else ui.GRIS for x in d["metodo"]]
        fig = ui.barras_h(d, "auc", "metodo", color=colores, formato=".3f",
                          titulo="AUC: qué tan bien ordena los huecos que se llenan")
        ui.grafica(fig)
    st.dataframe(met, hide_index=True, width="stretch", column_config={
        "metodo": "Método", "auc": st.column_config.NumberColumn("AUC", format="%.3f"),
        "precision_top": st.column_config.NumberColumn(f"Precisión top {bt['top_global']:,}", format="%.3f"),
        "valor_top": st.column_config.NumberColumn(f"Valor capturado top {bt['top_global']:,}", format="%.3f"),
        "recall_1": st.column_config.NumberColumn("Acierto top 1 por tienda", format="%.3f")})

    izq, der = st.columns(2)
    with izq:
        tipos = pd.DataFrame(bt["por_tipo"]).sort_values("tasa_adopcion", ascending=False)
        ui.grafica(ui.barras_h(tipos, "tasa_adopcion", "tipo", formato=".1%",
                               titulo="Tasa de adopción según el tipo de hueco"))
    with der:
        s = bt["simulador"]
        st.markdown("**Validación del simulador**")
        st.write(f"De {s['pares']:,} oportunidades accionables que sí se adoptaron, {ui.pct(s['dentro_rango'])} "
                 f"vendió dentro del rango conservador a optimista, {ui.pct(s['debajo'])} por debajo y "
                 f"{ui.pct(s['encima'])} por encima.")
        st.write(f"En total vendieron {ui.num(s['real_semanal'])} por semana después de adoptar; el simulador "
                 f"estimaba {ui.num(s['estimado_bajo'])} a {ui.num(s['estimado_alto'])} "
                 f"(medio {ui.num(s['estimado_medio'])}).")

st.subheader("Qué usa el modelo")
izq, der = st.columns([3, 2])
with izq:
    imp = ui.consulta("SELECT * FROM importancias ORDER BY importancia DESC LIMIT 12")
    nombres = ui.nombres_arquetipos()
    imp["variable"] = imp["variable"].map(
        lambda v: ui.NOMBRES_VARIABLES.get(v, f"Peso del arquetipo {nombres.get(int(v[1:]), v)}"
                                           if v[:1] == "a" and v[1:].isdigit() else v))
    ui.grafica(ui.barras_h(imp, "importancia", "variable", formato=".1%",
                           titulo="Importancia de variables (ganancia)"))
with der:
    st.markdown("**Arquetipos**")
    arq = runs[runs["tipo"] == "arquetipos"][["version", "datos_hasta", "valor_retador", "activo"]]
    st.dataframe(arq.sort_values("version", ascending=False), hide_index=True, width="stretch",
                 column_config={"version": "Versión",
                                "datos_hasta": st.column_config.DateColumn("Datos hasta", format="DD/MM/YYYY"),
                                "valor_retador": st.column_config.NumberColumn("Error de reconstrucción",
                                                                               format="%.2f"),
                                "activo": "Activo"})
    st.caption("Se reajustan cada 4 semanas partiendo de los anteriores (arranque en caliente), así los "
               "arquetipos no cambian de orden ni de nombre de golpe.")
