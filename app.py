import streamlit as st

from arca import config

st.set_page_config(page_title="Arca Continental · Oportunidades", page_icon=str(config.ASSETS / "icono_arca.svg"),
                   layout="wide")

paginas = [
    st.Page("vistas/resumen.py", title="Resumen", default=True),
    st.Page("vistas/perfiles.py", title="Perfiles"),
    st.Page("vistas/tienda.py", title="Tienda"),
    st.Page("vistas/oportunidades.py", title="Oportunidades"),
    st.Page("vistas/modelos.py", title="Modelos"),
    st.Page("vistas/carga.py", title="Carga semanal"),
]
st.navigation(paginas, position="top").run()
