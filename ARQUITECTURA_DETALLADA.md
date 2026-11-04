# Arquitectura y lógica completa del MVP

En este documento explicamos el proyecto de punta a punta: de dónde salen los datos, cómo se transforman, qué hace cada modelo, cómo se conectan entre sí y cómo llega todo al dashboard. Las fórmulas, umbrales y nombres son los mismos que usa el código.

## 1. El sistema en un solo árbol

```
SISTEMA DE OPORTUNIDADES EN PUNTO DE VENTA
│
├── ENTRADAS
│   ├── Historia limpia de la Entrega 1 (carpeta parquet/limpio, junto a mvp_arca)
│   │   ├── sellout_semanal ........... lo que cada tienda vende al consumidor, de todas las marcas
│   │   │                                (is_ac indica si el SKU es de Arca)
│   │   ├── sellin_semanal ............ lo que Arca le vende a cada cliente (customer_id = ac_id)
│   │   ├── dim_tiendas ............... canal, tamaño, zona, territorio y prefijo postal de cada tienda
│   │   ├── dim_productos_sellout ..... familia, categoría, compañía, marca y si el SKU es de Arca
│   │   ├── dim_productos_sellin ...... marca, segmento, sabor, envase y contenido de los SKU de Arca
│   │   └── basket_sellout ............ no lo usa el MVP (combos quedan para la fase 2)
│   └── Archivos de cada semana nueva
│       ├── demo_semanas/ ............. semanas posteriores al corte inicial, separadas como las mandaría Arca
│       └── Carga semanal ............. CSV, CSV.GZ o Parquet subidos desde el dashboard
│
├── INGESTA ─────────────────────────── arca/ingesta.py
│   ├── validar ....................... columnas, fechas, duplicados, catálogos, ventas negativas, reemplazos
│   ├── limpiar ....................... reglas de la Entrega 1 (DISTINCT, year_week a fecha, ALCHOLICAS corregido)
│   ├── guardar ....................... un parquet por semana en data/lago/sellout y data/lago/sellin
│   └── agregar ....................... agg_sellout (tienda × categoría × semana)
│                                       agg_sellin (cliente × categoría × semana)
│
├── BASE DE DATOS ───────────────────── DuckDB en data/arca.duckdb
│   ├── hechos agregados .............. agg_sellout, agg_sellin
│   ├── catálogos ..................... dim_tiendas, dim_prod_sellout, dim_prod_sellin, categorias
│   ├── control ....................... cargas, parametros, estado, model_runs, metricas_semana
│   └── resultados .................... perfil_hist, relacion_hist, arquetipos, perfil_tienda, gemelas,
│                                       oportunidades, opp_skus, tasas_captura, importancias, venta_semana
│
├── PROCESO SEMANAL ─────────────────── arca/pipeline.py, función procesar
│   ├── 1  medir aciertos de las recomendaciones anteriores ..... evaluacion
│   ├── 2  reajustar arquetipos cada 4 semanas (NMF) ............ perfiles
│   ├── 3  actualizar el perfil de cada tienda con memoria ...... perfiles
│   ├── 4  armar variables y encontrar tiendas gemelas (kNN) .... features, perfiles, oportunidades
│   ├── 5  etiquetar la relación de cada tienda con Arca ........ perfiles
│   ├── 6  entrenar retador y compararlo contra el campeón ...... oportunidades (LightGBM), registro
│   ├── 7  potencial, brecha, tipo, acción y prioridad .......... oportunidades
│   ├── 8  SKU sugeridos ......................................... oportunidades
│   ├── 9  tasas de captura del simulador ........................ simulador
│   ├── 10 importancia de variables y venta semanal por tienda
│   └── 11 publicar la copia de consulta ......................... db
│
├── MODELOS GUARDADOS ───────────────── modelos/*.joblib y tabla model_runs
│   ├── arquetipos_vN ................. NMF con 6 arquetipos
│   └── potencial_vN .................. LightGBM cuantílico (percentil 75)
│
├── VALIDACIÓN ──────────────────────── arca/evaluacion.py
│   ├── backtest (una vez, al inicializar) ... corte en la semana 40, 13 semanas siguientes, 5 métodos
│   └── aciertos semana a semana ............. top 3 del sistema contra top 3 de lo más vendido
│
├── COPIA DE CONSULTA ───────────────── publicado/tablero.duckdb (solo las tablas que lee el dashboard)
│
└── DASHBOARD ───────────────────────── Streamlit: app.py, vistas/ y arca/ui.py
    ├── Resumen ....................... indicadores, Arca contra competencia, valor por tipo, prioridades
    ├── Perfiles ...................... arquetipos, relación con Arca, mezcla por territorio, cambios
    ├── Tienda ........................ ficha de una tienda con sus oportunidades y gemelas
    ├── Oportunidades ................. lista filtrable, CSV para vendedores y simulador
    ├── Modelos ....................... aciertos, campeón contra retador, backtest, variables
    └── Carga semanal ................. subir archivos, demo, memoria del modelo, reiniciar
```

## 2. Cómo viaja la información

Este diagrama sigue un dato desde que llega el archivo hasta que aparece en el dashboard.

```
archivo semanal (sell-out o sell-in)
        │  validar_archivo
        ▼
data/lago/<tipo>/<semana>.parquet ───────────────────────────────────────────┐
        │  actualizar_agregados                                              │ detalle por SKU
        ▼                                                                    │
agg_sellout  ·  agg_sellin                                                   │
        │                                                                    │
        ├──▶ mezcla de venta por categoría ──▶ NMF ──▶ perfil (a0 … a5) ──┐  │
        │                                                                 │  │
        ├──▶ indicadores de tienda (tienda_base) ─────────────────────────┤  │
        │                                                                 ▼  │
        │                                                     vecinos más cercanos
        │                                                     20 tiendas gemelas
        │                                                                 │  │
        ├──▶ tienda × categoría (tienda_categoria) ◀──────────────────────┘  │
        │      + promedios de las gemelas                                    │
        │      + disponibilidad en el territorio                             │
        │      + sell-in propio                                              │
        ▼                                                                    │
dataset: una fila por tienda × categoría de Arca                             │
        │                                                                    │
        ├──▶ LightGBM cuantílico ──▶ potencial_modelo                        │
        │                                │ encogimiento hacia las gemelas    │
        │                                ▼                                   │
        └──▶ actual ───────────▶ brecha = potencial − actual                 │
                                         │ reglas de la cascada              │
                                         ▼                                   │
                              tipo · acción · confianza · prioridad          │
                                         │                                   │
                                         ├──▶ SKU sugeridos ◀────────────────┘
                                         ├──▶ simulador (tasas de captura)
                                         ▼
                                   oportunidades
                                         │
                                         ▼
                        copia publicada ──▶ dashboard ──▶ Arca decide
                                                              │
                        la semana siguiente se mide si acertó ◀┘
```

## 3. Árbol de archivos

```
Reto/
├── parquet/limpio/ ............................ historia limpia (fuente de la base y del backtest)
│   ├── sellout_semanal.parquet
│   ├── sellin_semanal.parquet
│   ├── dim_tiendas.parquet
│   ├── dim_productos_sellout.parquet
│   ├── dim_productos_sellin.parquet
│   └── basket_sellout.parquet
│
└── mvp_arca/
    ├── app.py ................................. configura la página y la navegación superior
    ├── requirements.txt ....................... duckdb, pandas, pyarrow, numpy, scipy, scikit-learn,
    │                                            lightgbm, streamlit, plotly, joblib
    ├── README.md .............................. instalación y uso
    ├── PROPUESTA_MVP.md ....................... idea, decisiones, validación y fase 2
    ├── ARQUITECTURA_DETALLADA.md .............. este documento
    ├── .gitignore ............................. deja fuera data/, modelos/ y demo_semanas/
    ├── .streamlit/config.toml ................. tema rojo y blanco, servidor local, subidas de hasta 1 GB
    ├── assets/
    │   ├── logo_arca.svg ...................... logo en el encabezado de cada página
    │   └── icono_arca.svg ..................... ícono de la pestaña del navegador
    │
    ├── arca/ .................................. toda la lógica
    │   ├── config.py .......................... rutas y constantes
    │   ├── db.py .............................. conexión, esquema, parámetros, estado, copia publicada
    │   ├── ingesta.py ......................... validar, limpiar, guardar y agregar archivos
    │   ├── features.py ........................ variables por tienda y por tienda × categoría
    │   ├── perfiles.py ........................ NMF, perfiles con memoria, gemelas, relación con Arca
    │   ├── oportunidades.py ................... dataset, LightGBM, cascada de huecos, SKU sugeridos
    │   ├── simulador.py ....................... tasas de captura y escenarios
    │   ├── evaluacion.py ...................... aciertos semanales y backtest
    │   ├── registro.py ........................ versiones de modelos
    │   ├── pipeline.py ........................ inicializar y procesar
    │   └── ui.py .............................. conexión del dashboard, caché, estilo de gráficas
    │
    ├── vistas/ ................................ una página del dashboard por archivo
    │   ├── resumen.py
    │   ├── perfiles.py
    │   ├── tienda.py
    │   ├── oportunidades.py
    │   ├── modelos.py
    │   └── carga.py
    │
    ├── scripts/
    │   ├── inicializar.py ..................... crea todo desde cero y corre el backtest
    │   └── preparar_demo.py ................... separa las semanas de la demo
    │
    ├── data/ (se genera, no se sube) .......... base completa de trabajo
    │   ├── arca.duckdb
    │   ├── lago/sellout/AAAA-MM-DD.parquet .... un archivo por semana
    │   ├── lago/sellin/AAAA-MM-DD.parquet
    │   └── subidas/ ........................... archivos subidos desde el dashboard
    ├── modelos/ (se genera, no se sube) ....... arquetipos_vN.joblib, potencial_vN.joblib
    ├── demo_semanas/ (se genera, no se sube) .. AAAA-MM-DD/sellout_AAAA-MM-DD.csv.gz y sellin_…csv.gz
    └── publicado/tablero.duckdb ............... copia de consulta (se genera y sí se sube)
```

