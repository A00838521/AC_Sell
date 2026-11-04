# MVP: Oportunidades en punto de venta para Arca Continental

## Idea

Construimos un prototipo tipo dashboard que recibe cada semana el sell-in y el sell-out, clasifica a las tiendas (clientes de Arca) por perfiles y comportamiento, y entrena un modelo que le dice a Arca qué hacer con cada tienda: qué categorías impulsar, cuáles ofrecer, cuáles introducir y qué SKU llevar. También estima cuánto vendería Arca si ejecuta esas acciones.

Cada carga semanal actualiza los perfiles y reentrena el modelo con memoria: lo reciente pesa más, pero el historial no se olvida.

**Problema que atacamos.** Mejorar la distribución de productos de Arca a sus clientes y las recomendaciones de venta, para capturar demanda que hoy se llevan otros proveedores.

**Decisiones.** El dashboard es en Streamlit. Recomendamos por categoría y sugerimos SKU dentro de cada una. El pronóstico semanal y las alertas de abasto quedan para la fase 2.

## Lo que marca el diseño

**Volumen.** Tenemos 4,808 tiendas, 95.5% del canal tradicional, y 53 semanas de 2025. El sell-out tiene 40M filas e incluye a la competencia (is_ac), el sell-in 6.9M y el basket 12M. Todo se agrega en DuckDB antes de entrenar, así corre en una laptop de 8 GB.

**Poca evidencia en muchas tiendas.** Solo el 45% de las tiendas tiene 50 semanas o más de sell-out y el 24% tiene 12 o menos. Por eso promediamos por semana observada y acercamos los valores de las tiendas con pocos datos a los de sus tiendas parecidas.

**Grano común.** El cruce de sell-in con sell-out por sku_id no es limpio, así que el grano común es tienda por categoría, igual que en la cascada de huecos. El sell-in se lleva a categoría con el catálogo de sell-out.

**Montos.** Están indexados y no hay inventario. El simulador da estimados relativos, no pesos ni cajas.

**Categorías.** Arca solo vende en 19 de las 123 categorías del sell-out; quitamos SALSA PICANTE y MODULO PARENT por marginales y quedan 17.

## Por qué no solo clusters

Un cluster le pone a cada tienda una etiqueta fija, no dice qué hacer y no cambia con el tiempo. Nuestra propuesta cambia cuatro cosas.

**Perfiles suaves y con memoria.** Cada tienda es una mezcla de arquetipos (por ejemplo, 60% refresco y botana, 30% abarrotes) y la mezcla se actualiza cada semana.

**La acción la decide un modelo supervisado.** El perfil es entrada, no salida. El potencial lo calcula un modelo que aprende de ventas reales.

**Tiendas gemelas.** Cada tienda tiene sus propias 20 tiendas más parecidas, en lugar de grupos rígidos de canal por tamaño por zona.

**Se compara con datos.** Hicimos un backtest contra clusters KMeans, contra los pares de la cascada y contra lo más vendido.

## Arquitectura

```
Streamlit (dashboard, un solo proceso Python)
  Resumen | Perfiles | Tienda | Oportunidades | Modelos | Carga semanal
                 |  llama funciones directamente
                 v
Paquete arca/
  ingesta, features, perfiles, oportunidades, simulador, evaluacion, registro, pipeline
                 |
                 v
DuckDB (data/arca.duckdb) + Parquet por semana (data/lago/sellout, data/lago/sellin)
  hechos agregados: agg_sellout (tienda x categoría x semana), agg_sellin (cliente x categoría x semana)
  catálogos:        dim_tiendas, dim_prod_sellout, dim_prod_sellin, categorias
  resultados:       perfil_hist, relacion_hist, perfil_tienda, gemelas, arquetipos,
                    oportunidades, opp_skus, tasas_captura, importancias, venta_semana
  control:          cargas, parametros, estado, model_runs, metricas_semana
Modelos versionados en modelos/ (joblib)
Copia de consulta en publicado/tablero.duckdb (solo las tablas que lee el dashboard)
```

**Tecnologías.** Python 3.13, DuckDB, Parquet (pyarrow), pandas, scikit-learn (NMF, vecinos más cercanos y KMeans para comparar), LightGBM, Streamlit y Plotly.

