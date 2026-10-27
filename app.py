import streamlit as st

st.set_page_config(page_title="Arca · Oportunidades en punto de venta", page_icon=":material/storefront:",
                   layout="wide")

paginas = [
    st.Page("vistas/resumen.py", title="Resumen", icon=":material/dashboard:", default=True),
    st.Page("vistas/carga.py", title="Carga semanal", icon=":material/upload_file:"),
    st.Page("vistas/perfiles.py", title="Perfiles de tienda", icon=":material/category:"),
    st.Page("vistas/tienda.py", title="Ficha de tienda", icon=":material/store:"),
    st.Page("vistas/oportunidades.py", title="Oportunidades y simulador", icon=":material/trending_up:"),
    st.Page("vistas/modelos.py", title="Modelos", icon=":material/model_training:"),
]
st.navigation(paginas).run()
