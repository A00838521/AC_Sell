"""Utilidades compartidas por las vistas de Streamlit: conexión, consultas con caché y estilo de gráficas."""
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from . import config, db, simulador

SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
GRIS = "#8a8984"
TEXTO = "#0b0b0b"
TEXTO_2 = "#52514e"
REJILLA = "#e8e7e3"
AZULES = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
COLOR_TIPO = {"Oportunidad · aumento": SERIES[0], "Oportunidad · captura": SERIES[1],
              "Oportunidad · expansión": SERIES[2]}

NOMBRES_VARIABLES = {
    "log_prom_gem_ac": "Venta Arca de las gemelas", "pct_gem_ac": "% gemelas que venden Arca",
    "pct_gem_cat": "% gemelas que venden la categoría", "log_rev_no_ac": "Tamaño de la tienda (venta no Arca)",
    "category": "Categoría", "log_rev_terceros": "Venta de competencia en la categoría",
    "pct_si_terr": "Cobertura de sell-in en el territorio", "zone_d": "Zona", "size": "Tamaño",
    "channel": "Canal", "sem_terceros": "Semanas con venta de competencia", "semanas_v": "Semanas observadas (13)",
    "semanas_obs": "Semanas observadas (total)", "tamano_ord": "Tamaño (orden)",
}


@st.cache_resource
def conexion():
    con = db.conectar()
    db.crear_esquema(con)
    return con


def cursor():
    return conexion().cursor()


def marca():
    return db.leer_estado(cursor(), "procesado_en", "")


@st.cache_data(show_spinner=False, max_entries=300)
def _consulta(sql, params, version):
    if params and params[0] == "__dict__":
        params = dict(params[1])
    elif params:
        params = list(params)
    return cursor().execute(sql, params or None).df()


def consulta(sql, params=None):
    if isinstance(params, dict):
        clave = ("__dict__", tuple(sorted(params.items())))
    else:
        clave = tuple(params) if params else None
    return _consulta(sql, clave, marca())


def listo():
    if not config.BD.exists():
        return False
    return db.leer_estado(cursor(), "ultimo_corte") is not None


def exigir_datos():
    if not listo():
        st.warning("Todavía no hay datos procesados. Corre primero:  .venv/bin/python scripts/inicializar.py  "
                   "o usa Reiniciar demo en la página Carga semanal.")
        st.stop()


def corte():
    return pd.to_datetime(db.leer_estado(cursor(), "ultimo_corte")).date()


def tasas():
    return simulador.resumen_tasas(consulta("SELECT * FROM tasas_captura"))


def backtest():
    if config.BACKTEST.exists():
        return json.loads(config.BACKTEST.read_text())
    return None


def nombres_arquetipos():
    df = consulta("SELECT arquetipo, nombre FROM arquetipos ORDER BY arquetipo")
    return dict(zip(df["arquetipo"], df["nombre"]))


def color_arquetipo(k):
    return SERIES[int(k) % len(SERIES)]


def estilo(fig, alto=320, leyenda=True, titulo=None, leyenda_abajo=False):
    arriba = (40 if titulo else 8) + (28 if leyenda and not leyenda_abajo else 0)
    fig.update_layout(
        height=alto, margin=dict(l=8, r=24, t=arriba, b=8),
        title=dict(text=titulo, font=dict(size=14, color=TEXTO), x=0, xanchor="left", xref="paper",
                   y=1, yanchor="top", yref="container", pad=dict(t=10)) if titulo else None,
        font=dict(color=TEXTO_2, size=12), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        hovermode="closest", showlegend=leyenda, barcornerradius=4, bargap=0.25,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title=None),
        hoverlabel=dict(bgcolor="#ffffff", bordercolor=REJILLA, font=dict(color=TEXTO)),
    )
    if leyenda_abajo:
        fig.update_layout(legend=dict(yanchor="top", y=-0.08))
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor=REJILLA, ticks="", title=None, automargin=True)
    fig.update_yaxes(gridcolor=REJILLA, zeroline=False, linecolor=REJILLA, ticks="", title=None, automargin=True)
    return fig


def grafica(fig):
    st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False})


def barras_h(df, x, y, color=SERIES[0], alto=None, formato=",.3~s", titulo=None):
    fig = go.Figure(go.Bar(x=df[x], y=df[y], orientation="h", marker_color=color,
                           hovertemplate=f"%{{y}}<br>%{{x:{formato}}}<extra></extra>",
                           texttemplate=f"%{{x:{formato}}}", textposition="outside", cliponaxis=False))
    fig.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)")
    fig.update_xaxes(showgrid=True, gridcolor=REJILLA, showticklabels=False,
                     range=[0, float(df[x].max()) * 1.18 if len(df) else 1])
    return estilo(fig, alto or max(220, 28 * len(df) + 60), leyenda=False, titulo=titulo)


def num(valor, decimales=0):
    if valor is None or pd.isna(valor):
        return "—"
    return f"{valor:,.{decimales}f}"


def corto(valor):
    if valor is None or pd.isna(valor):
        return "—"
    if abs(valor) >= 1e6:
        return f"{valor / 1e6:,.1f} M"
    if abs(valor) >= 1e4:
        return f"{valor / 1e3:,.0f} mil"
    return f"{valor:,.0f}"


def pct(valor, decimales=0):
    if valor is None or pd.isna(valor):
        return "—"
    return f"{valor:.{decimales}%}"


def filtros_tienda(prefijo, tiendas, columnas=("zone_d", "territory_d")):
    etiquetas = {"zone_d": "Zona", "territory_d": "Territorio", "category": "Categoría", "tipo": "Tipo",
                 "arquetipo_nombre": "Arquetipo", "relacion": "Relación con Arca", "size": "Tamaño"}
    cols = st.columns(len(columnas))
    seleccion = {}
    for c, col in zip(cols, columnas):
        opciones = sorted(tiendas[col].dropna().unique())
        seleccion[col] = c.multiselect(etiquetas.get(col, col), opciones, key=f"{prefijo}_{col}",
                                       placeholder="Todos")
    mascara = pd.Series(True, index=tiendas.index)
    for col, valores in seleccion.items():
        if valores:
            mascara &= tiendas[col].isin(valores)
    return mascara, seleccion