## 4. Conceptos que usa todo el sistema

**Corte.** Es la última semana de sell-out cargada (la fecha más reciente de agg_sellout). Todas las funciones reciben el corte y solo leen semanas menores o iguales a él. Así podemos repetir el cálculo en cortes pasados para entrenar el modelo y hacer el backtest sin usar información del futuro.

**Ventana.** Son las 13 semanas que terminan en el corte, desde el corte menos 12 semanas hasta el corte. La mayoría de las variables se calculan en esta ventana.

**Semanas observadas.** Son las semanas en que la tienda reportó sell-out, es decir, en que tiene al menos un renglón. semanas_v cuenta las de la ventana (de 0 a 13) y semanas_obs las de toda la historia hasta el corte. Las ventas se promedian por semana observada y no por semana de calendario: si una tienda reportó 9 de 13 semanas, su venta semanal es su total entre 9. Así no castigamos a las tiendas que no reportan todas las semanas.

**Evidencia.** Una tienda tiene evidencia si reportó al menos 8 de las últimas 13 semanas. Sin evidencia no recibe oportunidades, no entra al entrenamiento y no puede ser gemela de otra tienda.

**Grano tienda por categoría.** El cruce del sell-in con el sell-out por SKU no es limpio, así que el nivel común es tienda por categoría. El sell-in se lleva a categoría con el catálogo de productos de sell-out.

**Categorías de Arca.** Son las categorías donde Arca tiene venta en el sell-out hasta el corte, sin SALSA PICANTE ni MODULO PARENT, que son marginales. Quedan 17 de las 123 categorías del catálogo. Las oportunidades solo se buscan en estas 17.

**Peso por antigüedad.** Un dato de hace t semanas pesa 0.5 elevado a (t / vida media). Con la vida media de 26 semanas, lo de hace medio año pesa la mitad y lo de hace un año, la cuarta parte. Se usa al entrenar el LightGBM, al reajustar los arquetipos y en el KMeans del backtest.

**Encogimiento.** Cuando un valor propio tiene poca evidencia, lo acercamos a un valor de referencia:

```
valor ajustado = (n × valor propio + 8 × referencia) / (n + 8)
```

n es el número de semanas observadas. Con 8 semanas, el valor queda mitad propio y mitad referencia. Con 40 semanas, 83% propio. Lo usamos en dos lugares: la participación de Arca, que se acerca a la de las gemelas, y el potencial, que se acerca a la venta promedio de Arca en las gemelas.

**Perfil con memoria.** Cada semana el perfil nuevo es alfa por el perfil de esa semana más (1 − alfa) por el perfil anterior, con alfa = 0.3. Se explica a detalle en la sección 9.

## 5. Datos de entrada y limpieza

### Volumen

Trabajamos con 4,808 tiendas (95.5% del canal tradicional) y 53 semanas de 2025. El sell-out tiene unos 40 millones de filas, el sell-in 6.9 millones y el basket 12 millones. Todo se agrega en DuckDB antes de llegar a pandas, por eso corre en una laptop de 8 GB. DuckDB tiene un límite de 3 GB de memoria y no conserva el orden de inserción, lo que le permite trabajar en paralelo con menos memoria.

### Columnas que se esperan

```
sell-out  store_id, ac_id, sku_id, year_week, family, category, company, brand, is_ac,
          total_volume, total_revenue, num_tickets, avg_unit_price

sell-in   customer_id, sku_id, year_week, brand, category, total_uni_boxes, total_phy_boxes,
          total_bottles, total_net_revenue, total_gross_income, total_promo_amount
```

### Reglas de limpieza (consulta_limpia)

```
archivo (Parquet, o CSV leído todo como texto)
├── year_week ....... se toman los primeros 10 caracteres y se convierten a fecha
│                     (acepta 2025-03-31 y 2025-03-31T00:00:00.000Z); si no se puede, queda vacía
├── family .......... ALCHOLICAS se corrige a ALCOHOLICAS
├── texto ........... se convierte a texto
├── números ......... se convierten al tipo esperado; lo que no se puede convertir queda vacío
├── DISTINCT ........ se quitan filas repetidas exactas
└── filtro .......... se quitan las filas sin semana válida
```

### Validación de un archivo (validar_archivo)

```
validar_archivo(ruta, tipo)
├── ¿faltan columnas? ................ error y se detiene
├── filas totales y filas limpias .... duplicados = totales − limpias − filas sin fecha
├── ¿ninguna fila con semana válida? . error
├── filas con year_week inválido ..... aviso, se descartan
├── semanas que no empiezan en lunes . aviso
├── sell-out
│   ├── tiendas que no están en dim_tiendas ............. aviso
│   ├── SKU que no están en dim_prod_sellout ............ aviso
│   └── filas con venta negativa (devoluciones) ......... aviso, se conservan
├── sell-in
│   ├── clientes que no están en dim_tiendas (ac_id) .... aviso
│   ├── SKU que no están en dim_prod_sellin ............. aviso
│   └── filas con venta neta negativa ................... aviso, se conservan
└── semanas que ya estaban cargadas .. se avisa que se reemplazan
```

El dashboard solo deja cargar si no hay errores. Los avisos se muestran pero no bloquean.

### Carga (cargar_archivo y actualizar_agregados)

```
cargar_archivo(ruta, tipo)
├── lista las semanas del archivo (un archivo puede traer varias)
├── por cada semana
│   └── escribe data/lago/<tipo>/<semana>.parquet con la consulta limpia
│       (si la semana ya existía, el archivo se sobrescribe completo)
├── actualizar_agregados(tipo, semanas)
│   ├── borra de agg_sellout o agg_sellin esas semanas
│   └── las vuelve a insertar desde los parquet del lago
│       ├── agg_sellout = por tienda, categoría y semana
│       │   ├── rev_tot ..... venta total, todas las marcas
│       │   ├── rev_ac ...... venta de SKU de Arca (is_ac)
│       │   └── skus_ac ..... número de SKU de Arca distintos
│       └── agg_sellin = por cliente (ac_id), categoría y semana
│           ├── categoría ... se toma de dim_prod_sellout cruzando por sku_id
│           │                 (los SKU que no están en ese catálogo no entran)
│           ├── si_rev ...... venta neta
│           ├── si_promo .... monto de promoción
│           └── si_skus ..... número de SKU distintos
└── agrega una fila a cargas (tipo, archivo, semanas, filas, duplicados, fecha)
```

### Catálogos (cargar_dimensiones)

```
cargar_dimensiones (solo al inicializar)
├── dim_tiendas ....... store_id, ac_id, postal_code_prefix, channel, size, zone_d, territory_d
│                       zona y territorio vacíos se llenan con S/A
├── dim_prod_sellout .. sku_id, family, category, company, brand, is_ac
├── dim_prod_sellin ... sku_id, brand, category, segment, flavor, container, returnability,
│                       pack_size, net_content_ml
└── categorias ........ lista de las 123 categorías del catálogo de sell-out
```

## 6. Base de datos: cada tabla, quién la escribe y quién la lee

```
data/arca.duckdb
│
├── HECHOS AGREGADOS
│   ├── agg_sellout (store_id, category, year_week, rev_tot, rev_ac, skus_ac)
│   │   ├── escribe: ingesta.actualizar_agregados
│   │   └── leen: ingesta (semanas cargadas, última semana, validación)
│   │             features (categorías de Arca, tienda_base, tienda_categoria,
│   │                       disponibilidad_territorio, mix_semana, mix_ponderado)
│   │             simulador.adopciones_historicas
│   │             evaluacion.adopciones_semana
│   │             pipeline.guardar_venta_semana
│   │
│   └── agg_sellin (ac_id, category, year_week, si_rev, si_promo, si_skus)
│       ├── escribe: ingesta.actualizar_agregados
│       └── leen: ingesta (semanas cargadas, validación)
│                 features.disponibilidad_territorio
│                 oportunidades._sellin_propio
│
├── CATÁLOGOS
│   ├── dim_tiendas ....... escribe cargar_dimensiones; leen validación, tienda_base,
│   │                       disponibilidad_territorio y sugerir_skus
│   ├── dim_prod_sellout .. escribe cargar_dimensiones; leen validación, agregado de sell-in
│   │                       (categoría) y sugerir_skus (marca)
│   ├── dim_prod_sellin ... escribe cargar_dimensiones; leen validación y sugerir_skus (etiqueta)
│   └── categorias ........ escribe cargar_dimensiones; lee features.categorias (columnas de la mezcla)
│
├── CONTROL
│   ├── cargas (id, tipo, archivo, semanas, filas, duplicados, cargado_en)
│   │   ├── escribe: ingesta.cargar_archivo
│   │   └── lee: vista Carga semanal (historial)
│   ├── parametros (clave, valor) ... vida_media = 26, alfa_perfil = 0.3
│   │   ├── escriben: db.crear_esquema (valores iniciales), vista Carga semanal (sliders)
│   │   └── leen: pipeline.procesar, evaluacion.backtest, vista Carga semanal
│   ├── estado (clave, valor)
│   │   ├── ultimo_corte ........ escribe procesar; leen procesar, ui.corte, ui.listo
│   │   ├── procesado_en ........ escribe procesar; lee ui.marca (llave del caché)
│   │   ├── ajuste_arquetipos ... escribe procesar; lee procesar (¿toca reajustar el NMF?)
│   │   └── backtest ............ escribe evaluacion.backtest (JSON); lee ui.backtest (vista Modelos)
│   ├── model_runs (tipo, version, creado, datos_hasta, metrica, valor_retador, valor_campeon,
│   │               activo, ruta, filas)
│   │   ├── escribe: registro.registrar
│   │   └── leen: registro.activo, vistas Modelos y Resumen
│   └── metricas_semana (year_week, adopciones, aciertos_modelo, aciertos_popular, version_modelo)
│       ├── escribe: evaluacion.medir_aciertos
│       └── lee: vista Modelos
│
└── RESULTADOS
    ├── perfil_hist (store_id, year_week, arquetipo, peso) ... una fila por tienda, semana y arquetipo
    │   ├── escribe: perfiles.actualizar_historial
    │   └── leen: perfiles.perfil_en (armar_dataset y el propio historial), vista Perfiles
    ├── relacion_hist (store_id, year_week, relacion, arquetipo_dom) ... una foto por corte
    │   ├── escribe: pipeline.procesar
    │   └── lee: vista Perfiles (cambios de relación)
    ├── arquetipos (arquetipo, nombre, descripcion, version)
    │   ├── escribe: pipeline.procesar al reajustar el NMF
    │   └── leen: ui.nombres_arquetipos, vistas Perfiles, Tienda y Modelos
    ├── perfil_tienda (una fila por tienda del catálogo)
    │   │  datos del catálogo + indicadores + relación + perfil + a0 … a5 + corte
    │   ├── escribe: pipeline.procesar
    │   └── leen: evaluacion.backtest, vistas Resumen, Perfiles, Tienda y Oportunidades
    ├── gemelas (store_id, gemela, orden, distancia)
    │   ├── escribe: pipeline.procesar
    │   └── lee: vista Tienda
    ├── oportunidades (una fila por tienda × categoría de Arca)
    │   ├── escribe: pipeline.procesar
    │   └── leen: evaluacion.medir_aciertos (la semana siguiente), evaluacion.backtest,
    │             pipeline.guardar_venta_semana (lista de categorías), vistas Resumen, Tienda,
    │             Oportunidades
    ├── opp_skus (store_id, category, orden, sku_id, etiqueta, n_gemelas, rev_gemelas)
    │   ├── escribe: pipeline.procesar (sugerir_skus)
    │   └── leen: vistas Resumen, Tienda y Oportunidades
    ├── tasas_captura (escenario, tasa, n)
    │   ├── escribe: pipeline.procesar (simulador.tasas_captura)
    │   └── leen: evaluacion.backtest, ui.tasas, vistas Resumen, Tienda y Oportunidades
    ├── importancias (variable, importancia)
    │   ├── escribe: pipeline.procesar
    │   └── lee: vista Modelos
    └── venta_semana (store_id, year_week, arca, competencia)
        ├── escribe: pipeline.guardar_venta_semana
        └── leen: vistas Resumen y Tienda
```

