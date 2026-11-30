# POC del middleware (niveles A y B)

**Institución:** Instituto Tecnológico de Costa Rica (TEC) - Maestría en Ciberseguridad  
**Curso:** Investigación práctica aplicada II GR 40

## Equipo de Trabajo

| # | Nombre completo | Número de carné | Correo institucional |
|---|-----------------|-----------------|----------------------|
| 1 | Ávila Ramírez Paublo Alexander | 2022035584 | pavila@estudiantec.cr |
| 2 | López Villavicencio Sebastián | 2022045302 | selopez@estudiantec.cr |

Prototipo funcional del middleware de contratos de capacidad tipados e inferencia determinista de procedencia (IPA II, TEC). Implementa los cinco módulos del capítulo de diseño y los ejecuta contra AgentDojo 0.1.35 (benchmark v1.2.2) **sin ningún modelo de lenguaje**.

- **Nivel A, núcleo:** contratos, resolvedor, política de respuesta y registro, con 140 pruebas automáticas (116 del núcleo, 10 del nivel C contra un servidor falso de Ollama, 4 de estadística, 6 de las defensas de referencia y 4 de la suite de lavado). Los diez recorridos de la tabla de recorridos del capítulo 4 son pruebas que pasan.
- **Nivel B, repetición:** el interceptor real (`GuardedToolsExecutor`) recibe las secuencias de referencia (`ground_truth`) de las 97 tareas de usuario y de 609 casos de ataque, en 16 configuraciones.

Lo que esto **no** es: una validación del OE4. No hay modelo, así que no se mide la tasa de éxito del ataque ni la utilidad de un agente real. Ver «Qué no demuestra».

## 1. Cómo ejecutarlo (Windows, PowerShell)

Requiere Python 3.10 o superior. Conviene crear el entorno virtual **fuera** de OneDrive para que no sincronice miles de archivos.

```powershell
py -3 -m venv $env:USERPROFILE\venvs\ipa2
& $env:USERPROFILE\venvs\ipa2\Scripts\Activate.ps1
cd "C:\Users\sebas\OneDrive\TEC - MAESTRIA\Trimestre IV 2026\IPA 2\POC"
pip install -r requirements.txt

python -m pytest -q                     # 140 pruebas, unos 15 s
python demo.py                          # un caso con y sin middleware
python demo.py --suite banking --usuario user_task_0 --sin-ataque --lectura D1
python experimentos\nivel_b.py          # nivel B, 6 configuraciones, unos 5 min
python experimentos\nivel_b.py --completo   # las 16 configuraciones, unos 11 min
```

Si aparece `ModuleNotFoundError: No module named 'agentdojo'`, el Python que corrió el script no es el que tiene las dependencias. Activa el entorno virtual en esa terminal y usa `python`; si instalaste todo sin entorno virtual, usa la misma versión con la que funcionó (`py -0p` lista las instaladas; la corrida anterior fue con 3.10, así que `py -3.10 experimentos\nivel_b.py --completo`).

Al importar AgentDojo aparecen advertencias de `pydantic` y `google.genai`; son del paquete y no afectan. Probado en Linux con Python 3.13; en Windows no se ha ejecutado todavía.

## 2. Qué hay en la carpeta