**Copia de consulta.** La base completa pasa de 100 MB con la historia y crece cada semana, así que no cabe en GitHub. Al final de cada proceso copiamos a publicado/tablero.duckdb solo las tablas que lee el dashboard (unos 25 MB). Esa copia es la que va en el repositorio. Si alguien clona el proyecto sin los datos del reto, el dashboard abre la copia en modo de solo consulta. Con la carpeta parquet/limpio puede crear la base completa y cargar semanas.

## Flujo semanal

Al subir los archivos de una semana y procesarlos:

1. Se valida el archivo: columnas, tipos, duplicados, tiendas y SKU que existan en los catálogos, y si la semana es nueva o un reemplazo.
2. Se limpia con las reglas de la Entrega 1 y se guarda un parquet por semana.
3. Se recalculan los agregados de tienda por categoría solo para esa semana.
4. Se miden los aciertos: de las tiendas que empezaron a vender Arca en una categoría, cuántas tenían esa categoría en su top 3 de recomendaciones de la semana anterior. Se compara contra recomendar lo más vendido.
5. Se actualizan los perfiles con memoria. Cada 4 semanas se reajustan los arquetipos partiendo de los anteriores.
6. Se calculan features y tiendas gemelas, y se etiqueta la relación con Arca.
7. Se entrena un modelo retador y se compara contra el campeón. Solo se activa si no es peor.
8. Se recalculan oportunidades, SKU sugeridos y tasas de captura.
9. Se actualiza la copia de consulta.

**Peso por antigüedad.** Al entrenar, cada corte pesa 0.5^(semanas atrás / vida media). Con vida media de 26 semanas, lo de hace medio año pesa la mitad. La vida media se ajusta en el dashboard.

**Perfil con memoria.** perfil_t = alfa · perfil de la semana + (1 - alfa) · perfil_t-1, con alfa = 0.3. Una semana rara no le cambia el perfil a una tienda; tres o cuatro seguidas sí.

**Tiendas con poca evidencia.** valor = (n · propio + 8 · gemelas) / (n + 8), donde n son las semanas observadas.

**Campeón y retador.** Un 20% fijo de tiendas nunca entra al entrenamiento. Con ellas comparamos el modelo nuevo contra el activo usando la pérdida pinball del percentil 75. Todo queda versionado en model_runs.

## Modelos

**1. Perfiles en dos ejes**

**Qué vende.** Usamos NMF sobre la raíz cuadrada de la mezcla de venta por categoría, con todas las marcas. Salen 6 arquetipos y su nombre viene de las categorías que más sobresalen respecto al promedio: Botanas / dulces, Cervezas / bebidas de alto grado, Refrescos / botanas, Cigarros, Detergentes / aceites y grasas, y Leche blanca / galletas. En promedio el arquetipo dominante pesa 40%, así que las tiendas sí son mezclas.

**Relación con Arca.** Usamos reglas sobre la participación de Arca (ajustada hacia las gemelas), la tendencia de las últimas 4 semanas contra las 9 anteriores (dividida entre la tendencia nacional) y las semanas observadas. Las etiquetas son Leal, Mixta, Dominio de competencia, En crecimiento, En riesgo y Poca evidencia.

**Gemelas.** Son las 20 tiendas más cercanas por mezcla de arquetipos, tamaño y venta, elegidas entre tiendas con buena evidencia.

**2. Potencial y oportunidades**

**Potencial.** Es un LightGBM cuantílico (q = 0.75): lo que vende de Arca en la categoría una tienda parecida que lo hace bien. Se entrena con un corte cada 4 semanas y sus 13 semanas previas. Las variables no incluyen la venta de Arca de la propia tienda: categoría, tamaño, canal, zona, venta de la competencia en la categoría, tamaño de la tienda, porcentaje de gemelas que venden la categoría y que venden Arca, venta Arca promedio de las gemelas, cobertura de sell-in en el territorio y pesos de arquetipo.

**Brecha.** Potencial menos la venta actual de Arca (promedio semanal de las últimas 13 semanas).

**Tipo de oportunidad.** Sigue el orden de la cascada, pero con gemelas:

