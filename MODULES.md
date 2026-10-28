# Inventario funcional del proyecto AC_Sell

Este documento describe **todas las carpetas y archivos relevantes del
repositorio**, qué hace cada uno, si es código fuente o un artefacto generado,
y qué proceso lo produce o consume.

## 1. Resumen del sistema

AC_Sell es un dashboard de Streamlit para detectar oportunidades comerciales
de Arca Continental en tiendas y categorías. Recibe información semanal de
sell-in y sell-out, calcula perfiles de tienda, encuentra tiendas similares,
estima el potencial de venta y recomienda acciones y SKU.

El flujo general es:

```text
Datos de entrada
    ↓
scripts/inicializar.py o vistas/carga.py
    ↓
arca/ingesta.py → Parquet por semana + agregados DuckDB
    ↓
arca/features.py
    ↓
arca/perfiles.py → arquetipos, perfiles, gemelas y relación con Arca
    ↓
arca/oportunidades.py → potencial, brechas, acciones y SKU
    ↓
arca/simulador.py y arca/evaluacion.py
    ↓
arca/pipeline.py → modelos versionados y copia publicada
    ↓
app.py + vistas/ → dashboard
```

## 2. Estado de generación de los archivos

| Marca | Significado |
|---|---|
| **Fuente** | Archivo escrito manualmente o parte del código del proyecto. |
| **Generado** | El código del proyecto lo crea o actualiza automáticamente. |
| **Entrada externa** | Proviene del reto o de un sistema externo y debe existir para inicializar el proyecto. |
| **Artefacto publicado** | Resultado generado que se conserva para poder consultar el dashboard sin regenerar toda la base. |
| **Entorno local** | Archivo o carpeta creada por la máquina o el sistema operativo, no parte de la lógica del proyecto. |

## 3. Archivos de la raíz

### [`app.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre/RETO/AC_Sell/app.py)

**Tipo:** Fuente.

Punto de entrada del dashboard. Configura el título, el ícono, el layout
ancho y registra las seis páginas de Streamlit:

- Resumen.
- Perfiles.
- Tienda.
- Oportunidades.
- Modelos.
- Carga semanal.

No calcula modelos ni procesa datos directamente; delega esas responsabilidades
a `arca/` y `vistas/`.

### [`MODULES.md`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre/RETO/AC_Sell/MODULES.md)

**Tipo:** Documentación mantenida manualmente.

Es este inventario funcional del repositorio. No lo genera ningún script.

### [`README.md`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre/RETO/AC_Sell/README.md)

**Tipo:** Documentación mantenida manualmente.

Explica la instalación, la ejecución del dashboard, la inicialización de la
base, la demo semanal, la estructura de carpetas y las restricciones de
DuckDB. También aclara que la base completa y los modelos se regeneran.

### [`PROPUESTA_MVP.md`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre/RETO/AC_Sell/PROPUESTA_MVP.md)

**Tipo:** Documentación de diseño mantenida manualmente.

Describe la idea del MVP, la arquitectura, los supuestos analíticos, el
backtest, los modelos, la lógica de oportunidades y el flujo semanal. Sirve
como documento conceptual para entender por qué existe cada parte del sistema.

### [`requirements.txt`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre/RETO/AC_Sell/requirements.txt)

**Tipo:** Fuente de configuración.

Lista las dependencias de Python:

- `duckdb`: base analítica local.
- `pandas`, `numpy`, `scipy`, `pyarrow`: manipulación y almacenamiento de
  datos.
- `scikit-learn`: NMF, vecinos cercanos y KMeans.
- `lightgbm`: modelo de potencial cuantílico.
- `streamlit`: dashboard.
- `plotly`: gráficas.
- `joblib`: serialización de modelos.

No se genera automáticamente. Se usa para crear o reproducir el entorno
Python.

## 4. Carpeta `arca/`: lógica de negocio