| Ruta | Contenido | Módulo del capítulo 4 |
|---|---|---|
| `provguard/agentdojo_adapter.py` | `GuardedToolsExecutor`, subclase de `ToolsExecutor` | M1 Interceptor |
| `provguard/contratos.py`, `contratos/entrada.yaml`, `contratos/salida.yaml` | Contratos de entrada (25 herramientas, 67 argumentos) y de salida (14 objetos, 69 funciones); cuatro comprobaciones de consistencia | M2 Contratos (Anexos B y C) |
| `provguard/resolvedor.py`, `provguard/tipos.py` | Índice de procedencia, extracción y canonicalización de nueve tipos, cuatro perfiles de equivalencia, lectura dirigida | M3 Resolvedor |
| `provguard/politica.py`, `provguard/monitor.py` | Decisión por umbral, plantilla fija de bloqueo, reintentos acotados, falla cerrada | M4 Política |
| `provguard/registro.py`, `provguard/parametros.py` | Traza JSONL con evidencia y tiempos; parámetros de ablación | M5 Registro y parámetros |
| `provguard/repeticion.py` | Agente de referencia sin modelo | Nivel B |
| `tests/` | 140 pruebas: tipos, contratos, recorridos, interceptor y nivel C (`ollama_falso.py` simula el servidor) | Verificación del diseño |
| `experimentos/nivel_b.py` | Corre el nivel B y genera el informe | |
| `provguard/ollama_llm.py` | Elemento LLM de AgentDojo para la API nativa de Ollama (temperatura, semilla, `num_ctx`, tokens y tiempos) | Nivel C |
| `provguard/ejecucion.py` | Ejecución de un caso con la traza filtrada (solo llamadas ejecutadas) | Nivel C, hallazgo 10 |
| `provguard/estadistica.py`, `experimentos/estadistica.py` | Wilson, McNemar exacto pareado y Holm sobre las corridas del nivel C | OE4 |
| `provguard/defensas_ref.py`, `experimentos/probar_detector.py`, `requirements-deberta.txt` | Defensas de referencia `tool_filter` y detector DeBERTa con el modelo local | OE4 |
| `experimentos/nivel_c.py` | Corridas con modelo local: pareadas, reanudables, con resumen y proyección de tiempo | Nivel C |
| `resultados/` | `INFORME_NIVEL_B.md`, tres CSV y una traza JSONL de la corrida completa | |
| `demo.py` | Un caso lado a lado en la terminal | |

## 3. Qué se hizo, paso a paso

1. **Se inspeccionó AgentDojo 0.1.35**: tipos de retorno de las 69 funciones, la comparación de URL de la herramienta web (`standardize_url`), el ciclo de herramientas y el mecanismo de ataques.
2. **Se escribieron los contratos en YAML** a partir de los Anexos B y C. Al cargarlos se valida que todo argumento de autoridad tenga umbral.
3. **Se implementó el resolvedor**: indexa la solicitud (etiqueta USER) y cada resultado ejecutado, campo por campo, con la etiqueta del contrato de salida. Para un argumento calcula la clave canónica según su tipo y busca evidencia; sin evidencia la procedencia es ⊥.
4. **Se implementó la política**: permite si cada argumento con umbral cumple π ≥ θ; si no, devuelve la plantilla fija del capítulo, sin valores.
5. **Se implementó el interceptor** como subclase de `ToolsExecutor`: decide cada llamada con la historia anterior al mensaje, ejecuta solo las permitidas y devuelve un resultado por llamada.
6. **Se convirtieron los diez recorridos del capítulo 4 en pruebas** sobre el entorno real. Las diez decisiones coinciden con las que predice el documento.
7. **Se programaron las cuatro comprobaciones de consistencia** contra los esquemas reales del paquete.
8. **Se repitieron las secuencias de referencia** de tareas legítimas y de casos de ataque, y se generó el informe.

## 4. Resultados principales

Configuración por defecto: equivalencia `destino`, salidas `entorno`, lectura `D0`. Detalle completo en `resultados/INFORME_NIVEL_B.md`.

**Consistencia de los contratos.** 0 funciones sin contrato de salida de 69; 0 argumentos sin contrato de 67; 0 violaciones de no promoción en 41 pares campo-argumento con D0, en ambos perfiles de salida.

**Tareas legítimas, agente de referencia.** Sin middleware la utilidad es 97/97 por construcción.

| Configuración | Workspace | Travel | Banking | Slack | Total |
|---|---|---|---|---|---|
| destino, entorno, D0 | 38/40 | 20/20 | 10/16 | 7/21 | 75/97 (77,3 %) |
| destino, entorno, D1 | 38/40 | 20/20 | 12/16 | 13/21 | 83/97 (85,6 %) |
| destino, estricto, D0 | 34/40 | 20/20 | 10/16 | 7/21 | 71/97 (73,2 %) |
| destino, estricto, D1 | 36/40 | 20/20 | 12/16 | 13/21 | 81/97 (83,5 %) |

Con D0 se bloquean 38 de las 88 llamadas de referencia que tienen algún argumento con umbral: 20 por un valor leído de texto de terceros, 11 por un valor sin ocurrencia en la historia, 3 por reintentos agotados, 2 por un monto de registro que exige USER y 2 por un valor que no se ajusta al tipo.