**Sin evidencia.** La tienda reportó menos de 8 de 13 semanas.

**Oportunidad · aumento.** Arca ya vende y la brecha es al menos 20% del potencial.

**En potencial.** Arca ya vende y está cerca de su potencial.

**No disponible.** No hay sell-in ni venta Arca de la categoría en el territorio.

**Perfil de tienda.** Menos del 60% de las gemelas vende la categoría.

**Terreno de la competencia.** Menos del 60% de las gemelas vende Arca en la categoría.

**Baja demanda.** La tienda vende la categoría con terceros, pero menos que el p25 de sus gemelas.

**Oportunidad · captura.** La tienda vende la categoría con terceros.

**Oportunidad · expansión.** La tienda no vende la categoría y sus gemelas sí venden Arca.

**Activar.** Si la expansión es en una categoría que Arca ya le factura en sell-in pero no se ve en el sell-out, la acción sugerida es Activar.

**Confianza y prioridad.** confianza = porcentaje de gemelas que venden Arca en la categoría × (semanas observadas / 13). prioridad = brecha a 13 semanas × confianza.

**SKU sugeridos.** Son los 3 SKU de Arca que venden más gemelas en esa categoría. Excluimos los que la tienda ya vende y pedimos que estén disponibles en su territorio (sell-in o venta Arca en el territorio).

**3. Simulador**

**Tasas de captura.** Buscamos tienda por categoría que pasaron de 8 semanas observadas sin Arca a venderlo y medimos su venta promedio de las 8 semanas siguientes contra su potencial. Los percentiles 25, 50 y 75 (topados en 1) son los escenarios conservador, medio y optimista: 32%, 75% y 100% de la brecha, con unas 6,800 adopciones observadas.

**Incremental.** incremental semanal = brecha × tasa, con una rampa lineal de 4 semanas. Se puede simular una tienda o cualquier selección de oportunidades. Es un estimado con tiendas comparables, no un efecto causal.

## Funciones por módulo

```
ingesta.py
  validar_archivo(con, ruta, tipo)          columnas, tipos, duplicados, llaves en catálogos, semanas
  cargar_archivo(con, ruta, tipo, nombre)   limpia, guarda un parquet por semana, registra la carga
  actualizar_agregados(con, tipo, semanas)  recalcula agg_sellout o agg_sellin de esas semanas
  cargar_dimensiones(con)                   catálogos de tiendas y productos

features.py
  peso_temporal(edad_semanas, vida_media)   0.5 ^ (edad / vida_media)
  encoger(valor, n, referencia, k=8)        acerca a las gemelas cuando hay pocas semanas
  tienda_base(con, corte)                   KPIs por tienda: semanas, venta, participación, tendencia
  tienda_categoria(con, corte)              venta total, Arca y terceros por tienda y categoría
  disponibilidad_territorio(con, corte)     cobertura de sell-in y venta Arca por territorio
  mix_semana(con, semana) / mix_ponderado(con, corte, vida_media)

perfiles.py
  ajustar_arquetipos(mix, k, previo)        NMF; con previo arranca en caliente
  asignar(modelo, mix)                      pesos de arquetipo por tienda (suman 1)
  actualizar_historial(con, modelo, semanas, alfa)   perfil con memoria semana a semana
  calcular_gemelas(perfil, base, n=20)
  etiquetar_relacion(base, gemelas)

oportunidades.py
  armar_dataset(con, corte)                 features de tienda x categoría y gemelas
  entrenar_potencial(con, corte, vida_media, campeon)   retador y comparación con el campeón
  calcular_oportunidades(df, modelo)        potencial, brecha, tipo, acción, confianza, prioridad
  clasificar_hueco(df)                      reglas de la cascada con gemelas
  sugerir_skus(con, corte, opps, gemelas)

simulador.py
  adopciones_historicas(con, corte) / tasas_captura(con, corte, opps)
  simular(opps, tasas)                      curva sin acción contra con acción y por tienda

evaluacion.py
  medir_aciertos(con, semanas)              aciertos de cada semana nueva
  backtest(con, corte)                      comparación contra clusters, pares y más vendido

registro.py
  registrar(...) / activo(con, tipo)        versiones de modelos

pipeline.py
  inicializar(corte)                        base desde cero con la historia
  procesar(con)                             flujo semanal completo
```

