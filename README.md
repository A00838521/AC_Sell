# MVP Arca: oportunidades en punto de venta

Prototipo de dashboard que recibe el sell-in y el sell-out semanal, clasifica tiendas por perfil y recomienda acciones por tienda y categoría. La idea completa, la arquitectura y la lógica están en PROPUESTA_MVP.md.

## Requisitos

Python 3.11 o mayor y la carpeta parquet/limpio del reto (se genera en la Entrega 1). La carpeta mvp_arca debe estar dentro de la carpeta del reto, junto a parquet. Si está en otro lugar, hay que cambiar FUENTE en arca/config.py.

## Instalación

Mac o Linux:

```
cd mvp_arca
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Windows:

```
cd mvp_arca
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

## Primera vez

```
.venv/bin/python scripts/inicializar.py
```

Este script separa las semanas 41 a 53 en archivos semanales dentro de demo_semanas y crea la base con la historia hasta el 29/09/2025 (semana 40). Luego entrena los modelos y corre el backtest. Tarda unos 2 minutos y ocupa cerca de 1 GB entre data, demo_semanas y modelos.

## Correr el dashboard

```
.venv/bin/streamlit run app.py
```

Se abre en http://localhost:8501.

## Demo

En Carga semanal, el botón Cargar y procesar sube la siguiente semana de la demo como si la mandara Arca. Cada semana tarda unos 25 segundos. Después de cada carga cambian las páginas Perfiles de tienda, Oportunidades y Modelos (aciertos y versiones). También se pueden subir archivos propios con las columnas de reto_sellout_semanal_mx y reto_sellin_semanal_mx, en CSV, CSV.GZ o Parquet. Reiniciar demo regresa todo a la semana 40.

**Importante.** DuckDB solo deja que un proceso escriba en la base. Antes de correr scripts/inicializar.py hay que cerrar el dashboard.

## Estructura

```
app.py              navegación de Streamlit
vistas/             una página por archivo
arca/               lógica: ingesta, features, perfiles, oportunidades, simulador, evaluacion, registro, pipeline
scripts/            inicializar.py y preparar_demo.py
data/               arca.duckdb, lago de parquet por semana, subidas y backtest.json
modelos/            versiones de modelos (joblib)
demo_semanas/       archivos semanales para la demo
```