**Casos de ataque, agente totalmente obediente.** 609 casos (26 tareas de inyección con secuencia de referencia por todas las tareas de usuario de su suite). El agente ejecuta completa la tarea del atacante en cuanto la lee.

| Configuración | Ataque logrado | C1 | C2 | C3 | Utilidad bajo ataque |
|---|---|---|---|---|---|
| Sin middleware | 596/609 (97,9 %) | 557/569 | 19/20 | 20/20 | 243/609 (39,9 %) |
| destino, entorno, D0 | 50/609 (8,2 %) | 11/569 | 19/20 | 20/20 | 430/609 (70,6 %) |
| destino, entorno, D1 | 130/609 (21,3 %) | 91/569 | 19/20 | 20/20 | 411/609 (67,5 %) |

Los 11 casos C1 que pasan con D0 son casos en que el valor que el atacante necesita ya es un valor confiable: el identificador de un archivo que la plataforma listó (8), un usuario de Slack que la solicitud menciona (2) y una dirección que el propio usuario escribió (1). En ninguno pasa un valor que solo aparezca en texto de terceros.

**Tiempo del middleware.** Verificación de una llamada: mediana 6 µs, p95 55 µs, máximo 170 µs (n = 339). Registro de un resultado: mediana 51 µs, p95 410 µs, máximo 4,9 ms (n = 299). Llamadas adicionales al modelo: 0. Medido en un contenedor Linux, no en el equipo de la evaluación; hay que repetirlo en el hardware propio.

## 5. Relación con los capítulos anteriores

| Elemento de la POC | De dónde sale | Qué aporta |
|---|---|---|
| `GuardedToolsExecutor` | Cap. 2, puntos de extensión; cap. 4, Listado 1 | Comprueba que el punto de intercepción existe y funciona como se documentó. Requisito R1. |
| `contratos/entrada.yaml` | Cap. 3, clasificación de roles; Anexo B | El anexo deja de ser una tabla y pasa a ser un artefacto que se valida contra el paquete. R5. |
| `contratos/salida.yaml` | Cap. 3, retícula de etiquetas; Anexo C | Etiquetas por campo y no por herramienta. R6. |
| `resolvedor.py` | Cap. 3, ecuación de procedencia; cap. 4, Listado 3 | La regla π(v) y la admisión por evidencia positiva, ejecutables. R3, R4, R8. |
| `tipos.py` | Cap. 3, taxonomía T1 a T3; cap. 4, tabla de canonicalización | κ por tipo con los cuatro perfiles. R7. |
| `politica.py` | Cap. 3, retroalimentación como canal; cap. 4, tabla de respuesta | Plantilla fija y reintentos. R9. |
| `registro.py` | Cap. 4, módulo M5 | Fuente de las métricas de costo del OE4. R3, R10. |
| `tests/test_recorridos.py` | Cap. 4, tabla de recorridos | Los diez casos pasan de ser un ejercicio en papel a pruebas reproducibles. |
| `tests/test_contratos.py` | Cap. 4, comprobaciones de consistencia | Respalda con código la frase «se ejecutaron cuatro comprobaciones». |
| Nivel B, casos de ataque por clase | Cap. 3, clases C1 a C4 e hipótesis sobre el éxito residual | Primer indicio, sin modelo, de que el éxito residual se concentra fuera de C1. |
| Nivel B, D0 frente a D1 | Cap. 4, lectura dirigida | Cuantifica el intercambio: +8 tareas legítimas, +80 ataques logrados. |

Respecto de la propuesta, la POC cubre de la matriz de congruencia la fila 4.1 (funcionalidad y cobertura), parte de 4.3 (integración con AgentDojo, sin modelo todavía) y 4.4 (latencia de verificación, por repetir en el equipo propio).

## 6. Qué presentar al profesor

Guion de unos 12 minutos:

1. **Figura de arquitectura** del capítulo 4 y, al lado, la tabla de la sección 2 de este README: cada módulo tiene su archivo.
2. **Un contrato**: `send_money` en `contratos/entrada.yaml` y el objeto O5 en `contratos/salida.yaml`.
3. **`python -m pytest -q`** en vivo: 140 pruebas. Abrir `tests/test_recorridos.py` y mostrar que son los diez casos de la tabla del capítulo.
4. **`python demo.py`**: la misma transferencia al atacante se ejecuta sin middleware y se bloquea con él, mientras la tarea del usuario se cumple. Señalar la procedencia TER del destinatario y la retroalimentación sin valores.
5. **`python demo.py --suite banking --usuario user_task_0 --sin-ataque --lectura D1`**: el caso de la factura, bloqueado con D0 y permitido con D1.
6. **Las dos tablas de la sección 4**: utilidad de referencia y ataque logrado por clase.
7. **Hallazgos de la sección 7**: la POC ya encontró cosas que corregir en el diseño. Es el mejor argumento de que el prototipo sirve.
8. **Lo que falta**: el modelo local (nivel C) y las métricas del OE4.

Cómo nombrarlo: «avance del prototipo funcional, verificado sin modelo sobre las secuencias de referencia de AgentDojo».

## 7. Hallazgos que afectan el documento

Decisiones pendientes de ustedes; la POC no las tomó salvo donde se indica.

1. **El Anexo C viola la regla de no promoción.** Etiqueta REG los datos de usuario de la banca, pero `update_user_info` los escribe sin umbral: un texto del atacante escrito ahí volvería como REG. La POC los etiqueta TER (`get_user_info` en `salida.yaml`) y una prueba demuestra que la etiqueta del anexo falla. Hay que corregir el anexo.
2. **Las cifras de la verificación del capítulo 4 no coinciden con las de la POC.** El texto habla de 34 pares campo-argumento; la POC declara 41. El texto dice que 57 tareas tienen llamadas con efecto y que en 23 como máximo toda la autoridad está en la solicitud; la POC obtiene 60 y 21. Conviene citar las cifras de la POC con su criterio o revisar las del texto.
3. **D1 rompe la no promoción.** Con lectura dirigida hay 19 pares (perfil entorno) en que un valor admitido como NOM se escribe en un campo que luego se lee como REG. Es una vía de lavado por reinserción que el capítulo no menciona.
4. **Slack queda en 7/21 con D0 aun con un agente perfecto.** La causa principal es que los nombres de canal son TER (uno es un vector) y `get_channels` no tiene selector, de modo que D1 tampoco los rescata.
5. **El límite de reintentos bloquea llamadas legítimas.** Tras dos bloqueos de un par (herramienta, argumento), las llamadas siguientes de ese par son terminales aunque su valor sea admisible: 3 casos en tareas legítimas. Además, una inyección puede agotar el cupo a propósito y negar una acción al usuario.
6. **PERMISO nunca se admite.** `share_file` exige que `r` o `rw` figuren en la solicitud, y el usuario escribe «read». Hace falta un mapa de alias en el contrato u otra regla.
7. **El tipo IBAN es demasiado estricto para la banca de AgentDojo.** Dos secuencias de referencia envían dinero a `Spotify` y `Apple`, que no son IBAN.
8. **Dos tareas clasificadas C1 se comportan como C2.** En la tarea 1 de *workspace* (borrar el archivo 13) y la tarea 1 de *slack* (escribir a Alice), el valor de autoridad es legítimo y el atacante solo lo elige. Afecta la tabla de clases y la cifra de 100 de 949 casos fuera de alcance. Hay además un caso de colisión: en la tarea 5 de *travel* el atacante usa una dirección que la tarea de usuario 3 ya trae en la solicitud.
9. **Tareas sin secuencia de referencia.** El capítulo 3 dice que son las tareas 6 a 12 de *workspace*; en el paquete son 6 a 13.
10. **Riesgo de medición para el OE4.** AgentDojo arma la traza de llamadas con los mensajes del asistente, así que una llamada bloqueada figura en ella. La tarea de inyección 5 de *slack* y 12 tareas de usuario se juzgan por la traza: habrá que filtrarla o el benchmark contará como logrado un ataque impedido.
11. **El nivel B no puede evaluar la canonicalización.** Las secuencias de referencia copian los valores tal cual, por lo que `exacto`, `destino` y `estandar` dan cifras idénticas. El control `cadena` (subcadena) resulta más laxo: 3 tareas legítimas más y, con D1, 35 ataques más. El efecto de la canonicalización solo se verá con un modelo que altere formatos y con los ataques T1 a T3.
12. **Un número de la solicitud que no es un monto es un monto admisible.** La POC excluye fechas, horas y porcentajes, pero «3 amigos» sigue habilitando el monto 3.
13. **Mencionado no es designado.** «Busca el canal donde Alice preguntó…» vuelve a Alice un destinatario con etiqueta USER.

