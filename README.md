# MVP Arca: oportunidades en punto de venta

Prototipo de dashboard que recibe el sell-in y el sell-out semanal, clasifica tiendas por perfil y recomienda acciones por tienda y categoría. La idea completa, la arquitectura y la lógica están en PROPUESTA_MVP.md.

## Requisitos

Python 3.11 o mayor. Para ver el dashboard basta con lo que está en el repositorio. Para crear la base completa y cargar semanas hace falta la carpeta parquet/limpio del reto (se genera en la Entrega 1). La carpeta mvp_arca debe estar dentro de la carpeta del reto, junto a parquet. Si está en otro lugar, hay que cambiar FUENTE en arca/config.py.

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

## Ver el dashboard recién clonado

El repositorio trae publicado/tablero.duckdb, una copia de consulta con los resultados (unos 25 MB). Si no existe data/arca.duckdb, el dashboard abre esa copia en modo de solo consulta: se ven todas las páginas, pero no se pueden cargar semanas.

## Crear la base completa

```
.venv/bin/python scripts/inicializar.py
```

Este script separa las semanas 41 a 53 en archivos semanales dentro de demo_semanas y crea la base con la historia hasta el 29/09/2025 (semana 40). Luego entrena los modelos y corre el backtest. Tarda unos 2 minutos y ocupa cerca de 1 GB entre data, demo_semanas y modelos.

## Correr el dashboard

```
.venv/bin/streamlit run app.py
```

Se abre en http://localhost:8501.

## Repositorio

La base completa (data/arca.duckdb pasa de 100 MB), el lago de parquet, las versiones de modelos y las semanas de la demo no se suben: están en .gitignore y se regeneran con scripts/inicializar.py. Cada vez que se procesa una semana se actualiza publicado/tablero.duckdb. Para que el repositorio muestre los resultados más recientes hay que hacer commit de ese archivo.

## Demo

En Carga semanal, el botón Cargar y procesar sube la siguiente semana de la demo como si la mandara Arca. Cada semana tarda unos 25 segundos. Después de cada carga cambian las páginas Perfiles, Oportunidades y Modelos (aciertos y versiones). También se pueden subir archivos propios con las columnas de reto_sellout_semanal_mx y reto_sellin_semanal_mx, en CSV, CSV.GZ o Parquet. Reiniciar demo regresa todo a la semana 40.

**Importante.** DuckDB solo deja que un proceso escriba en la base. Antes de correr scripts/inicializar.py hay que cerrar el dashboard.

## Estructura

```
app.py              navegación de Streamlit
vistas/             una página por archivo
arca/               lógica: ingesta, features, perfiles, oportunidades, simulador, evaluacion, registro, pipeline
assets/             logo de Arca Continental
.streamlit/         tema en rojo y blanco
publicado/          tablero.duckdb, copia de consulta que sí va en el repositorio
scripts/            inicializar.py y preparar_demo.py
data/               arca.duckdb, lago de parquet por semana y subidas (no se sube)
modelos/            versiones de modelos en joblib (no se sube)
demo_semanas/       archivos semanales para la demo (no se sube)
```