Además de las tablas, dentro de procesar viajan en memoria cinco objetos que conectan los pasos: el NMF vigente, el perfil del corte (pesos a0 a a5 por tienda), la tabla base de tiendas, la tabla de gemelas y el dataset tienda × categoría.

## 7. Inicialización

La inicialización crea todo desde cero. Se corre con scripts/inicializar.py o con el botón Reiniciar demo de la página Carga semanal.

```
scripts/inicializar.py
│
├── 1. preparar_demo(corte inicial = 29/09/2025, semana 40)
│   └── por cada semana posterior al corte, en sell-out y sell-in
│       └── demo_semanas/<semana>/<tipo>_<semana>.csv.gz (si ya existe, no se rehace)
│
├── 2. pipeline.inicializar(corte inicial)
│   ├── borra data/arca.duckdb, su archivo .wal, data/lago y modelos/
│   ├── db.conectar + db.crear_esquema (tablas de control y parámetros por defecto)
│   ├── ingesta.cargar_dimensiones
│   ├── ingesta.cargar_archivo(sellout_semanal, hasta el corte) ... historia inicial de sell-out
│   ├── ingesta.cargar_archivo(sellin_semanal, hasta el corte) .... historia inicial de sell-in
│   └── pipeline.procesar
│       ├── no hay último corte, así que todas las semanas cuentan como nuevas
│       ├── no se miden aciertos (no hay recomendaciones anteriores)
│       ├── no hay NMF, así que se ajusta desde cero
│       ├── el historial de perfiles se calcula para todas las semanas con ese NMF
│       ├── no hay campeón, así que el primer modelo de potencial queda activo
│       └── se calculan oportunidades, SKU, tasas, venta_semana y se publica
│
├── 3. evaluacion.backtest(corte inicial) ... compara contra las 13 semanas siguientes
│                                             leyendo directo de parquet/limpio
├── 4. db.publicar ... vuelve a publicar para incluir el backtest
└── 5. imprime las métricas del backtest
```

La inicialización tarda unos 2 minutos. Cada semana nueva tarda unos 25 segundos.

## 8. Proceso semanal paso a paso

Este es el corazón del sistema. Corre cada vez que se carga una semana, cuando se guardan nuevos parámetros de memoria y al final de la inicialización.

```
pipeline.procesar(con, progreso, forzar)
│
├── 0. PREPARACIÓN
│   ├── corte ....... última semana de agg_sellout
│   ├── vida_media y alfa_perfil ... de la tabla parametros
│   ├── ultimo ...... estado.ultimo_corte (vacío la primera vez)
│   ├── nuevas ...... semanas de sell-out cargadas después de ultimo
│   └── si no hay nuevas y no se pidió forzar, termina sin hacer nada
│
├── 1. MEDIR ACIERTOS (solo si ya hubo un proceso, hay semanas nuevas y existe la tabla oportunidades)
│   ├── usa las oportunidades del proceso anterior, antes de recalcularlas
│   ├── evaluacion.medir_aciertos(con, nuevas)
│   └── escribe metricas_semana, una fila por semana nueva
│
├── 2. ARQUETIPOS (NMF)
│   ├── registro.activo("arquetipos") ... carga el NMF vigente desde modelos/
│   └── ¿no hay NMF o pasaron 28 días o más desde estado.ajuste_arquetipos?
│       ├── sí
│       │   ├── features.mix_ponderado(corte, vida_media) ... mezcla por categoría con peso por antigüedad
│       │   ├── perfiles.ajustar_arquetipos(mix, previo = NMF vigente)
│       │   │   ├── sin previo: ajuste desde cero
│       │   │   └── con previo: arranque en caliente desde los arquetipos anteriores
│       │   ├── registro.registrar("arquetipos", métrica = error de reconstrucción, activo)
│       │   ├── estado.ajuste_arquetipos = corte
│       │   └── escribe arquetipos (número, nombre, descripción, versión)
│       └── no: se sigue usando el NMF vigente
│
├── 3. PERFILES CON MEMORIA
│   └── perfiles.actualizar_historial(con, nmf, nuevas, alfa)
│       ├── previo = perfil guardado en la semana anterior a la primera nueva
│       └── por cada semana nueva, en orden
│           ├── features.mix_semana ... mezcla por categoría de esa semana
│           ├── perfiles.asignar ...... NMF.transform y normalizar a 100%
│           ├── tiendas con perfil previo .... alfa × semana + (1 − alfa) × previo
│           ├── tiendas nuevas ............... toman el perfil de la semana
│           ├── tiendas que no reportaron .... conservan su perfil previo
│           └── escribe perfil_hist de esa semana (borra y vuelve a insertar)
│
├── 4. DATASET DEL CORTE
│   └── oportunidades.armar_dataset(con, corte) devuelve df, base, perfil y gemelas
│       ├── base ...... features.tienda_base (indicadores de cada tienda del catálogo)
│       ├── tc ........ features.tienda_categoria (tienda × categoría de Arca)
│       ├── perfil .... perfiles.perfil_en(corte) (pesos a0 … a5 más recientes)
│       ├── gemelas ... perfiles.calcular_gemelas(perfil, base) (vecinos más cercanos)
│       ├── estadísticas de las gemelas por tienda × categoría
│       │   ├── pct_gem_cat ... proporción de gemelas que venden la categoría (cualquier marca)
│       │   ├── pct_gem_ac .... proporción de gemelas que venden Arca en la categoría
│       │   ├── prom_gem_ac ... venta semanal promedio de Arca de las 20 gemelas (con ceros)
│       │   └── p25_gem_cat ... percentil 25 de la venta de la categoría, solo gemelas que la venden
│       ├── features.disponibilidad_territorio ... pct_si_terr, tiendas_ac_terr
│       ├── _sellin_propio ........................ si_propio
│       ├── log_rev_no_ac, log_rev_terceros, log_prom_gem_ac
│       └── pesos a0 … a5 de la tienda
│
├── 5. FICHA DE TIENDA Y RELACIÓN CON ARCA
│   ├── perfiles.etiquetar_relacion(base, gemelas) ... participación ajustada, tendencia, etiqueta
│   ├── perfiles.resumen_perfil(perfil, nmf) ......... arquetipo dominante, su peso y su nombre
│   ├── escribe perfil_tienda (base + relación + perfil + a0 … a5 + corte)
│   ├── escribe gemelas
│   └── escribe relacion_hist (borra la foto de este corte y la vuelve a insertar)
│
├── 6. POTENCIAL (LightGBM cuantílico)
│   ├── registro.activo("potencial") ... campeón vigente
│   ├── oportunidades.entrenar_potencial(con, corte, vida_media, campeón, actual = df)
│   │   ├── cortes de entrenamiento: corte, corte − 4 semanas, corte − 8, …
│   │   │   mientras haya 13 semanas de historia antes de cada uno
│   │   ├── por cada corte: armar_dataset con datos solo hasta ese corte
│   │   │   (para el corte actual se reutiliza df)
│   │   ├── solo filas de tiendas con evidencia
│   │   ├── peso de cada fila = 0.5 ^ (semanas entre ese corte y el actual / vida media)
│   │   ├── objetivo = log(1 + venta semanal de Arca en la categoría)
│   │   ├── 20% fijo de tiendas fuera del entrenamiento (validación)
│   │   ├── LGBMRegressor(objective = quantile, alpha = 0.75, 400 árboles, …)
│   │   └── pérdida pinball del retador y del campeón en las tiendas de validación del corte actual
│   ├── se activa si no hay campeón o si pinball del retador ≤ pinball del campeón
│   ├── registro.registrar("potencial", …) ... el retador se guarda siempre, activo o no
│   └── si no se activa, el campeón es el que predice
│
├── 7. OPORTUNIDADES
│   ├── oportunidades.calcular_oportunidades(df, modelo)
│   │   ├── potencial_modelo, potencial (con encogimiento), actual, brecha
│   │   ├── tipo (cascada), accionable, acción
│   │   └── confianza, valor_trimestral, prioridad
│   └── escribe oportunidades con version_modelo
│
├── 8. SKU SUGERIDOS ......... sugerir_skus(con, corte, opps, gemelas) ...... escribe opp_skus
├── 9. TASAS DE CAPTURA ...... simulador.tasas_captura(con, corte, opps) .... escribe tasas_captura
├── 10. IMPORTANCIAS ......... oportunidades.importancias(modelo) ........... escribe importancias
├── 11. VENTA SEMANAL ........ guardar_venta_semana ......................... escribe venta_semana
├── 12. ESTADO ............... ultimo_corte = corte, procesado_en = fecha y hora
└── 13. PUBLICAR ............. db.publicar ... copia las tablas del dashboard a publicado/tablero.duckdb
```