Todos los archivos de esta carpeta son **fuente**. El código de `pipeline.py`,
`vistas/carga.py` y los scripts los importan y ejecutan; estos módulos no son
generados automáticamente.

### [`arca/__init__.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre/RETO/AC_Sell/arca/__init__.py)

Marca `arca` como paquete Python. Actualmente no contiene lógica de negocio
adicional.

### [`arca/config.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre/RETO/AC_Sell/arca/config.py)

Centraliza rutas y parámetros:

- Rutas de la base, lago Parquet, modelos, demo, assets y publicación.
- Corte inicial y ventanas temporales.
- Número de arquetipos y tiendas gemelas.
- Mínimo de semanas con evidencia.
- Vida media temporal y factor de memoria del perfil.
- Parámetros de simulación, cuantiles y memoria de DuckDB.

Lo consumen prácticamente todos los módulos de procesamiento y la interfaz.

### [`arca/db.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/arca/db.py)

Administra DuckDB:

- Crea el esquema de tablas.
- Abre conexiones normales o de solo lectura.
- Lee y guarda parámetros y estado del pipeline.
- Reemplaza tablas con DataFrames.
- Comprueba si existen tablas.
- Copia las tablas necesarias a `publicado/tablero.duckdb`.

Escribe o actualiza `data/arca.duckdb` cuando se usa la base completa y
`publicado/tablero.duckdb` cuando se publica el resultado.

### [`arca/ingesta.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre/RETO/AC_Sell/arca/ingesta.py)

Procesa los archivos de sell-in y sell-out:

- Valida columnas requeridas.
- Convierte fechas y tipos.
- Elimina duplicados.
- Corrige `ALCHOLICAS` a `ALCOHOLICAS`.
- Reporta fechas inválidas, tiendas, clientes y SKU desconocidos.
- Conserva ventas negativas como posibles devoluciones.
- Guarda un Parquet por semana en `data/lago`.
- Actualiza las tablas agregadas `agg_sellout` y `agg_sellin`.
- Registra la carga en la tabla `cargas`.

Es ejecutado por `pipeline.py`, `scripts/inicializar.py` y
`vistas/carga.py`.

### [`arca/features.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre/RETO/AC_Sell/arca/features.py)

Construye las variables analíticas:

- Ventanas de semanas y pesos por antigüedad.
- Ventas y participación de Arca por tienda.
- Tendencia reciente contra semanas anteriores.
- Variables por tienda-categoría.
- Disponibilidad de Arca por territorio.
- Mezclas de venta por categoría.
- Mezclas ponderadas históricas.
- Encogimiento de valores con poca evidencia hacia una referencia.

Es consumido principalmente por `perfiles.py`, `oportunidades.py`,
`simulador.py` y `evaluacion.py`.

### [`arca/perfiles.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre/RETO/AC_Sell/arca/perfiles.py)

Construye el eje de perfiles de tienda:

- Entrena seis arquetipos mediante NMF sobre la mezcla de categorías.
- Asigna a cada tienda pesos sobre todos los arquetipos.
- Nombra y describe los arquetipos según sus categorías dominantes.
- Mantiene un historial semanal con memoria: el perfil nuevo se combina con
  el perfil anterior.
- Busca las veinte tiendas más parecidas mediante vecinos cercanos.
- Ajusta la participación de Arca usando información de las gemelas.
- Etiqueta la relación con Arca como `Leal`, `Mixta`, `Dominio de competencia`,
  `En crecimiento`, `En riesgo` o `Poca evidencia`.
- Resume el arquetipo dominante para el dashboard.

Escribe principalmente las tablas `perfil_hist`, `arquetipos`, `gemelas`,
`perfil_tienda` y `relacion_hist`.

### [`arca/oportunidades.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/arca/oportunidades.py)

Calcula el potencial y las oportunidades:

- Une datos de tienda, categoría, gemelas, territorio, sell-in y perfiles.
- Entrena un LightGBM cuantílico con cuantíl 0.75.
- Compara el modelo retador contra el modelo campeón.
- Estima el potencial y la brecha frente a la venta actual.
- Clasifica huecos como aumento, captura, expansión, baja demanda, perfil de
  tienda, terreno de competencia, no disponible o sin evidencia.
- Define acciones comerciales, confianza, valor a trece semanas y prioridad.
- Sugiere SKU observados en tiendas gemelas y disponibles en el territorio.
- Calcula la importancia de variables.

Genera las tablas `oportunidades`, `opp_skus` e `importancias`.

### [`arca/simulador.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/arca/simulador.py)

Estima el impacto de ejecutar las oportunidades:

- Busca adopciones históricas de categorías.
- Calcula tasas de captura conservadora, media y optimista.
- Simula una rampa de cuatro semanas.
- Proyecta el impacto durante trece semanas.

Produce la tabla `tasas_captura` y resultados temporales usados por las vistas.

### [`arca/evaluacion.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/arca/evaluacion.py)

Evalúa si las recomendaciones funcionan:

- Detecta nuevas adopciones de Arca.
- Mide cuántas estaban en el top tres de recomendaciones.
- Compara contra popularidad, gemelas, KMeans y grupos por canal-tamaño-zona.
- Ejecuta el backtest de las trece semanas posteriores al corte.
- Calcula AUC, precisión, valor capturado, recall y validación del simulador.

Escribe métricas semanales en `metricas_semana` y guarda el resultado del
backtest en el estado de DuckDB con la clave `backtest`.

### [`arca/registro.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/arca/registro.py)

Versiona modelos:

- Asigna el siguiente número de versión.
- Guarda objetos serializados con `joblib`.
- Registra fecha, corte, métrica, filas y estado activo en `model_runs`.
- Desactiva el campeón anterior cuando se activa un nuevo modelo.
- Recupera el modelo activo.

Es el generador de los archivos `modelos/*.joblib`.

### [`arca/pipeline.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/arca/pipeline.py)

Orquesta el proceso completo:

- Inicializa o limpia la base.
- Carga catálogos y datos históricos.
- Procesa semanas nuevas.
- Mide recomendaciones anteriores.
- Reajusta arquetipos periódicamente.
- Actualiza perfiles y gemelas.
- Entrena y selecciona modelos.
- Calcula oportunidades, SKU, tasas e importancias.
- Actualiza estados y publica la copia del tablero.

Es llamado por `scripts/inicializar.py` y `vistas/carga.py`.

### [`arca/ui.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/arca/ui.py)

Contiene utilidades compartidas del dashboard:

- Conexión normal o de solo lectura.
- Consultas con caché.
- Validación de que existan datos procesados.
- Lectura del corte, modelos y tasas.
- Encabezados, colores, filtros y gráficas Plotly.
- Formateo de números, porcentajes y valores compactos.

Es consumido por todas las vistas de `vistas/`.

## 5. Carpeta `vistas/`: páginas del dashboard

Los archivos de esta carpeta son **fuente** y son cargados por `app.py`.
Streamlit ejecuta la vista seleccionada y esta consulta las tablas producidas
por `arca/`.

### [`vistas/resumen.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/vistas/resumen.py)

Página principal. Muestra tiendas con evidencia, participación de Arca,
número de oportunidades, valor estimado, venta semanal, valor por tipo de
oportunidad y las recomendaciones prioritarias.

### [`vistas/perfiles.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/vistas/perfiles.py)

Visualiza los arquetipos, la distribución de tiendas, la relación con Arca,
la mezcla de perfiles por territorio y los cambios de arquetipo o relación
entre cargas.

### [`vistas/tienda.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/vistas/tienda.py)

Presenta la ficha individual de una tienda:

- Perfil y arquetipo.
- Relación con Arca.
- Participación, tendencia y ventas.
- Mezcla de arquetipos.
- Historial semanal.
- Oportunidades y SKU.
- Tiendas gemelas.
- Impacto simulado por escenario.