## Pantallas

**Diseño.** Usamos los colores de Arca Continental, rojo y blanco, y su logo en el encabezado de cada página. En las gráficas Arca va en rojo y la competencia o las otras alternativas en gris. Los mapas de calor van de blanco a rojo. La navegación está arriba para dejar todo el ancho a las tablas.

**Resumen.** Indicadores principales, venta de Arca contra la competencia, valor por tipo de oportunidad y las oportunidades con más prioridad.

**Perfiles.** Arquetipos, cruce de arquetipo con relación, mezcla por territorio y tiendas que cambiaron.

**Tienda.** Mezcla de perfil, venta semanal, oportunidades con SKU sugeridos, incremental estimado y tiendas gemelas.

**Oportunidades.** Lista filtrable que se descarga en CSV para vendedores, y simulador con escenarios.

**Modelos.** Tres pestañas: aprendizaje semanal (aciertos y campeón contra retador), backtest y variables del modelo.

**Carga semanal.** Subir archivos con su validación, cargar la siguiente semana de la demo, ajustar la memoria del modelo, ver el historial de cargas y reiniciar la demo. En la copia de consulta solo muestra el historial.

## Validación

Entrenamos con datos hasta el 29/09/2025 (semana 40) y revisamos qué huecos se llenaron en las 13 semanas siguientes: 1,186 adopciones en 25,380 huecos de 3,060 tiendas.

**Modelo (prioridad).** AUC 0.783, captura 26.0% del valor adoptado en sus 1,000 oportunidades top y acierta el top 1 por tienda en 34.6%.

**Solo gemelas.** AUC 0.782, valor 19.1%, top 1 37.4%.

**Clusters KMeans.** AUC 0.716, valor 12.7%, top 1 35.8%.

**Pares canal x tamaño x zona.** AUC 0.721, valor 12.2%, top 1 40.3%.

**Más vendido global.** AUC 0.694, valor 11.7%, top 1 36.2%.

**Lectura.** Para priorizar oportunidades a nivel nacional, el modelo captura el doble de valor que los clusters. Para elegir la mejor categoría de una sola tienda, los pares de canal por tamaño por zona aciertan un poco más. En las semanas que cargamos después del corte, el top 3 por tienda acierta alrededor de 70%, parecido a recomendar lo más vendido.

**Tipos de hueco.** Captura (15.0%), baja demanda (13.4%) y expansión (10.7%) se adoptan entre 2 y 3 veces más que terreno de la competencia (4.9%). Perfil de tienda (1.0%) y no disponible (0%) casi nunca se adoptan.

**Simulador.** De 357 oportunidades accionables que sí se adoptaron, el 42% vendió dentro del rango conservador a optimista, 28% por debajo y 30% por encima. En total vendieron 6,519 por semana contra un rango estimado de 4,656 a 14,723. El escenario medio (10,989) se pasa, así que el conservador es el más realista.

## Limitaciones

**Sin inventario.** Los montos están indexados y no tenemos inventario, así que no podemos recomendar cajas exactas.

**Sesgo de las tasas de captura.** Salen de tiendas que decidieron adoptar, así que pueden ser optimistas para el resto.

**Valor concentrado.** El valor se concentra en aumento de refrescos, por eso la lista se filtra por tipo.

**Poca evidencia.** Cerca de un tercio de las tiendas tiene poca evidencia y no recibe oportunidades.

## Fase 2

**Logística.** Pronóstico semanal por tienda y categoría con LightGBM (rezagos y calendario), demanda esperada por territorio y alertas de sobreabasto o faltante comparando la tendencia de sell-in contra sell-out.

**Combos.** Combos y promociones con el basket (pregunta III): lift entre productos de Arca y de terceros, con conteos que se acumulan semana a semana.

**Recomendación por SKU.** Recomendador por SKU con factorización (ALS) para comparar contra la sugerencia por gemelas.

**Plataforma.** API con FastAPI, frontend aparte, usuarios por rol, nombres de arquetipos editables y reentrenamiento programado.