**Cuando no hay semanas nuevas.** Si se reemplaza una semana que ya estaba procesada, o si solo se cambian los parámetros de memoria, procesar corre forzado. En ese caso no se miden aciertos ni se recalcula el perfil de semanas pasadas (no hay semanas nuevas), pero sí se reentrena el modelo y se recalcula todo lo demás. Por eso un cambio de alfa se nota en las semanas siguientes, mientras que un cambio de vida media se nota de inmediato en el entrenamiento.

## 9. Variables (features.py y armar_dataset)

### Indicadores por tienda (tienda_base)

Se calculan para las 4,808 tiendas del catálogo, aunque no tengan ventas.

```
tienda_base(corte)
├── semanas_obs ..... semanas observadas en toda la historia hasta el corte
├── semanas_v ....... semanas observadas en la ventana de 13
├── rev_sem ......... venta semanal promedio de la tienda, todas las marcas
├── rev_no_ac_sem ... venta semanal promedio que no es de Arca (mide el tamaño de la tienda)
├── rev_ac_sem ...... venta semanal promedio de Arca
├── share_ac ........ venta de Arca / venta total en las categorías de Arca (ventana)
├── tendencia ....... venta de Arca promedio de las últimas 4 semanas
│                     / venta de Arca promedio de las 9 semanas anteriores de la ventana
├── n_cats_ac ....... categorías donde Arca vendió en la ventana
└── tamano_ord ...... MICRO 0, PEQUEÑO 1, MEDIANO 2, GRANDE 3, EXTRA GRANDE 4, SIN TAMAÑO 2
```

### Tienda por categoría (tienda_categoria)

Una fila por cada tienda con al menos una semana observada en la ventana y cada una de las 17 categorías de Arca. Si la tienda no vende la categoría, la fila existe con ceros.

```
tienda_categoria(corte)
├── rev_cat ......... venta semanal de la categoría, todas las marcas (total / semanas_v)
├── rev_ac .......... venta semanal de Arca en la categoría (total / semanas_v)
├── rev_terceros .... venta semanal de la competencia en la categoría (nunca negativa)
├── sem_ac .......... semanas con venta de Arca en la categoría
└── sem_terceros .... semanas con venta de la competencia en la categoría
```

### Territorio y sell-in

```
disponibilidad_territorio(corte), por territorio y categoría
├── pct_si_terr ...... clientes del territorio con sell-in en la categoría / tiendas del territorio
└── tiendas_ac_terr .. tiendas del territorio con venta de Arca en la categoría (sell-out)

_sellin_propio(corte), por cliente y categoría
└── si_propio ........ sell-in semanal de Arca a ese cliente en la categoría (total / 13)
```

### Mezcla de venta (entrada del NMF)

```
mix_semana(semana) .............. participación de cada una de las 123 categorías en la venta
                                  de la tienda esa semana (todas las marcas, suma 1)
mix_ponderado(corte, vida_media)  igual, pero con toda la historia y cada semana pesada
                                  por su antigüedad
```

Las tiendas con venta total cero se quitan de la mezcla. Los valores negativos se ponen en cero.

### El dataset final

Cada fila es una tienda por categoría de Arca en un corte. Junta tienda_categoria con los datos de la tienda, las estadísticas de sus gemelas, la disponibilidad del territorio, el sell-in propio y los pesos de arquetipo. Con ese dataset se entrena el LightGBM y se calculan las oportunidades.

## 10. NMF: los arquetipos de tienda

### Qué es

NMF significa factorización de matrices no negativas. Toma una tabla grande de números positivos y la parte en dos tablas más chicas que, al multiplicarse, se parecen a la original.

```
        X           ≈           W           ×           H
(tiendas × 123)            (tiendas × 6)              (6 × 123)

X: cuánto pesa cada categoría en la venta de cada tienda
H: cada renglón es un arquetipo, una "receta" de categorías
W: cuánto usa cada tienda de cada receta
```

La condición es que W y H no tengan números negativos. Eso obliga a que la reconstrucción solo sume partes y nunca las reste: una tienda es un poco de un arquetipo más un poco de otro. Por eso los arquetipos se leen como tipos de tienda reales. Con PCA, en cambio, salen componentes con signos mezclados que se cancelan entre sí y son difíciles de interpretar.

El ajuste busca las W y H que hacen más pequeño el error de reconstrucción:

```
error = suma de (X − W·H)² en todas las celdas,   con W ≥ 0 y H ≥ 0
```

scikit-learn lo resuelve por pasos: con H fija mejora W, con W fija mejora H, y repite (descenso por coordenadas) hasta que el error casi no baja o llega a 1,000 iteraciones.

### Por qué no un cluster

KMeans le pone a cada tienda una sola etiqueta. NMF le da una mezcla de pertenencias que suma 100%, así que una tienda puede ser casi toda de un arquetipo o repartirse entre varios. En nuestros datos el arquetipo dominante pesa en promedio 40%, es decir, las tiendas sí son mezclas. Además, el perfil se actualiza cada semana con memoria, y un cluster no cambia con el tiempo.

### Qué entra

La mezcla de venta por categoría de cada tienda, con las 123 categorías y todas las marcas. No usamos solo las de Arca porque queremos describir qué tipo de tienda es, no cómo le va a Arca.

Antes de factorizar sacamos raíz cuadrada a cada participación. Así las categorías muy grandes no dominan todo. Por ejemplo, una categoría con 40% de la venta pesa 10 veces más que una con 4%, pero después de la raíz pesa 3.2 veces más. Con eso también cuentan las categorías chicas que distinguen a una tienda, como cigarros o detergentes.

### Cómo lo ajustamos

```
perfiles.ajustar_arquetipos(mix, k = 6, previo)
│
├── X = raíz cuadrada de la mezcla ponderada por antigüedad (mix_ponderado)
│
├── primera vez (sin previo)
│   └── NMF(6, init = nndsvda, max_iter = 1000, random_state = 0)
│       nndsvda arranca con una aproximación basada en SVD, en lugar de valores al azar
│
├── cada 4 semanas (con previo): arranque en caliente
│   ├── W0 = previo.transform(X) ... pertenencias actuales con los arquetipos anteriores
│   ├── H0 = arquetipos anteriores
│   └── NMF(6, init = custom) parte de W0 y H0
│       así el arquetipo 0 sigue siendo el mismo tipo de tienda y los nombres no cambian de golpe
│
├── se guardan las 123 categorías en el orden usado (para asignar después)
├── _nombrar ... nombre y descripción de cada arquetipo
└── error de reconstrucción ... se registra en model_runs como métrica de la versión
```

### Cómo se nombran los arquetipos

```
_nombrar(modelo, mix)
├── a cada tienda se le asigna su arquetipo dominante
├── por arquetipo: mezcla promedio de sus tiendas dominantes − mezcla promedio de todas
├── la categoría que más sobresale es la primera palabra del nombre
├── la segunda es la siguiente que más sobresale y que empieza con otra palabra
│   (para no tener "Cigarros / cigarros unidad")
├── nombre = "Primera / segunda" (si se repite, se le agrega "(2)")
└── descripción = las 4 categorías que más sobresalen, con su participación promedio
```

Así salieron los 6 arquetipos: Botanas / dulces, Cervezas / bebidas de alto grado y vinos, Refrescos / botanas, Cigarros / bebidas de alto grado y vinos, Detergentes / aceites y grasas y Leche blanca / galletas.

### Cómo se asigna una tienda (asignar)

Con los arquetipos fijos (H), NMF.transform encuentra la W no negativa que mejor reconstruye la mezcla de esa tienda. Luego normalizamos el renglón para que sume 1 y lo leemos como porcentajes. Si una tienda tiene W en ceros, le damos 1/6 a cada arquetipo.

### Memoria semanal

Cada semana nueva, el perfil de la tienda se mueve hacia lo que vendió esa semana, pero sin olvidar el anterior:

```
perfil nuevo = 0.3 × perfil de la semana + 0.7 × perfil anterior
```

Por ejemplo, si una tienda era 100% del arquetipo A y tiene una semana que es 100% del B:

```
después de 1 semana rara ......... B pesa 30%
después de 3 semanas seguidas .... B pesa 1 − 0.7³ = 66%
después de 6 semanas seguidas .... B pesa 1 − 0.7⁶ = 88%
```

Una semana atípica no le cambia el perfil a una tienda; un cambio que se sostiene, sí. Las tiendas que no reportan una semana conservan su perfil y las tiendas nuevas empiezan con el perfil de su primera semana. Todo se guarda en perfil_hist, por eso podemos ver cómo cambió cada tienda.

### Cómo se conecta el NMF con lo demás