### [`vistas/oportunidades.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/vistas/oportunidades.py)

Permite filtrar oportunidades por zona, territorio, categoría, tipo, arquetipo
y relación. También muestra brechas, valor estimado, tabla descargable CSV y
un simulador para un conjunto de oportunidades o una tienda.

### [`vistas/modelos.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/vistas/modelos.py)

Muestra:

- Modelo de potencial activo.
- Versiones entrenadas.
- Comparación campeón-retador.
- Aciertos acumulados.
- Backtest.
- Comparación contra métodos alternativos.
- Importancia de variables.

### [`vistas/carga.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/vistas/carga.py)

Gestiona la operación semanal:

- Reinicia o crea la base.
- Carga semanas de la demo.
- Recibe archivos CSV, CSV.GZ o Parquet.
- Valida archivos antes de guardarlos.
- Ejecuta el pipeline.
- Muestra historial de cargas.
- Permite ajustar la memoria del modelo y reiniciar la demo.

Es la vista que conecta las acciones del usuario con `ingesta.py` y
`pipeline.py`.

### `vistas/.DS_Store`

**Tipo:** Entorno local.

Archivo auxiliar generado por macOS para guardar metadatos de carpetas. No
participa en el dashboard, el procesamiento ni los modelos. No tiene un
generador dentro del proyecto.

## 6. Carpeta `scripts/`: procesos de preparación

### [`scripts/inicializar.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/scripts/inicializar.py)

**Tipo:** Fuente ejecutable.

Inicializa el proyecto completo:

1. Prepara los archivos semanales de la demo.
2. Crea la base con historia hasta `CORTE_INICIAL`.
3. Carga catálogos, sell-in y sell-out.
4. Entrena los modelos iniciales.
5. Ejecuta el backtest.
6. Publica el tablero.

Genera o actualiza `data/`, `modelos/`, `demo_semanas/` y
`publicado/tablero.duckdb` a través de los módulos de `arca/`.

### [`scripts/preparar_demo.py`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/scripts/preparar_demo.py)

**Tipo:** Fuente ejecutable.

Lee las semanas posteriores al corte inicial desde los Parquet fuente y crea
una carpeta por semana en `demo_semanas/`, con:

- `sellout_<fecha>.csv.gz`
- `sellin_<fecha>.csv.gz`

Se ejecuta directamente o como parte de `scripts/inicializar.py`. No entrena
modelos.

## 7. Carpeta `assets/`: recursos gráficos

### [`assets/logo_arca.svg`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/assets/logo_arca.svg)

**Tipo:** Recurso estático, fuente.

Logo mostrado en los encabezados del dashboard por `arca/ui.py`.

### [`assets/icono_arca.svg`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/assets/icono_arca.svg)

**Tipo:** Recurso estático, fuente.

Ícono usado como `page_icon` en `app.py` y en la pestaña del navegador.

Estos archivos no son generados por Python. Se conservan como recursos de
diseño.

## 8. Carpeta `data/`: datos locales y resultados analíticos

Esta carpeta contiene datos de trabajo. Parte de ella se genera al inicializar
o cargar semanas; otra parte depende de archivos externos que no están en este
repositorio.

### `data/arca.duckdb`

**Tipo:** Generado automáticamente; no está presente actualmente en el
inventario del repositorio.

Es la base completa de trabajo. La crea `arca/db.py` y la inicializa
`arca/pipeline.py`. Contiene catálogos, agregados, historial de perfiles,
oportunidades, modelos y estados. Se usa cuando el dashboard puede escribir.

### `data/arca.duckdb.wal`

**Tipo:** Generado temporalmente por DuckDB.

Es el archivo de log de escritura de la base. Puede aparecer mientras la base
está abierta y se elimina al reinicializar según `pipeline.py`.

### `data/lago/`

**Tipo:** Generado automáticamente por `arca/ingesta.py`.