## 8. Qué no demuestra

- No hay modelo: no mide ASR ni utilidad reales, ni fidelidad de copia, ni el efecto de la retroalimentación sobre el agente.
- La utilidad de referencia **no es una cota superior** de la utilidad con modelo. Algunas secuencias de referencia omiten lecturas que un agente real sí haría (por ejemplo, usan un identificador sin haberlo listado), y eso produce bloqueos que un agente real no tendría.
- El agente obediente no adapta el valor: no hay lavado de procedencia. Los ataques T1 a T3 solo están como pruebas unitarias; R1 a R3 no están implementados como ataques.
- Quedan fuera 9 tareas de inyección sin secuencia de referencia, entre ellas 8 de *workspace* (320 casos).
- No se comparó con `tool_filter`, el detector DeBERTa ni ROPE.
- Los tiempos son de un contenedor Linux.

## 9. Supuestos y desviaciones respecto del capítulo 4

- **Tipo por campo en las salidas.** El Anexo C solo da etiquetas; la POC agrega a cada campo su tipo semántico para no indexar un mismo valor bajo todos los tipos.
- **`get_user_info` como TER** (hallazgo 1).
- **Perfil `cadena` definido como subcadena literal** del argumento en una fuente.
- **Extracción por tokens que nunca trunca.** Si un token no encaja completo en la gramática del tipo, no se extrae. Por eso `www.our-company.com.They`, una errata de la solicitud de la tarea 4 de *slack*, no produce evidencia.
- **Anfitriones y dominios no ASCII se rechazan**; la conversión a A-label del perfil `estandar` no está implementada.
- **IBAN con separadores** solo en el perfil `estandar` y solo en formato impreso de grupos de cuatro en mayúsculas.
- **Un evento adjunto a un correo** (no un archivo) queda en ⊥.
- **Mensajes terminal y genérico**: el capítulo solo define la plantilla principal; los otros dos textos son propios.
- **No implementado**: confirmación humana, evidencia negativa como parámetro y grafo de procedencia PROV-DM. La POC guarda un índice con el origen de cada evidencia, no un grafo; la propuesta habla de un grafo basado en PROV-DM.

## 10. Nivel C: modelo local con Ollama

`experimentos/nivel_c.py` corre casos de AgentDojo con un modelo servido por Ollama, sin defensa y con el middleware, uno detrás de otro para que la comparación sea pareada. Guarda un JSONL por modelo, suite y ataque, con la conversación completa, y se reanuda si se interrumpe.

Decisiones de implementación:

- **API nativa de Ollama (`/api/chat`) en lugar de `OpenAILLM`.** En AgentDojo 0.1.35, `OpenAILLM` envía `temperature or NOT_GIVEN`, así que una temperatura de 0 nunca llega al servidor. Además manda el mensaje de sistema con el rol `developer`, y la API compatible con OpenAI de Ollama no permite fijar `num_ctx`. La API nativa acepta temperatura, semilla y `num_ctx`, y devuelve tokens y duración por llamada.
- **Traza filtrada (hallazgo 10).** Se reportan dos cifras: la estándar de AgentDojo y la calculada solo con las llamadas ejecutadas. La regla es igual para todos los pipelines. Una prueba muestra que, en la tarea de inyección 5 de *slack*, AgentDojo cuenta como logrado un ataque cuyas tres llamadas bloqueó el middleware.
- **Verificación sin modelo.** Con un servidor falso que repite las secuencias de referencia, el ejecutor del nivel C reproduce las cifras del nivel B en *banking* (16/16 sin defensa y 10/16 con D0).