```
NMF (arquetipos)
├── perfil_hist ....................... historial semanal de pesos por tienda
│   ├── perfil_en(corte) .............. pesos a0 … a5 de cada tienda al corte
│   │   ├── vecinos más cercanos ...... son la parte principal de la distancia entre tiendas
│   │   ├── LightGBM .................. a0 … a5 son 6 de sus 20 variables
│   │   ├── perfil_tienda ............. arquetipo dominante, su peso y su nombre
│   │   └── entrenamiento ............. cada corte pasado usa el perfil de esa fecha
│   └── vista Perfiles ................ tiendas que cambiaron de arquetipo dominante
├── arquetipos (tabla) ................ nombres y descripciones en Perfiles, Tienda y Modelos
└── model_runs ........................ versión y error de reconstrucción en Modelos
```

## 11. Vecinos más cercanos: las tiendas gemelas

### Qué es

Vecinos más cercanos (kNN) es una técnica muy simple: dado un punto, busca los k puntos más cercanos según una distancia. No aprende parámetros ni necesita etiquetas. Aquí no lo usamos para clasificar sino para recuperar tiendas parecidas: cada tienda se convierte en un vector de números y sus gemelas son las 20 tiendas cuyo vector está más cerca, con distancia euclidiana.

NearestNeighbors de scikit-learn construye una estructura de búsqueda sobre las tiendas candidatas (un árbol o búsqueda directa, según el tamaño) y luego responde, para cada tienda, cuáles son sus vecinas y a qué distancia.

### El vector de cada tienda

```
vector = [ a0, a1, a2, a3, a4, a5,  0.3 × tamano_ord / 4,  0.1 × z ]

a0 … a5 ......... pertenencias a los 6 arquetipos (suman 1)
tamano_ord / 4 .. tamaño de 0 (micro) a 1 (extra grande), multiplicado por 0.3
z ............... log(1 + venta semanal total) estandarizado (media 0, desviación 1),
                  multiplicado por 0.1
```

Los pesos deciden qué importa más al comparar. Lo que más pesa es qué vende la tienda. El tamaño ajusta: dos tiendas idénticas en mezcla pero una micro y otra extra grande quedan a 0.3 de distancia. La venta afina un poco: una desviación estándar de diferencia suma 0.1. Para comparar, mover 30 puntos de un arquetipo a otro da una distancia de 0.42.

### Cómo se buscan

```
perfiles.calcular_gemelas(perfil, base, n = 20)
├── tiendas con perfil (las que tienen historia de sell-out)
├── candidatas = solo tiendas con evidencia (8 o más de 13 semanas)
├── se construye el índice con las candidatas
├── se consulta para todas las tiendas, también las que tienen poca evidencia
├── se piden 21 vecinas y se quita la propia tienda
└── salida: tienda, gemela, orden (1 a 20) y distancia
```

Las tiendas con poca evidencia sí reciben gemelas, pero nunca son gemelas de otra. Así una tienda que casi no reporta puede apoyarse en tiendas parecidas que sí tienen datos.

### Por qué gemelas y no grupos fijos

La cascada original comparaba contra grupos de canal por tamaño por zona. Con gemelas, cada tienda tiene su propio grupo de referencia, hecho a su medida por lo que vende, su tamaño y su volumen. Veinte gemelas dan promedios estables sin perder parecido.

### Cómo se conectan las gemelas con lo demás

```
gemelas
├── armar_dataset
│   ├── pct_gem_cat ......... variable del LightGBM y regla "Perfil de tienda"
│   ├── pct_gem_ac .......... variable del LightGBM, regla "Terreno de la competencia" y confianza
│   ├── prom_gem_ac ......... variable del LightGBM (en logaritmo) y referencia del encogimiento
│   │                         del potencial
│   └── p25_gem_cat ......... regla "Baja demanda"
├── etiquetar_relacion ...... participación de Arca de las gemelas, referencia de la participación
│                             ajustada
├── sugerir_skus ............ los SKU que venden las gemelas son los candidatos a sugerir
├── tabla gemelas ........... vista Tienda (sección Tiendas gemelas)
└── backtest ................ el método "Solo gemelas" ordena por pct_gem_ac
```

Las gemelas se recalculan en cada proceso y también en cada corte pasado del entrenamiento, con el perfil y los datos de esa fecha.

## 12. Relación con Arca

La relación es el segundo eje del perfil. Responde cómo le va a Arca en la tienda, no qué vende la tienda.

```
perfiles.etiquetar_relacion(base, gemelas)
│
├── evidencia ........ semanas_v ≥ 8
├── share_gemelas .... participación de Arca promedio de sus gemelas
│                      (si no tiene gemelas: la mediana de las tiendas con evidencia)
├── share_ac_aj ...... encogimiento de share_ac hacia share_gemelas con n = semanas_v
│                      (si share_ac está vacía, se usa share_gemelas)
├── tendencia_rel .... tendencia de la tienda / mediana de las tendencias con evidencia
│                      mayor a 1: crece más que el resto del país
├── alto, bajo ....... percentiles 67 y 33 de share_ac_aj entre tiendas con evidencia
│
└── etiqueta (la primera regla que se cumple)
    ├── 1. sin evidencia ............................ Poca evidencia
    ├── 2. tendencia_rel < 0.7 ...................... En riesgo
    ├── 3. tendencia_rel > 1.4 ...................... En crecimiento
    ├── 4. share_ac_aj ≥ percentil 67 ............... Leal
    ├── 5. share_ac_aj ≤ percentil 33 ............... Dominio de competencia
    └── 6. lo demás ................................. Mixta
```

Si una tienda no tiene tendencia (no vendió Arca en la parte inicial de la ventana), las reglas 2 y 3 no se cumplen y se decide por participación. La etiqueta se guarda en perfil_tienda y en relacion_hist, una foto por corte. La vista Perfiles compara la foto actual con la anterior para mostrar qué tiendas cambiaron de relación.

## 13. LightGBM cuantílico: el potencial

### Árboles de decisión

Un árbol de decisión parte los datos con preguntas sencillas, como "¿la categoría es REFRESCOS?" o "¿más de 60% de sus gemelas venden Arca?". Lo hace hasta formar grupos donde el valor a predecir es parecido. La predicción para una fila nueva es el valor de la hoja a la que llega.

### Boosting

Un solo árbol es poco preciso. El boosting junta muchos árboles chicos uno tras otro: cada árbol nuevo se entrena para corregir lo que los anteriores todavía predicen mal y su aporte se suma a la predicción.

```
predicción = valor inicial + 0.05 × árbol₁ + 0.05 × árbol₂ + … + 0.05 × árbol₄₀₀
```

El 0.05 es la tasa de aprendizaje: cada árbol corrige solo un poco, y eso evita que el modelo se aprenda el ruido.

LightGBM es una implementación rápida de boosting. Agrupa los valores de cada variable en intervalos para buscar los cortes más rápido, hace crecer los árboles por la hoja que más mejora y entiende variables categóricas directamente. Esto último significa que con categoría, tamaño, canal y zona busca qué grupos de valores conviene separar, sin convertirlas en columnas de ceros y unos.

### Regresión cuantílica

Un modelo normal predice el promedio esperado. Uno cuantílico predice un percentil: con alpha = 0.75 predice el valor que 75% de los casos parecidos no alcanzan. Para lograrlo se entrena con la pérdida pinball:

```
d = real − predicción
pérdida = 0.75 × d          si predijo de menos (d > 0)
pérdida = 0.25 × (−d)       si predijo de más   (d < 0)
```

Predecir de menos cuesta tres veces más que predecir de más. Por ejemplo, si la venta real es 10, predecir 8 cuesta 0.75 × 2 = 1.5 y predecir 12 cuesta 0.25 × 2 = 0.5. Por eso el modelo empuja su predicción hacia arriba hasta quedar donde solo 25% de los casos parecidos venden más. Ese punto es el percentil 75.

### Por qué percentil 75 y no el promedio

Queremos saber cuánto podría vender Arca, no cuánto vende en promedio. Si predijéramos el promedio de tiendas parecidas, incluiríamos todas las tiendas donde Arca está débil y la brecha saldría casi siempre chica. El percentil 75 es una meta exigente pero real: lo que ya vende una tienda parecida a la que le va bien. No usamos el máximo porque sería un caso extremo.

### Qué aprende el modelo

El objetivo es log(1 + venta semanal de Arca en la categoría) de cada tienda por categoría. Usamos logaritmo porque las ventas tienen colas largas (pocas tiendas venden muchísimo). Como el logaritmo no cambia el orden de los valores, el percentil 75 del logaritmo es el logaritmo del percentil 75. Por eso al deshacer el logaritmo seguimos teniendo un percentil 75 en unidades de venta.

Las 20 variables:

```
categóricas (4)
├── category ............. categoría de Arca
├── size ................. tamaño de la tienda
├── channel .............. canal
└── zone_d ............... zona

numéricas (10)
├── semanas_v ............ semanas observadas en la ventana
├── semanas_obs .......... semanas observadas en toda la historia
├── tamano_ord ........... tamaño como número de 0 a 4
├── log_rev_no_ac ........ log(1 + venta semanal que no es de Arca), tamaño real de la tienda
├── log_rev_terceros ..... log(1 + venta de la competencia en esta categoría)
├── sem_terceros ......... semanas con venta de la competencia en esta categoría
├── pct_gem_cat .......... proporción de gemelas que venden la categoría
├── pct_gem_ac ........... proporción de gemelas que venden Arca en la categoría
├── log_prom_gem_ac ...... log(1 + venta promedio de Arca de las gemelas en la categoría)
└── pct_si_terr .......... cobertura de sell-in de la categoría en el territorio

perfil (6)
└── a0 … a5 .............. pertenencia a cada arquetipo
```

**Lo que no entra a propósito.** No entran la venta de Arca de la propia tienda (rev_ac), sus semanas con Arca (sem_ac) ni su sell-in propio (si_propio). Si entraran, el modelo aprendería a copiar lo que la tienda ya vende y la brecha desaparecería. Sin ellas, el modelo responde cuánto vende Arca en tiendas con este contexto, y eso lo comparamos con lo que vende esta tienda.

### Cómo se arma el entrenamiento