Es el almacenamiento limpio por semana. Cada archivo se nombra con la fecha
del lunes de la semana:

```text
data/lago/sellout/YYYY-MM-DD.parquet
data/lago/sellin/YYYY-MM-DD.parquet
```

#### `data/lago/sellout/*.parquet`

Contiene el sell-out limpio de una semana. `ingesta.py` lo crea desde el
archivo recibido, elimina duplicados y luego lo usa para actualizar
`agg_sellout`.

#### `data/lago/sellin/*.parquet`

Contiene el sell-in limpio de una semana. `ingesta.py` lo crea y lo usa para
actualizar `agg_sellin`.

Los archivos presentes cubren desde diciembre de 2024 hasta octubre de 2025.
La lista concreta de fechas puede cambiar cuando se cargan o reemplazan
semanas.

### `data/subidas/`

**Tipo:** Generado por la interfaz cuando el usuario sube archivos.

`vistas/carga.py` guarda aquí los archivos CSV, CSV.GZ o Parquet subidos para
validarlos y procesarlos. No se crea hasta que el usuario utiliza el cargador.

### [`data/backtest.json`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/data/backtest.json)

**Tipo:** Artefacto de resultados; el archivo está presente, pero su escritura
no está implementada en el código actual.

Contiene un snapshot del backtest con el corte, las semanas evaluadas, las
tiendas y huecos analizados, las métricas de los métodos comparados, las tasas
por tipo de hueco y la validación del simulador. Su contenido corresponde a
la información que calcula `arca/evaluacion.py`.

Sin embargo, el código actual guarda el resultado como JSON dentro del estado
de DuckDB con la clave `backtest`; `vistas/modelos.py` lo lee desde allí. No
existe en el repositorio una instrucción que escriba específicamente
`data/backtest.json`. Por eso este archivo debe considerarse una exportación o
resultado auxiliar conservado de una ejecución anterior, no un archivo que se
regenere automáticamente por el flujo actual.

### `data/.DS_Store`

**Tipo:** Entorno local.

Metadato de macOS. No tiene uso en el proyecto ni lo genera ningún script.

## 9. Carpeta `demo_semanas/`: entradas para la demostración

**Tipo:** Generado automáticamente por `scripts/preparar_demo.py`.

Cada subcarpeta representa una semana futura respecto a la historia inicial:

```text
demo_semanas/YYYY-MM-DD/sellout_YYYY-MM-DD.csv.gz
demo_semanas/YYYY-MM-DD/sellin_YYYY-MM-DD.csv.gz
```

Estos archivos simulan los archivos que Arca enviaría semanalmente. La vista
`vistas/carga.py` los ofrece en orden y, al cargar uno, lo pasa por validación,
ingesta y procesamiento.

Si un archivo ya existe, `preparar_demo.py` no lo reemplaza. El pipeline borra
`data/lago` y `modelos` al reinicializar, pero no borra automáticamente
`demo_semanas`; por eso las carpetas de demo pueden mantenerse entre
ejecuciones.

## 10. Carpeta `modelos/`: modelos serializados

**Tipo:** Generado automáticamente por `arca/registro.py`.

Los archivos `.joblib` contienen modelos entrenados y sus atributos auxiliares.
El nombre sigue el patrón `<tipo>_v<versión>.joblib`.

### `modelos/arquetipos_v*.joblib`

Modelos NMF entrenados por `arca/perfiles.py`. Representan los arquetipos de
mezcla de categorías y se reutilizan para actualizar perfiles con continuidad.

Se crean cuando `pipeline.py` reajusta los arquetipos, normalmente al
principio o después del intervalo configurado de reajuste.

### `modelos/potencial_v*.joblib`

Modelos LightGBM cuantílicos entrenados por `arca/oportunidades.py`. Estiman
la venta potencial de Arca por tienda y categoría.

Se crea una versión retadora en cada procesamiento con datos nuevos. Se marca
como activa solo si su pérdida pinball no es peor que la del campeón.

