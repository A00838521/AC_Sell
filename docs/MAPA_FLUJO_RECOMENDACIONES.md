# Mapa de flujo para generar recomendaciones

Este documento describe cómo AC_Sell transforma los datos de sell-in y
sell-out en recomendaciones comerciales para cada tienda.

## Flujo general

```text
Datos limpios
    ↓
Features confiables
    ↓
Perfil y tiendas gemelas
    ↓
Potencial estimado
    ↓
Brecha calculada
    ↓
Oportunidad clasificada
    ↓
Acción + SKU
    ↓
Prioridad + impacto
    ↓
Validación histórica
    ↓
Dashboard
```

## Archivos, modelos y algoritmos por etapa

| Etapa | Archivo principal | Archivos relacionados | Algoritmo, modelo o método |
|---|---|---|---|
| **Datos limpios** | [`arca/ingesta.py`](arca/ingesta.py) | [`vistas/carga.py`](vistas/carga.py), [`arca/config.py`](arca/config.py) | Validación basada en reglas, conversión de tipos, detección de duplicados, validación referencial contra catálogos y normalización de categorías. |
| **Features confiables** | [`arca/features.py`](arca/features.py) | [`arca/db.py`](arca/db.py) | Agregaciones SQL en DuckDB, ventanas temporales, ponderación por antigüedad, tendencias, participaciones y *shrinkage* hacia referencias de tiendas gemelas. |
| **Perfil y tiendas gemelas** | [`arca/perfiles.py`](arca/perfiles.py) | [`arca/features.py`](arca/features.py), [`vistas/perfiles.py`](vistas/perfiles.py), [`vistas/tienda.py`](vistas/tienda.py) | **NMF** para arquetipos; actualización con memoria exponencial; **Nearest Neighbors** para encontrar tiendas gemelas; reglas de negocio para etiquetar la relación con Arca. |
| **Potencial estimado** | [`arca/oportunidades.py`](arca/oportunidades.py) | [`arca/registro.py`](arca/registro.py) | **LightGBM Regressor cuantílico**, con cuantíl `q = 0.75`, para estimar el potencial de venta de Arca. El modelo se versiona con `joblib`. |
| **Brecha calculada** | [`arca/oportunidades.py`](arca/oportunidades.py) | [`arca/features.py`](arca/features.py), [`arca/perfiles.py`](arca/perfiles.py) | Regla matemática: `brecha = potencial estimado - venta actual de Arca`. Se ajusta considerando evidencia, historial y comportamiento de tiendas gemelas. |
| **Oportunidad clasificada** | [`arca/oportunidades.py`](arca/oportunidades.py) | [`vistas/oportunidades.py`](vistas/oportunidades.py) | Clasificador basado en reglas y cascada de decisión: evidencia disponible, brecha, competencia, presencia territorial y desempeño de gemelas. |
| **Acción + SKU** | [`arca/oportunidades.py`](arca/oportunidades.py) | [`vistas/oportunidades.py`](vistas/oportunidades.py), [`vistas/tienda.py`](vistas/tienda.py) | Motor de reglas comerciales para definir la acción. Recomendación de SKU mediante similitud de tiendas gemelas, productos observados y disponibilidad de Arca en el territorio. |
| **Prioridad + impacto** | [`arca/simulador.py`](arca/simulador.py) | [`arca/oportunidades.py`](arca/oportunidades.py) | Tasas de captura históricas en escenarios conservador, medio y optimista; simulación de adopción con rampa de cuatro semanas y proyección de trece semanas. |
| **Validación histórica** | [`arca/evaluacion.py`](arca/evaluacion.py) | [`arca/registro.py`](arca/registro.py), [`vistas/modelos.py`](vistas/modelos.py) | Backtesting temporal, pérdida **pinball** para comparar campeón contra retador, precisión, recall, AUC y comparación contra popularidad, gemelas, **KMeans** y segmentaciones simples. |
| **Dashboard** | [`app.py`](app.py) | [`arca/ui.py`](arca/ui.py), carpeta [`vistas/`](vistas/) | No entrena modelos. Utiliza consultas DuckDB, caché de Streamlit, filtros y visualizaciones Plotly para mostrar los resultados. |

## Flujo de modelos principales

```text
Reglas de limpieza
        ↓
Agregaciones y ventanas temporales
        ↓
NMF → arquetipos de tiendas
        ↓
Nearest Neighbors → tiendas gemelas
        ↓
LightGBM cuantílico → potencial
        ↓
Reglas de negocio → tipo de oportunidad y acción
        ↓
Historial de adopción → impacto esperado
        ↓
Backtesting + pinball loss → validación del modelo
```

## Rol del pipeline

El archivo [`arca/pipeline.py`](arca/pipeline.py) coordina la ejecución de
las etapas:

```text
ingesta
    → features
    → perfiles
    → tiendas gemelas
    → modelo de potencial
    → oportunidades
    → simulación
    → evaluación
    → publicación
```

Los resultados se almacenan en DuckDB y se publican en
`publicado/tablero.duckdb` para que el dashboard los consulte.