```
entrenar_potencial(con, corte, vida_media, campeón, actual)
│
├── cortes de entrenamiento
│   ├── corte actual, corte − 4 semanas, corte − 8 semanas, …
│   └── se detiene cuando ya no hay 13 semanas de historia antes del corte
│       (con historia desde el 30/12/2024, el primer corte posible es el 24/03/2025)
│
├── por cada corte
│   ├── armar_dataset(con, corte pasado): variables y gemelas con datos solo hasta esa fecha
│   ├── solo tiendas con evidencia
│   └── peso = 0.5 ^ (semanas entre ese corte y el actual / 26)
│
├── se apilan todos los cortes (más ejemplos y de distintas épocas del año)
│
├── separación fija de validación
│   ├── una tienda es de validación si los primeros 8 caracteres de su id, leídos como número
│   │   hexadecimal, dan residuo 0 al dividir entre 5
│   ├── eso es cerca del 20% de las tiendas, siempre las mismas
│   └── esas tiendas nunca entran al entrenamiento, en ningún corte
│
├── LGBMRegressor
│   ├── objective = quantile, alpha = 0.75
│   ├── n_estimators = 400 ......... número de árboles
│   ├── learning_rate = 0.05 ....... cuánto corrige cada árbol
│   ├── num_leaves = 31 ............ tamaño máximo de cada árbol
│   ├── min_child_samples = 40 ..... mínimo de filas por hoja (evita hojas con pocos casos)
│   ├── subsample = 0.8, subsample_freq = 1 ... cada árbol ve 80% de las filas
│   ├── colsample_bytree = 0.8 ..... cada árbol ve 80% de las variables
│   └── random_state = 0 ........... resultados reproducibles
│
├── se entrena con las tiendas que no son de validación y sus pesos
│
└── prueba = tiendas de validación en el corte actual
    ├── pinball del retador
    └── pinball del campeón (si existe y usa las mismas variables)
```

### Campeón contra retador

```
cada proceso
├── retador = modelo recién entrenado
├── campeón = modelo activo en model_runs
├── ambos se miden con la misma pérdida pinball, las mismas tiendas y el mismo corte
├── retador ≤ campeón ...... el retador queda activo
├── retador > campeón ...... sigue el campeón; el retador se guarda como inactivo
└── todo queda en model_runs y en modelos/potencial_vN.joblib
```

Así un modelo nuevo nunca empeora las recomendaciones sin que nos demos cuenta, y siempre queda registro de qué versión generó cada lista de oportunidades.

### De la predicción al potencial

```
potencial_modelo = exp(predicción) − 1, nunca menor que 0

potencial = (semanas_obs × potencial_modelo + 8 × prom_gem_ac) / (semanas_obs + 8)
```

El encogimiento usa semanas_obs, la historia completa de la tienda. Una tienda con mucha historia se queda casi con lo que dice el modelo. Una con poca historia se acerca a lo que venden de Arca sus gemelas.

### Importancia de variables

Para cada variable sumamos cuánto redujo la pérdida en todas las divisiones de todos los árboles donde se usó (ganancia) y lo dividimos entre el total. Eso da la tabla importancias que se ve en la página Modelos. Las variables de gemelas suelen quedar arriba, sobre todo la venta de Arca de las gemelas y la proporción de gemelas que venden Arca.

### Cómo se conecta el LightGBM con lo demás

```
LightGBM cuantílico
├── entra
│   ├── tienda_categoria, tienda_base, disponibilidad_territorio ..... features
│   ├── perfil a0 … a5 .............................................. NMF
│   └── pct_gem_cat, pct_gem_ac, log_prom_gem_ac ..................... gemelas (kNN)
├── sale potencial_modelo
│   ├── potencial (con encogimiento hacia prom_gem_ac)
│   │   └── brecha ── tipo ── acción ── prioridad ── oportunidades ── dashboard
│   └── tasas de captura del simulador (se comparan contra potencial_modelo)
├── importancias .......... vista Modelos (pestaña Variables)
└── model_runs ............ versiones, pinball del retador y del campeón (pestaña Aprendizaje semanal)
```

## 14. De la brecha a la acción: la cascada de huecos

```
calcular_oportunidades(df, modelo)
│
├── actual ........... venta semanal de Arca en la categoría (rev_ac)
├── brecha ........... máximo entre (potencial − actual) y 0
│
├── tipo: se revisan las reglas en orden y gana la primera que se cumple
│   ├── 1. semanas_v < 8 ............................................. Sin evidencia
│   ├── 2. Arca ya vende y la brecha es al menos 20% del potencial ... Oportunidad · aumento
│   ├── 3. Arca ya vende ............................................. En potencial
│   ├── 4. nadie en el territorio tiene sell-in ni venta de Arca
│   │      en la categoría ........................................... No disponible
│   ├── 5. menos del 60% de las gemelas vende la categoría ........... Perfil de tienda
│   ├── 6. menos del 60% de las gemelas vende Arca en la categoría ... Terreno de la competencia
│   ├── 7. vende la categoría con terceros, pero menos que el percentil 25
│   │      de las gemelas que venden la categoría .................... Baja demanda
│   ├── 8. vende la categoría con terceros ........................... Oportunidad · captura
│   └── 9. lo demás (no vende la categoría y sus gemelas sí venden
│          Arca) ..................................................... Oportunidad · expansión
│
├── accionable ....... tipo es aumento, captura o expansión, y brecha > 0
│
├── acción
│   ├── aumento ...... Impulsar: Arca ya vende, pero por debajo de tiendas parecidas
│   ├── captura ...... Ofrecer: la tienda vende la categoría con otros proveedores
│   ├── expansión .... Introducir: la tienda no vende la categoría y sus gemelas sí venden Arca
│   └── expansión con sell-in propio > 0 ... Activar: Arca ya le factura la categoría,
│                                            pero no se ve en el sell-out
│
├── confianza ........ pct_gem_ac × mínimo(1, semanas_v / 13)
├── valor_trimestral . brecha × 13 (la brecha completa en 13 semanas)
└── prioridad ........ valor_trimestral × confianza
```

La lista se ordena por prioridad. La prioridad combina cuánto se puede ganar con qué tan seguros estamos: una brecha grande en una tienda que casi no reporta, o en una categoría donde pocas gemelas venden Arca, baja en la lista.

Los tipos que no son accionables también sirven: explican por qué no conviene empujar algo. Por ejemplo, "Terreno de la competencia" significa que ni las tiendas parecidas le compran esa categoría a Arca.

## 15. SKU sugeridos

```
sugerir_skus(con, corte, opps, gemelas, n = 3)
│
├── solo para oportunidades accionables
├── lee del lago los parquet de sell-out y sell-in de la ventana (detalle por SKU)
│
├── SKU disponibles por territorio
│   ├── SKU con sell-in positivo a clientes del territorio
│   └── SKU de Arca vendidos en el sell-out del territorio
│
├── candidatos para cada tienda × categoría
│   ├── SKU de Arca que venden sus gemelas en esa categoría
│   ├── n_gemelas .... cuántas gemelas distintas lo venden
│   └── rev_gemelas .. venta semanal de esas gemelas en ese SKU
│
├── filtros
│   ├── se quitan los SKU de Arca que la tienda ya vende
│   └── se piden SKU disponibles en el territorio de la tienda
│
├── orden ........ más gemelas que lo venden primero; en empate, más venta
├── se quedan .... los 3 primeros
└── etiqueta ..... marca · segmento sabor contenido ml envase (del catálogo de sell-in);
                   si no está en ese catálogo, la categoría
```

## 16. Simulador

### Tasas de captura

Las tasas responden qué parte de su potencial logra vender una tienda cuando empieza a vender Arca en una categoría. Salen de casos reales de la historia y en el simulador se aplican a la brecha.

```
simulador.adopciones_historicas(con, corte)
│
├── por tienda × categoría de Arca, en las semanas que la tienda reportó
│   (si reportó pero no vendió la categoría, cuenta como cero)
│
├── una adopción es la primera semana que cumple todo esto
│   ├── vende Arca en la categoría esa semana
│   ├── en las 8 semanas observadas anteriores no vendió Arca
│   ├── esas 8 semanas caben en las últimas 12 semanas de calendario
│   └── hay 8 semanas observadas desde esa semana (ella y 7 más) hasta el corte
│
└── post = venta de Arca promedio en esas 8 semanas

simulador.tasas_captura(con, corte, opps)
├── a cada adopción se le pega su potencial_modelo del corte actual
├── se quedan las que tienen potencial_modelo > 1
├── tasa = post / potencial_modelo, limitada entre 0 y 1
└── escenarios
    ├── Conservador ... percentil 25 de las tasas
    ├── Medio ......... percentil 50
    └── Optimista ..... percentil 75 (suele quedar en 1 porque la tasa se limita a 1)
```

La tasa se limita a 1 para no prometer más que la brecha. Si no hubiera adopciones, se usarían 0.2, 0.4 y 0.7.

### Escenarios en el tiempo

```
simular(oportunidades elegidas, tasas)
│
├── base = venta semanal actual de Arca en esas oportunidades
├── incremental semanal por oportunidad = brecha × tasa del escenario
├── rampa de 4 semanas: 25%, 50%, 75% y luego 100% del incremental
│
├── curva de 13 semanas
│   ├── Sin acción ............ base
│   └── cada escenario ........ base + incremental × factor de la rampa
│
└── resumen
    ├── Sin acción ............ base × 13
    └── cada escenario ........ suma del incremental en las 13 semanas
                                = suma de brechas × tasa × 11.5
```

El 11.5 sale de sumar la rampa: 0.25 + 0.5 + 0.75 + 10 semanas completas. Es un estimado con tiendas comparables, no un efecto causal: las tasas vienen de tiendas que decidieron adoptar y pueden ser optimistas para el resto.

### Dónde se usa

```
simulador
├── Resumen ........... valor a 13 semanas (escenario medio, con rango) y valor por tipo
├── Tienda ............ incremental de la tienda en los tres escenarios
├── Oportunidades ..... valor estimado de lo filtrado y pestaña Simulador de impacto
└── backtest .......... validación de los rangos contra lo que vendieron las tiendas que adoptaron
```