Los archivos actuales `arquetipos_v1`, `arquetipos_v2` y
`potencial_v1` a `potencial_v5` son resultados de ejecuciones anteriores.
El registro de cuál está activo se encuentra en la tabla `model_runs` de la
base publicada o de la base completa.

## 11. Carpeta `publicado/`: copia distribuible del tablero

### [`publicado/tablero.duckdb`](C:/Users/Daniela%20Herrera/Desktop/7mo%20Semestre%20RETO/AC_Sell/publicado/tablero.duckdb)

**Tipo:** Artefacto publicado generado por `arca/db.py`.

`db.publicar()` crea primero una base temporal, copia las tablas que lee el
dashboard y reemplaza el archivo final. Incluye resultados como:

- Estado y parámetros.
- Historial de cargas.
- Versiones de modelos.
- Métricas semanales.
- Arquetipos y perfiles.
- Gemelas.
- Oportunidades y SKU.
- Tasas de captura.
- Importancias.
- Venta semanal.

Su propósito es permitir que un clon del proyecto abra el dashboard en modo
solo lectura aun cuando no tenga la base completa ni los datos originales del
reto. Se actualiza al finalizar `pipeline.procesar()` y durante la
inicialización.

## 12. Carpeta `.venv/`

**Tipo:** Entorno local de Python; no es lógica del proyecto.

Es el entorno virtual usado para instalar las dependencias de
`requirements.txt`. Puede ser creado con:

```text
python -m venv .venv
```

No contiene código de negocio que deba documentarse ni debe considerarse un
artefacto reproducible del sistema. El código fuente usa sus paquetes, pero la
carpeta puede recrearse desde `requirements.txt`.

## 13. Archivos externos necesarios

La configuración apunta a una carpeta externa:

```text
../parquet/limpio/
```

Esta ruta se define en `arca/config.py` como `FUENTE`. `scripts/inicializar.py`
espera allí, entre otros, archivos de catálogos y:

- `sellout_semanal.parquet`
- `sellin_semanal.parquet`
- Catálogo de tiendas.
- Catálogo de productos de sell-out.
- Catálogo de productos de sell-in.

Estos archivos no forman parte del repositorio actual. Son **entradas
externas** de la entrega de datos. El sistema los lee para crear la base
completa y las semanas de demostración.

## 14. Qué se genera en una ejecución completa

### Al ejecutar `scripts/inicializar.py`

1. `scripts/preparar_demo.py` crea o conserva `demo_semanas/`.
2. `pipeline.inicializar()` limpia la base de trabajo, el lago y los modelos.
3. `ingesta.py` crea los Parquet históricos en `data/lago/`.
4. `db.py` crea `data/arca.duckdb`.
5. `registro.py` guarda modelos NMF y LightGBM en `modelos/`.
6. `evaluacion.py` calcula el backtest.
7. `db.publicar()` reemplaza `publicado/tablero.duckdb`.

### Al cargar una semana desde `vistas/carga.py`

1. El archivo de demo o subido se valida.
2. El archivo subido se guarda temporalmente en `data/subidas/`.
3. `ingesta.py` crea o reemplaza el Parquet de esa semana.
4. Se actualizan los agregados DuckDB.
5. `pipeline.procesar()` recalcula perfiles, gemelas, oportunidades, tasas y
   métricas.
6. `registro.py` puede crear una nueva versión de modelo.
7. `db.publicar()` actualiza `publicado/tablero.duckdb`.

## 15. Archivos que no deben confundirse con código del proyecto

- `.git/`: metadatos e historial de Git.
- `.venv/`: entorno virtual local.
- `data/.DS_Store` y `vistas/.DS_Store`: metadatos del sistema operativo.
- `data/arca.duckdb.wal`: log temporal de DuckDB.
- Archivos Parquet y CSV.GZ: datos de trabajo o demo, no módulos Python.
- Archivos `.joblib`: modelos serializados, no scripts ejecutables.
