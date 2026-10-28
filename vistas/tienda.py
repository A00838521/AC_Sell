import pandas as pd
import streamlit as st

from arca import simulador, ui

ui.exigir_datos()
ui.encabezado("Ficha de tienda")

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

arquetipo = t["arquetipo_nombre"] if isinstance(t["arquetipo_nombre"], str) else "Sin perfil"
st.markdown(f":red-badge[:material/category: {arquetipo} · {ui.pct(t['peso_dom'])} de su mezcla] "
            f":gray-badge[:material/handshake: {t['relacion']}]")
st.caption(f"Canal {t['channel'].capitalize()} · tamaño {str(t['size']).capitalize()} · zona {t['zone_d']} · "
           f"territorio {t['territory_d']} · CP {t['postal_code_prefix']}xx · "
           f"{int(t['semanas_v'])} de las últimas 13 semanas con datos")
c = st.columns(4)
c[0].metric("Participación Arca", ui.pct(t["share_ac"]), border=True,
            help=f"Ajustada hacia sus gemelas: {ui.pct(t['share_ac_aj'])}. Gemelas: {ui.pct(t['share_gemelas'])}.")
c[1].metric("Tendencia", ui.num(t["tendencia_rel"], 2), border=True,
            help="Venta Arca de las últimas 4 semanas contra las 9 anteriores, dividida entre la tendencia "
                 "nacional. Mayor a 1 crece más que el resto.")
c[2].metric("Venta semanal", ui.corto(t["rev_sem"]), border=True, help="Todas las marcas, promedio de 13 semanas")
c[3].metric("Venta Arca semanal", ui.corto(t["rev_ac_sem"]), border=True)

izq, der = st.columns([2, 3])
with izq:
    pesos = pd.DataFrame({"arquetipo": list(nombres.values()), "peso": [t.get(f"a{k}") for k in nombres]})
    ui.grafica(ui.barras_h(pesos, "peso", "arquetipo", formato=".0%", alto=320, titulo="Mezcla de arquetipos"))
with der:
    venta = ui.consulta("""
        WITH s AS (SELECT DISTINCT year_week FROM venta_semana),
        v AS (SELECT year_week, coalesce(arca, 0) AS arca, coalesce(competencia, 0) AS competencia
              FROM venta_semana WHERE store_id = ?)
        SELECT s.year_week, v.arca, v.competencia FROM s LEFT JOIN v USING (year_week) ORDER BY 1""", [tienda_id])
    ui.grafica(ui.lineas(venta, "year_week", {"arca": "Arca", "competencia": "Competencia"},
                         "Venta semanal en las categorías de Arca (huecos: no reportó)"))

st.subheader("Oportunidades", anchor=False)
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
vista = acc if st.toggle("Solo accionables", value=True) else opps
st.dataframe(
    vista[["category", "tipo", "accion", "actual", "potencial", "brecha", "confianza", "skus"]]
        .assign(tipo=vista["tipo"].map(ui.tipo_corto), skus=vista["skus"].fillna(""))
        .round({"actual": 1, "potencial": 1, "brecha": 1}),
    hide_index=True, width="stretch",
    column_config={"category": "Categoría", "tipo": "Tipo", "accion": "Acción sugerida",
                   "actual": st.column_config.NumberColumn("Venta Arca semanal", format="localized"),
                   "potencial": st.column_config.NumberColumn("Potencial semanal", format="localized"),
                   "brecha": st.column_config.NumberColumn("Brecha semanal", format="localized"),
                   "confianza": st.column_config.ProgressColumn("Confianza", min_value=0, max_value=1,
                                                                format="%.2f"),
                   "skus": "SKU sugeridos"})

with st.expander("Tiendas gemelas"):
    st.caption("Las tiendas más parecidas por mezcla de arquetipos, tamaño y venta. Son la referencia del "
               "potencial y de los SKU sugeridos.")
    gem = ui.consulta("""
        SELECT g.orden, g.gemela, p.territory_d, p.size, p.arquetipo_nombre, p.relacion, p.share_ac, p.rev_sem
        FROM gemelas g JOIN perfil_tienda p ON p.store_id = g.gemela
        WHERE g.store_id = ? ORDER BY g.orden""", [tienda_id])
    st.dataframe(gem.round({"rev_sem": 0}), hide_index=True, width="stretch",
                 column_config={"orden": "#", "gemela": "Tienda", "territory_d": "Territorio", "size": "Tamaño",
                                "arquetipo_nombre": "Arquetipo", "relacion": "Relación con Arca",
                                "share_ac": st.column_config.ProgressColumn("Participación Arca", min_value=0,
                                                                            max_value=1, format="percent"),
                                "rev_sem": st.column_config.NumberColumn("Venta semanal", format="localized")})