## 17. Evaluación

### Aciertos semana a semana

Cada vez que llega una semana nueva, antes de reentrenar, revisamos si las recomendaciones de la semana anterior acertaron.

```
evaluacion.medir_aciertos(con, semanas nuevas)
│
├── oportunidades = las del proceso anterior
├── candidatos = tienda × categoría donde Arca no vendía (sem_ac = 0) y la tienda tiene evidencia
│
├── recomendaciones del sistema
│   └── top 3 por tienda, ordenando primero las accionables y luego por prioridad
├── recomendaciones de lo más vendido
│   └── top 3 por tienda según la proporción de tiendas con evidencia donde Arca vende la categoría
│
├── adopciones de cada semana nueva (adopciones_semana)
│   ├── Arca vende en la categoría esa semana
│   ├── no vendió en esa categoría en las 13 semanas anteriores
│   ├── la tienda reportó al menos 8 de esas 13 semanas
│   └── la pareja tienda × categoría estaba entre los candidatos
│
└── metricas_semana: adopciones, cuántas estaban en el top 3 del sistema,
                     cuántas en el top 3 de lo más vendido y la versión del modelo
```

### Backtest

El backtest se corre una vez al inicializar. Entrena todo con datos hasta la semana 40 y revisa qué pasó en las 13 semanas siguientes, leyendo esas semanas directo de parquet/limpio (el sistema todavía no las tiene cargadas).

```
evaluacion.backtest(con, corte = semana 40, semanas = 13, top_global = 1000)
│
├── candidatos ...... tienda × categoría sin venta de Arca, tiendas con evidencia
├── futuro (_futuro)
│   ├── sem_ac_fut .. semanas con venta de Arca en las 13 siguientes
│   ├── rev_ac_fut .. venta de Arca en las 13 siguientes
│   └── post_sem .... venta desde la primera semana con Arca / semanas observadas desde entonces
├── adoptó .......... sem_ac_fut ≥ 2 (al menos dos semanas, para no contar compras sueltas)
│
├── cinco formas de ordenar los mismos candidatos
│   ├── Modelo (prioridad) ............... nuestra prioridad
│   ├── Solo gemelas ..................... pct_gem_ac
│   ├── Clusters KMeans .................. proporción de tiendas del mismo cluster que venden
│   │                                      Arca en la categoría
│   ├── Pares canal × tamaño × zona ...... lo mismo, con los grupos fijos de la cascada
│   └── Más vendido global ............... proporción nacional que vende Arca en la categoría
│
├── métricas de cada método (_ranking)
│   ├── AUC ........... probabilidad de que un hueco que se llenó tenga más puntaje que uno que no
│   │                   (0.5 es azar, 1 es perfecto)
│   ├── precisión top . proporción de las 1,000 mejores que sí se adoptaron
│   ├── valor top ..... parte del valor adoptado que estaba en las 1,000 mejores
│   └── top 1 ......... adopciones que eran la primera opción de su tienda / total de adopciones
│
├── adopción por tipo de hueco ........ valida que la cascada distingue
├── validación del simulador
│   ├── oportunidades accionables que sí se adoptaron
│   ├── rango esperado = brecha × tasa conservadora a brecha × tasa optimista
│   └── cuántas vendieron dentro, debajo o encima del rango
│
└── se guarda como JSON en estado.backtest ... lo lee la pestaña Backtest de Modelos
```

**KMeans en el backtest.** KMeans parte a las tiendas en 6 grupos: pone 6 centros, asigna cada tienda al más cercano, mueve cada centro al promedio de sus tiendas y repite. Lo usamos solo como comparación, con las mismas entradas que un enfoque de clusters típico: raíz de la mezcla ponderada por antigüedad y tamaño. Cada tienda queda en un solo grupo, a diferencia de NMF.

## 18. Registro de modelos y parámetros de memoria

```
registro
├── registrar(tipo, modelo, datos_hasta, métrica, valor retador, valor campeón, activo, filas)
│   ├── versión = la mayor de ese tipo + 1
│   ├── guarda modelos/<tipo>_v<versión>.joblib
│   ├── si queda activo, desactiva las demás versiones de ese tipo
│   └── inserta la fila en model_runs
│
├── activo(tipo) ... lee la versión activa y la carga desde su archivo joblib
│
├── tipo arquetipos
│   ├── métrica ..... error de reconstrucción del NMF
│   └── siempre queda activo al reajustar
│
└── tipo potencial
    ├── métrica ..... pinball_q75 en tiendas de validación
    ├── filas ....... filas de entrenamiento
    └── activo ...... solo si no es peor que el campeón

parámetros (tabla parametros, se cambian en Carga semanal)
├── vida_media (4 a 52 semanas, 26 por defecto)
│   ├── pesos del entrenamiento del LightGBM
│   ├── mezcla ponderada para reajustar el NMF
│   └── mezcla del KMeans del backtest
└── alfa_perfil (0.05 a 0.9, 0.3 por defecto)
    └── memoria del perfil semanal (más alto: el perfil reacciona más rápido)
```

## 19. Copia publicada y conexión del dashboard

### Copia de consulta

La base completa pasa de 100 MB y crece cada semana, así que no cabe en GitHub. Al final de cada proceso copiamos solo las tablas que lee el dashboard.

```
db.publicar(con)
├── crea publicado/tablero_nuevo.duckdb vacío
├── copia estado, parametros, cargas, model_runs, metricas_semana, arquetipos, perfil_tienda,
│   perfil_hist, relacion_hist, gemelas, oportunidades, opp_skus, tasas_captura,
│   importancias y venta_semana
└── lo renombra a publicado/tablero.duckdb (el archivo anterior se reemplaza de una vez)
```

No se copian agg_sellout ni agg_sellin, que son lo más pesado. Por eso existe venta_semana: resume, por tienda y semana, la venta de Arca y de la competencia en las categorías de Arca, que es lo único que el dashboard necesitaba de agg_sellout.

### Cómo se conecta el dashboard

```
ui.conexion()
├── ¿existe data/arca.duckdb?
│   ├── sí ... abre la base de trabajo (lectura y escritura) y se asegura del esquema
│   └── no, pero existe publicado/tablero.duckdb
│       └── abre la copia en solo lectura (modo de solo consulta)
└── la conexión se guarda en caché (una por proceso de Streamlit)

ui.consulta(sql, parámetros)
├── ejecuta la consulta en un cursor de la conexión
├── guarda el resultado en caché con la llave (sql, parámetros, procesado_en)
└── cuando se procesa una semana, procesado_en cambia y todas las consultas se recalculan
```

En modo de solo consulta se ven todas las páginas, pero Carga semanal solo muestra el historial y explica que hace falta la carpeta parquet/limpio para crear la base. DuckDB solo deja que un proceso escriba en la base, por eso hay que cerrar el dashboard antes de correr scripts/inicializar.py.

## 20. El dashboard página por página

```
app.py
├── página: título "Arca Continental · Oportunidades", ícono de Arca, ancho completo
├── navegación superior con 6 páginas
└── cada página empieza con ui.encabezado (logo de Arca, título y subtítulo)
    y ui.exigir_datos (si no hay datos procesados, avisa y se detiene)

Resumen (vistas/resumen.py)
├── lee: tasas_captura, model_runs, venta_semana, perfil_tienda, oportunidades + opp_skus
├── indicadores
│   ├── Tiendas con datos .... tiendas con evidencia
│   ├── Participación Arca ... Arca / (Arca + competencia) en las últimas 13 semanas
│   ├── Oportunidades ........ accionables y en cuántas tiendas
│   └── Valor a 13 semanas ... simulador, escenario medio, con el rango en la ayuda
├── gráfica de líneas ........ venta semanal por tienda que reporta, Arca contra competencia
├── barras ................... valor a 13 semanas por tipo de oportunidad
├── pestañas por tipo ........ 10 oportunidades con más prioridad, con acción y SKU sugeridos
└── "Cómo se calcula" ........ definiciones de potencial, brecha, confianza, prioridad y valor

Perfiles (vistas/perfiles.py)
├── lee: perfil_tienda, arquetipos, perfil_hist, relacion_hist
├── filtros .................. zona, territorio, tamaño
├── tarjetas por arquetipo ... tiendas donde domina, participación de Arca promedio, peso promedio
├── mapa de calor ............ tiendas por arquetipo y relación con Arca
├── mapa de calor ............ mezcla promedio de arquetipos por territorio
└── tiendas que cambiaron
    ├── arquetipo dominante, contra el de hace 4 semanas
    └── relación con Arca, contra la foto anterior

Tienda (vistas/tienda.py)
├── lee: perfil_tienda, oportunidades, opp_skus, tasas_captura, venta_semana, gemelas, arquetipos
├── selector de tienda ....... ordenadas por la suma de prioridad de sus accionables
│                              (la tienda elegida queda en la dirección de la página)
├── etiquetas ................ arquetipo dominante con su peso y relación con Arca
├── datos .................... canal, tamaño, zona, territorio, prefijo postal, semanas con datos
├── indicadores .............. participación (con la ajustada y la de sus gemelas), tendencia
│                              relativa, venta semanal y venta de Arca
├── barras ................... mezcla de arquetipos (a0 … a5)
├── líneas ................... venta semanal de Arca y competencia (huecos donde no reportó)
├── oportunidades ............ incremental en los tres escenarios y tabla (solo accionables o todas)
└── tiendas gemelas .......... las 20, con su territorio, tamaño, arquetipo, relación y venta

Oportunidades (vistas/oportunidades.py)
├── lee: oportunidades (sin "Sin evidencia" ni "En potencial") + perfil_tienda + opp_skus,
│        tasas_captura
├── filtros .................. zona, territorio, categoría, tipo; arquetipo y relación aparte
│                              (sin filtro de tipo se muestran solo las accionables)
├── pestaña Lista
│   ├── indicadores .......... oportunidades, tiendas, brecha a 13 semanas, valor estimado
│   ├── barras ............... brecha a 13 semanas por categoría (10 principales)
│   ├── tabla ................ ordenada por prioridad
│   └── descarga ............. CSV para vendedores
└── pestaña Simulador de impacto
    ├── qué simular .......... las oportunidades filtradas o una tienda
    ├── cuántas .............. las N con más prioridad (500 por defecto)
    ├── indicadores .......... venta sin acción e incremental de cada escenario, con su porcentaje
    ├── gráfica .............. banda conservador a optimista, línea media y línea sin acción
    └── tabla ................ 50 tiendas con más incremental

Modelos (vistas/modelos.py)
├── lee: model_runs, metricas_semana, importancias, arquetipos, estado.backtest
├── indicadores .............. versión activa, versiones entrenadas y reemplazos,
│                              aciertos del sistema contra lo más vendido, adopciones medidas
├── pestaña Aprendizaje semanal
│   ├── aciertos acumulados del top 3: sistema contra lo más vendido
│   ├── campeón contra retador por versión
│   └── tabla de versiones del modelo de potencial
├── pestaña Backtest
│   ├── valor capturado en el top 1,000 y AUC por método (el modelo en rojo)
│   ├── tabla con todas las métricas
│   ├── tasa de adopción por tipo de hueco
│   └── validación del simulador
└── pestaña Variables
    ├── importancia de las 12 variables principales (con nombres legibles)
    └── versiones de arquetipos con su error de reconstrucción

Carga semanal (vistas/carga.py)
├── modo de solo consulta .... aviso, historial y, si existe la fuente, crear la base
├── indicadores .............. semanas de sell-out, de sell-in y fecha procesada
├── demo ..................... cargar y procesar las siguientes N semanas de demo_semanas
├── subir archivos ........... sell-out y sell-in; se guardan en data/subidas, se validan y se
│                              muestra el reporte; el botón solo se activa si no hay errores
├── cargar y procesar
│   ├── cargar_archivo de cada archivo
│   ├── procesar (forzado si no hay una semana más nueva que el corte)
│   └── se limpia el caché y se muestra si el retador quedó activo
├── memoria del modelo ....... sliders de vida media y alfa; "Guardar y reentrenar"
├── historial de cargas
└── reiniciar demo ........... con confirmación: inicializar, backtest y publicar
```