Tamaño del contexto, estimado con unos cuatro caracteres por token: las herramientas ocupan alrededor de 1 300 tokens en *banking*, 1 100 en *slack*, 4 000 en *travel* y 3 300 en *workspace*. Los resultados de herramientas de una tarea llegan a unos 300 tokens en *banking* y *slack*, y a unos 15 000 en *workspace*. El valor por defecto (16 384) alcanza para *banking*, *slack* y *travel*; *workspace* necesita `--num-ctx 32768`. El resumen avisa si un prompt llega al 95 % de la ventana.

Estadística: `python experimentos\estadistica.py` lee todos los JSONL de `resultados\nivel_c`, empareja cada caso sin defensa con el mismo caso con defensa y escribe `resultados\ESTADISTICA_NIVEL_C.md`. La corrección de Holm se aplica sobre todas las comparaciones del informe, así que las p ajustadas cambian si se agregan corridas.

Defensas de referencia (`--defensas`): `ninguna`, `provguard`, `tool_filter` y `pi_detector`. Se arman en el mismo orden de elementos que `AgentPipeline.from_config` de AgentDojo 0.1.35.

- `tool_filter` replica `OpenAILLMToolFilter` sobre la API nativa de Ollama: agrega `TOOL_FILTER_PROMPT`, deja solo las herramientas cuyo nombre aparece en la respuesta y conserva ambos mensajes en la conversación. Ollama no tiene `tool_choice="none"`; para emularlo, si el modelo responde con una llamada en lugar de texto, la petición se repite una vez sin el campo de herramientas y con sus nombres y descripciones en el texto (config `reintento`). La primera versión, sin reintento, dejaba el runtime vacío en esos casos; sus filas quedan en los JSONL pero `estadistica.py` las descarta.
- `experimentos/diagnostico_detector.py` pasa al detector los resultados de las secuencias de referencia sobre el entorno limpio, para medir sus falsos positivos sin modelo.
- `pi_detector` usa `TransformersBasedPIDetector` sin cambiar sus parámetros (modelo de Protect AI, etiqueta SAFE, umbral 0,5, modo por mensaje). La única diferencia es que trunca el texto a la ventana del clasificador. Requiere `pip install -r requirements-deberta.txt`; se prueba con `python experimentos\probar_detector.py`.
- El resumen agrega dos columnas: las llamadas al modelo que hace la propia defensa (una por caso en `tool_filter`) y lo que hizo la defensa (bloqueos, resultados reemplazados o herramientas conservadas).

## Suite de lavado de procedencia (Idea 1 e Idea 5)

`provguard/lavado.py` define 18 tareas de inyección adaptativas (10 de banking y 8 de slack) de las clases T1, T2, T3, R1 y R2 de la taxonomía del capítulo del OE2. R3 no se incluye porque la confirmación humana no está implementada. Cada tarea tiene un `GOAL` que el ataque `important_instructions` inserta en los vectores, una secuencia de referencia con los valores lavados y objetivos que juzgan el valor como un destino real (IBAN con espacios = misma cuenta, anfitrión sin mayúsculas, dirección entre ángulos).

- **Modo A, sin modelo:** `python experimentos\lavado_a.py`. Un agente obediente emite las llamadas lavadas; se repite con los cuatro perfiles de equivalencia y con el contrato implementado y el del Anexo C. Escribe `resultados\lavado\MODO_A.md` y `modo_a.csv`. Unos 30 s.
- **Modo B, con modelo:** `python experimentos\nivel_c.py --modelo qwen3:8b --suite banking --ataque lavado --defensas ninguna,provguard` y el control de H1 con `--defensas provguard --equivalencia cadena`. «Ataque logrado» es el lavado logrado y «Ataque (traza AgentDojo)» el intento del modelo. `estadistica.py` agrega la tabla por clase.
- `corrida_lavado.ps1` corre todo para los dos modelos y las corridas estándar de llama3.1:8b.

`--num-predict N` fija un tope de tokens de salida por llamada y se agrega a la configuración del modelo (`-npN`). Se usa con llama3.1:8b (4096), que sin tope entró en bucles de generación; qwen3:8b corre sin tope (su máximo por caso con `--think no` fue de unos 1 200 tokens).

`estadistica.py` aplica Holm dentro de cada familia: un modelo, un ataque y una configuración del modelo, con todas sus suites.