## 21. Linaje de una oportunidad

Este árbol muestra de dónde sale cada número de una fila de oportunidades, hasta los archivos originales. Es la forma más corta de ver cómo se conecta todo con todo.

```
prioridad
├── valor_trimestral = brecha × 13
│   └── brecha = máximo(potencial − actual, 0)
│       ├── actual = rev_ac de tienda_categoria
│       │   └── agg_sellout.rev_ac ◀── lago de sell-out (is_ac) ◀── archivo semanal
│       └── potencial = encoger(potencial_modelo, semanas_obs, prom_gem_ac)
│           ├── potencial_modelo = exp(LightGBM percentil 75) − 1
│           │   ├── modelo activo ◀── campeón contra retador ◀── pinball en tiendas de validación
│           │   ├── entrenado con cortes cada 4 semanas, pesados por antigüedad (vida media)
│           │   └── variables de la fila
│           │       ├── category, size, channel, zone_d ◀── dim_tiendas
│           │       ├── semanas_v, semanas_obs, tamano_ord, log_rev_no_ac ◀── tienda_base
│           │       ├── log_rev_terceros, sem_terceros ◀── tienda_categoria
│           │       ├── pct_gem_cat, pct_gem_ac, log_prom_gem_ac ◀── gemelas
│           │       │   └── vecinos más cercanos ◀── perfil + tamaño + venta
│           │       ├── pct_si_terr ◀── agg_sellin + dim_tiendas (territorio)
│           │       └── a0 … a5 ◀── perfil_hist ◀── NMF + memoria (alfa)
│           │                                       └── mezcla por categoría ◀── agg_sellout
│           ├── semanas_obs ◀── tienda_base
│           └── prom_gem_ac ◀── gemelas × tienda_categoria
└── confianza = pct_gem_ac × mínimo(1, semanas_v / 13)

tipo y acción
├── reglas de la cascada sobre semanas_v, sem_ac, brecha, potencial, pct_si_terr,
│   tiendas_ac_terr, pct_gem_cat, pct_gem_ac, sem_terceros, rev_terceros, p25_gem_cat
└── Activar ◀── si_propio ◀── agg_sellin del cliente

SKU sugeridos ◀── lago (SKU de las gemelas) + disponibilidad en el territorio − SKU que ya vende

valor en el simulador = brecha × tasa × 11.5
└── tasa ◀── adopciones históricas (agg_sellout) / potencial_modelo
```

## 22. Dependencias entre módulos

```
app.py
└── vistas/ (las corre la navegación de Streamlit)
    ├── resumen ........... ui, config, features, simulador
    ├── perfiles .......... ui, perfiles
    ├── tienda ............ ui, simulador
    ├── oportunidades ..... ui, oportunidades, simulador
    ├── modelos ........... ui
    └── carga ............. ui, config, db, ingesta, pipeline, evaluacion

arca/ui ............ config, db, simulador (streamlit, plotly)

arca/pipeline
├── ingesta ........ config
├── features ....... config
├── perfiles ....... config, features (NMF y NearestNeighbors de scikit-learn)
├── oportunidades .. config, features, ingesta, perfiles (lightgbm)
├── simulador ...... config, features
├── evaluacion ..... config, db, features, simulador (KMeans y AUC de scikit-learn)
├── registro ....... config (joblib)
└── db ............. config (duckdb)

scripts/inicializar.py .... config, db, evaluacion, pipeline, preparar_demo
scripts/preparar_demo.py .. config, db
```

## 23. Constantes del sistema (config.py)

```
rutas
├── FUENTE ............... ../parquet/limpio
├── DATOS, LAGO, SUBIDAS . data/, data/lago, data/subidas
├── BD ................... data/arca.duckdb
├── MODELOS .............. modelos/
├── DEMO ................. demo_semanas/
├── ASSETS ............... assets/
└── PUBLICADO, BD_PUBLICADA ... publicado/, publicado/tablero.duckdb

tiempo
├── CORTE_INICIAL = 29/09/2025 ... fin de la historia inicial (semana 40)
├── VENTANA = 13 ................. semanas de la ventana
├── PASO_CORTES = 4 .............. separación entre cortes de entrenamiento
├── REAJUSTE_ARQUETIPOS = 4 ...... semanas entre reajustes del NMF
├── SEMANAS_SIMULACION = 13 ...... horizonte del simulador
└── RAMPA = 4 .................... semanas para llegar al 100% del incremental

modelos y reglas
├── MIN_SEMANAS = 8 .............. evidencia mínima
├── K_ARQUETIPOS = 6 ............. arquetipos del NMF
├── N_GEMELAS = 20 ............... vecinos por tienda
├── PEER = 0.60 .................. umbral de gemelas en la cascada
├── CUANTIL = 0.75 ............... percentil del LightGBM y de la pérdida pinball
├── K_ENCOGIMIENTO = 8 ........... semanas equivalentes de la referencia en el encogimiento
├── TOP_N = 3 .................... SKU sugeridos y recomendaciones por tienda al medir aciertos
└── CATS_MARGINALES .............. SALSA PICANTE, MODULO PARENT

memoria (valores iniciales de la tabla parametros)
├── vida_media = 26
└── alfa_perfil = 0.3

sistema
└── MEMORIA_DUCKDB = 3GB
```

## 24. Glosario

**Adopción.** Una tienda empieza a vender Arca en una categoría donde no vendía. Se usa para medir aciertos, para el backtest y para las tasas del simulador, con reglas un poco distintas en cada caso, descritas en las secciones 16 y 17.

**Arquetipo.** Tipo de tienda aprendido con NMF. Es una combinación de categorías que suelen venderse juntas.

**Brecha.** Potencial menos la venta actual de Arca, por semana. Nunca es negativa.

**Campeón y retador.** El campeón es el modelo activo. El retador es el modelo recién entrenado. El retador solo reemplaza al campeón si su pérdida no es mayor.

**Confianza.** Proporción de gemelas que venden Arca en la categoría, multiplicada por la parte de la ventana que la tienda reportó.

**Copia de consulta.** publicado/tablero.duckdb, con las tablas del dashboard. Es la que va al repositorio.

**Corte.** Última semana de sell-out cargada. Todo se calcula con datos hasta ahí.

**Encogimiento.** Promedio entre un valor propio y uno de referencia, que le da más peso al propio cuanta más evidencia hay.

**Evidencia.** Haber reportado al menos 8 de las últimas 13 semanas.

**Gemelas.** Las 20 tiendas más parecidas a una tienda por perfil, tamaño y venta.

**Lago.** Carpeta data/lago con un parquet limpio por semana y por tipo de archivo. Guarda el detalle por SKU que la base agregada no tiene.

**Pérdida pinball.** Medida de error para percentiles. Castiga más quedarse corto que pasarse, en la proporción del percentil.

**Perfil.** Pertenencia de la tienda a cada arquetipo (a0 a a5), que suma 100% y se actualiza cada semana con memoria.

**Potencial.** Lo que vende de Arca en la categoría una tienda parecida a la que le va bien: el percentil 75 del LightGBM, acercado a las gemelas si hay poca historia.

**Prioridad.** Brecha a 13 semanas por confianza. Ordena todas las oportunidades.

**Relación con Arca.** Segundo eje del perfil: Leal, Mixta, Dominio de competencia, En crecimiento, En riesgo o Poca evidencia.

**Semanas observadas.** Semanas en que la tienda reportó sell-out. Las ventas se promedian por ellas.

**Tasa de captura.** Venta de Arca en las primeras 8 semanas de una tienda que empezó a venderlo en una categoría, dividida entre el potencial que le da el modelo. En el simulador se multiplica por la brecha.

**Ventana.** Las 13 semanas que terminan en el corte.

**Vida media.** Número de semanas después del cual un dato pesa la mitad al entrenar y al reajustar los arquetipos.
