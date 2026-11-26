# ATLAS — Especificación técnica y plan de implementación (v4)

**Fecha:** 2 de noviembre de 2026<br>
**Estado:** arquitectura acordada; implementación desde cero<br>
**Objetivo:** construir y evaluar un sistema de análisis de datos mediante lenguaje natural sobre PostgreSQL y CSV, comparando una arquitectura determinista basada en QueryPlan (B, **baseline**) y otra agentic basada en herramientas (C), con controles de seguridad, semántica asistida y evaluación reproducible.

> **Regla del proyecto:** primero un núcleo comprobable; Azure, RAG y las ampliaciones de producto no deben bloquear la finalización del benchmark B/C.

---

## 1. Decisiones cerradas

1. **B es el baseline**: LLM → `QueryPlan` estructurado y acotado → validación → compilador SQL determinista → ejecución read-only → respuesta.
2. **C es la alternativa**: LangGraph con herramientas de esquema/consulta/operaciones de análisis; autonomía limitada, un intento de reparación y aclaración al usuario ante ambigüedad material.
3. **Comparación justa**: mismos datasets, preguntas, modelo base, límite de herramientas/intentos, acceso autorizado a metadatos y políticas de seguridad. Documentar las diferencias inevitables.
4. **Fuentes**: PostgreSQL remoto y archivos CSV (importados a PostgreSQL para un contrato de consulta común). Prioridad: PostgreSQL primero; CSV después.
5. **Semántica en la conexión**: descubrir el esquema, claves y comentarios de BD; combinarlo con un **contexto operacional explícito** que aporte quien conecta la fuente; pedir al LLM un **borrador** de descripciones, sinónimos, métricas y fórmulas. Exponer ese borrador para **revisión y edición**.
6. **No inventar autoridad empresarial**: lo inferido por el LLM se marca `suggested` y **no es una definición autorizada** hasta su revisión. La falta de contexto no se rellena con certezas falsas.
7. **Persistencia separada**: el catálogo técnico y semántico reside en tablas propias de ATLAS; el checkpoint de LangGraph mantiene estado conversacional y ejecuciones, **no es la fuente de verdad del catálogo**.
8. **Permisos**: el usuario de la base de datos origen tiene lectura limitada; SQL validado por parser/AST y sujeto a políticas, timeout, límite de filas y credenciales mínimas; la validación no sustituye permisos de BD.
9. **Evaluación desde el principio**: cuatro dominios, 20 preguntas por dominio (80 en total), métricas de exactitud, seguridad, latencia y coste; conjunto de seguridad/adversarial separado.
10. **Ciclo de vida de la información**: separar trazas, evaluaciones, incidencias, memoria episódica, semántica, procedimental y checkpoints; retención proporcional al valor y riesgo, sin introducir limpieza autónoma del LLM en el MVP.
11. **Mejora supervisada, posterior al benchmark**: comparar éxitos y fallos recientes por categoría y versión, preservar regresiones históricas y proponer cambios con pruebas; no permitir cambios automáticos en políticas o definiciones aprobadas.
12. **Cloud opcional**: integración posterior de Azure Functions y Blob Storage/ADLS Gen2 (Parquet y validación de calidad), sin depender de Microsoft Fabric para el MVP.

## 2. Qué es y qué no es ATLAS

ATLAS acepta preguntas en español sobre datos estructurados, planifica y ejecuta consultas bajo permisos mínimos, presenta resultados con trazabilidad y pregunta cuando la información no permite resolver la ambigüedad. Su valor de portfolio está en la ingeniería, las comparativas reproducibles y el análisis de fallos.

**No incluye en el MVP:** permisos corporativos granulares multiusuario, editor visual de métricas sofisticado, actualizaciones autónomas de reglas empresariales, ingestión continua de cualquier conector, RAG vectorial para metadatos, Microsoft Fabric en ejecución permanente, ni ejecución de escrituras originadas por un LLM.

## 3. Stack

- **Python 3.12+**, `uv`, Pydantic v2, FastAPI, SQLAlchemy 2.x, Alembic, psycopg, PostgreSQL, Docker Compose.
- **LangGraph** para flujos y reanudación; LangSmith para trazas y evaluación (opcional según uso/coste). API del proveedor de LLM configurable.
- **SQL parser** con `sqlglot` para inspección AST, complementado con allowlist de objetos y DB read-only.
- **Frontend mínimo**: React/Next.js + MUI (o un formulario provisional si la UI impide avanzar); FastAPI como API de catálogo/consultas.
- **Tests:** pytest, fixtures SQL y datasets con respuestas SQL de referencia; GitHub Actions cuando el núcleo funcione.
- **Azure extensión**: Functions (programación de ingesta), Blob/ADLS Gen2, Parquet, calidad de datos; IaC y despliegue después.

## 4. Arquitectura lógica

```text
[Usuario: pregunta / conecta fuente / edita metadatos]
                         |
                [UI / REST FastAPI]
                         |
           [Registro de fuentes de datos]
                         |
       +-----------------+----------------------+
       |                                        |
[Descubrimiento SQLAlchemy]                [CSV -> staging -> PG]
       |                                        |
       +----------------> [Catálogo técnico] <--+
                              |
                   [Contexto operacional]
                              |
                 [LLM: borrador semántico]
                              |
              [Edición / aprobación por usuario]
                              |
          [Catálogo semántico versionado en PG]
                              |
                      [Context Builder]
                              |
             +----------------+----------------+
             |                                 |
       [B: QueryPlan]                   [C: Tools + Graph]
             |                                 |
             +---------- [SQL policy] ----------+
                             |
                   [Read-only executor]
                             |
                   [Respuesta + evidencia]
                             |
                   [Benchmark / trazas]
```

**Aislamiento de BD**: distinguir `atlas_app_db` (catálogo, sesiones, evaluaciones, checkpoint) de las bases de datos de origen; para el desarrollo pueden ser dos bases del mismo servidor PostgreSQL, pero con roles y credenciales distintos.

## 5. Flujo de incorporación de una fuente y semántica editable

### 5.1 Conexión

1. Usuario registra una conexión PostgreSQL con credenciales read-only, o sube un CSV.
2. Backend verifica conexión y permisos; **no registra contraseñas en logs ni las incluye en prompts**. Guardar secretos de forma segura (entorno/secret manager; en MVP local evitar almacenamiento en claro).
3. SQLAlchemy `Inspector` obtiene esquemas, tablas visibles, columnas, tipos, PK/FK, constraints y comentarios *cuando existan*. Algunos metadatos pueden no estar declarados: no inventar claves foráneas.
4. Se crea `schema_snapshot` con timestamp, fingerprint y ámbito autorizado. En CSV, registrar encabezados, tipos inferidos y advertencias de calidad.
5. El usuario puede incluir contexto operacional opcional: descripción del negocio, significado de estados, periodo fiscal, criterios de métricas, convenciones temporales. Puede importarlo como texto/YAML o editarlo.

### 5.2 Generación semántica

6. **Semantic Draft Generator** recibe únicamente metadatos autorizados + contexto operacional suministrado. Muestras de filas son **opt-in**, limitadas, con enmascarado de datos sensibles y nunca una necesidad obligatoria.
7. El modelo devuelve **JSON/Pydantic estructurado**: descripciones, sinónimos, posibles métricas, expresiones conceptuales, dependencias, ambigüedades, evidencias de procedencia y preguntas pendientes.
8. Backend valida forma, referencias a columnas reales, tipos, dependencias y coherencia básica. Una fórmula propuesta no se ejecuta ni se considera SQL seguro automáticamente.
9. Se guarda una versión `suggested` con origen `llm`, versión del modelo, snapshot de esquema y referencias a información que la respalda. Si hay definición preexistente, **no se sobreescribe automáticamente**.
10. UI presenta el borrador editable y permite: aprobar, rechazar, modificar, añadir notas, proponer términos alternativos, y regenerar elementos seleccionados.

### 5.3 Uso en las consultas

11. `Context Builder` carga el esquema actual y las definiciones **verificadas** relevantes; las sugerencias no verificadas pueden aparecer en UI, pero no deben presentarse a B/C como autoridad empresarial. Una modalidad experimental con sugerencias se etiqueta explícitamente.
12. Si una pregunta tiene interpretación insuficiente (ej., «mejores clientes» sin criterio aprobado), B o C **solicita aclaración**. No convertir preferencias de una conversación en definiciones organizativas sin confirmación expresa.
13. Cuando el usuario modifica una definición, la nueva versión queda registrada y se usa en las siguientes consultas; mantener procedencia, control de versiones y posibilidad de reversión.
14. Ante cambios de esquema, comparar fingerprints y marcar definiciones afectadas como `stale` para revisión. No borrar decisiones previas silenciosamente.

### 5.4 Ejemplo concreto

- Esquema: `pedidos(importe, fecha_pedido, estado, cliente_id)`, `devoluciones(importe_devuelto, pedido_id)`.
- Contexto operacional: «solo los pedidos COMPLETADO computan ventas; las devoluciones reducen facturación».
- El LLM **sugiere** `facturacion_neta = suma de pedidos completados − devoluciones asociadas`, marcando dudas sobre fechas y granularidad.
- El usuario revisa fechas, joins y la regla de deduplicación y aprueba la definición.
- Pregunta «cinco mejores clientes»: **no se asume** que «mejor» equivale a facturación neta salvo que esa regla haya sido aprobada. En ausencia de ella, se pregunta.

### 5.5 Cómo se editan realmente los metadatos

No se editan directamente «en la memoria del LLM». **Frontend** (formulario MUI) → **API FastAPI** (`PATCH /data-sources/{id}/semantic-definitions/{definition_id}`) → **PostgreSQL** (revisión nueva). LangGraph consulta el catálogo a través de un servicio `SemanticCatalog` cada vez que prepara el contexto. Esto es viable con las herramientas elegidas.

La memoria conversacional usa checkpoints de LangGraph, identificados por `thread_id`; el catálogo semántico es conocimiento durable de la aplicación, sujeto a revisión. No mezclar ambos tipos de persistencia.

## 6. Modelo de datos mínimo (ATLAS app DB)

- `data_sources`: `id`, `kind`, `name`, `connection_reference`, `created_at`, `status`.
- `schema_snapshots`: `id`, `data_source_id`, `fingerprint`, `schema_json`, `captured_at`.
- `operational_contexts`: `id`, `data_source_id`, `text`, `version`, `created_at`.
- `semantic_definitions`: `id`, `data_source_id`, `kind` (`description|synonym|metric|business_rule`), `key`, `value_json`, `status` (`suggested|verified|rejected|stale`), `source` (`database|user|llm|imported`), `evidence_json`, `schema_snapshot_id`, `current_revision_id`.
- `semantic_revisions`: `id`, `definition_id`, `revision`, `before_json`, `after_json`, `author_type`, `created_at`, `reason`.
- `query_runs`: `id`, `architecture`, `dataset_id`, `question`, `result_metadata`, `cost_estimate`, `latency_ms`, `trace_id`, `created_at`, `agent_version`, `context_version`, `schema_snapshot_id`, `task_category`, `outcome_status`; distinguir estado operacional de corrección evaluada.
- `eval_cases`, `eval_runs`, `eval_results`: dataset y pregunta, respuesta verificada, resultado medido y evidencia.

**MVP simplificado:** se pueden fusionar revisiones en una tabla de eventos JSON si Alembic/migraciones consumen demasiado tiempo, pero conservar historial suficiente para auditar ediciones.

## 7. Contratos y API (mínimo)

### Tipos Pydantic

- `DataSourceCreate`, `SchemaSnapshot`, `OperationalContextInput`.
- `SemanticDefinitionDraft`, `SemanticDefinitionPatch`, `SemanticDefinitionReview`.
- `QuestionInput`, `QueryPlan`, `QueryExecution`, `Answer`.
- `EvaluationCase`, `EvaluationResult`.

`QueryPlan` delimita: tablas autorizadas, columnas, proyecciones, filtros tipados, JOIN explícitos, GROUP BY, agregaciones permitidas, ORDER BY y LIMIT. Rechazar construcciones no soportadas; no ampliar la gramática por accidente.

### Endpoints orientativos

```text
POST   /data-sources                         Registrar fuente
POST   /data-sources/{id}/introspect         Inspeccionar esquema
GET    /data-sources/{id}/schema             Ver snapshot
PUT    /data-sources/{id}/operational-context
POST   /data-sources/{id}/semantic-draft     Generar borrador
GET    /data-sources/{id}/semantic-definitions
PATCH  /data-sources/{id}/semantic-definitions/{def_id}
POST   /data-sources/{id}/semantic-definitions/{def_id}/review
POST   /questions                            Consultar B o C
POST   /questions/{run_id}/resume            Aclaración / HITL
POST   /evaluations/run                      Ejecutar benchmark
GET    /evaluations/{id}/results             Resultados
```

### Pantalla mínima «Conectar fuente»

- Paso 1: configurar origen y probar acceso.
- Paso 2: visualizar tablas y columnas descubiertas.
- Paso 3: introducir/importar contexto operacional (opcional).
- Paso 4: generar borrador semántico (botón; gasto LLM visible).
- Paso 5: revisar en una tabla editable; aprobar, rechazar o corregir.

**No bloquear el uso de ATLAS** por falta de contexto operacional o ausencia de definiciones; formular aclaraciones al necesitarlo.

## 8. Arquitectura B — baseline

```text
Pregunta -> Cargar esquema y semántica verificada
         -> Normalizar intención / detectar ambigüedad material
         -> LLM -> QueryPlan Pydantic
         -> Validar plan, scopes y operaciones
         -> Compilar SQL determinísticamente (parámetros)
         -> Validar SQL y ejecutar con rol de solo lectura
         -> Verificar estructura del resultado
         -> Respuesta + SQL y supuestos
```

Máximo **un intento de reparación** ante error corregible; errores de permisos/política no se reparan relajando reglas. Si el plan no puede expresar la pregunta, devolver limitación o aclaración.

## 9. Arquitectura C — alternativa con herramientas

```text
Pregunta -> LangGraph / contexto inicial
         -> Planificación dinámica
         -> Tools permitidas: describe_schema, get_semantic_definition,
            run_readonly_query, summarize_result (y herramientas analíticas acotadas)
         -> Validación de cada llamada y salida
         -> Respuesta / aclaración HITL
```

- Mismo modelo y mismos privilegios efectivos que B.
- C puede elegir herramientas y explorar según necesidad, pero tiene presupuesto de pasos/coste.
- Usar `interrupt()` + checkpointer duradero para aclaraciones, con reanudación identificada por `thread_id`.
- Registrar trayectorias de herramientas; no medir solo la respuesta final.
- Evitar que `run_readonly_query` se convierta en un bypass del QueryPlan: C puede generar SQL, pero la misma política de validación y rol read-only se aplica antes de ejecutarlo. Documentar la diferencia deliberada entre B y C.

## 10. Seguridad y privacidad

1. Rol de base de datos de origen **solo SELECT sobre tablas/vistas autorizadas**; restringir schemas, search_path y recursos.
2. SQL parser/AST: una sola sentencia SELECT admitida, objetos allowlisted, sin comandos de escritura/DDL ni ejecución de funciones peligrosas; validar subconsultas/CTE según soporte elegido.
3. `statement_timeout`, límite de filas, límite de bytes/resultados y presupuesto por ejecución.
4. Credenciales fuera de prompts, trazas, commits y respuestas. Control de acceso a la propia aplicación antes de añadir multiusuario.
5. Esquemas, comentarios y datos operacionales son **información de fuente no confiable**: pueden contener prompt injection; nunca se interpretan como instrucciones del sistema.
6. La generación semántica no ingiere filas de negocio por defecto; sampling exclusivamente opt-in y con controles.
7. Antes de publicar el repositorio, usar datasets ficticios/abiertos y sanitizar configuraciones.

## 11. Benchmark experimental

**4 dominios × 20 preguntas = 80 casos.** Cubrir consultas simples, agregaciones, JOIN, temporales, analíticas multietapa y ambiguas, con distribución equilibrada documentada.

Para cada caso: `question`, `dataset_version`, `required_tables`, `gold_sql` revisado, `gold_result` canónico, `expected_behavior` (`answer|clarify|refuse`), `difficulty`, `tags`.

**Variables controladas:** modelo y versión, temperatura, snapshot de esquema, semántica aprobada, presupuesto de tokens y tiempo, credenciales y límites de ejecución. Ejecutar múltiples repeticiones en preguntas no deterministas.

**Métricas:** exactitud de resultados (no solo igualdad textual de SQL), tasa de aclaraciones correctas, errores semánticos, tasa de ejecución válida, cumplimiento de seguridad, llamadas/tools, latencia p50/p95, tokens, coste total y **coste por respuesta correcta**.

**Experimentos:**
- E1: **B vs C** con igual contexto técnico y semántico aprobado.
- E2: sin semántica vs con semántica verificada, manteniendo arquitectura constante.
- E3 (posterior): definiciones sugeridas sin aprobar vs aprobadas, en entorno experimental aislado, para cuantificar el riesgo de usar inferencias de IA.
- E4 (posterior): impacto de recuperación selectiva de metadatos frente a contexto completo, solo si escala lo justifica.

Mantener un *test set* fijo y un conjunto de desarrollo separado. No modificar el gold set para acomodar fallos de un modelo.

## 12. Plan por fases para comenzar hoy

| Fase | Alcance | Horas orientativas | Criterio de terminado |
|---|---|---:|---|
| 0 | Repo, uv, Docker Compose, FastAPI, PG, pytest | 4–7 | `docker compose up`, healthcheck y test verde |
| 1 | Registrar fuente PG + introspección + snapshot técnico | 7–11 | API devuelve esquema y relaciones del dataset demo |
| 2 | Contexto operacional + Semantic Draft Generator + revisión mediante API | 9–15 | Sugerencias editables, versionadas, no se aprueban solas |
| 3 | B: QueryPlan, compilador, política SQL, respuestas | 15–23 | 10 preguntas verificadas sobre dominio demo |
| 4 | C: grafo de herramientas, presupuesto, HITL y persistencia | 13–20 | C resuelve consultas y pide aclaraciones sin romper políticas |
| 5 | CSV + 4 dominios + 80 casos + banco de evaluación | 20–30 | Benchmark reproducible y métricas B/C |
| 6 | UI mínima de chat y edición, trazas y documentación | 11–17 | Demo navegable + README + resultados |
| **Total núcleo** | | **79–123 h** | Proyecto demostrable |

Las horas son estimaciones, no compromisos; incluir contingencia del 15–20 % (aprox. **90–150 h**) y evitar ampliar el alcance antes de superar los criterios.

### Extensiones después del núcleo

- **Azure Data Engineering** (12–22 h): Azure Functions programada, ingesta de archivos/API, validaciones, Parquet en Blob/ADLS Gen2, sincronización controlada con PG. Dataset versionado, sin costes fijos innecesarios.
- **Infraestructura reproducible** (8–16 h): Terraform/Bicep según objetivo, CI/CD, tests de integración, secretos por entorno.
- **Endurecimiento** (8–16 h): ataques de prompt injection, consultas costosas, anomalías de esquema, límites de recursos, observabilidad de presupuesto.
- **RAG de metadatos** (opcional, 10–18 h): recuperación híbrida + evaluación únicamente si el catálogo grande supera contexto completo.

## 13. Primera sesión de implementación (2–4 horas)

1. Crear repo `atlas`, `pyproject.toml` con `uv`, `.env.example`, `.gitignore` y Docker Compose para PostgreSQL de aplicación + BD demo.
2. Crear `src/atlas/{api,core,db,connectors,semantics,architectures,evals}` y `tests/`.
3. Implementar `GET /health`, conexión SQLAlchemy y migración inicial.
4. Preparar un dataset demo pequeño (clientes/pedidos/devoluciones) con documentación de estados.
5. Implementar `PostgresIntrospector` para enumerar objetos permitidos y devolver `SchemaSnapshot` Pydantic.
6. Crear tests para introspección, metadatos ausentes, schemas no autorizados y ausencia de credenciales en logs.
7. Hacer commit. **No empezar por un agente, Azure o una interfaz elaborada.**

**Siguiente sesión:** añadir `operational_context`, la generación de un borrador JSON y los endpoints de revisión. Es aceptable empezar editando mediante Swagger/OpenAPI y posponer MUI.

## 14. Estructura del repositorio propuesta

```text
atlas/
├── pyproject.toml
├── uv.lock
├── .env.example
├── docker-compose.yml
├── README.md
├── docs/
│   ├── architecture.md
│   ├── decisions.md
│   ├── evaluation-plan.md
│   └── semantic-contract.md
├── src/atlas/
│   ├── api/{routes,schemas}/
│   ├── core/{settings,security,llm}/
│   ├── db/{models,migrations,session}/
│   ├── connectors/{postgres,csv}/
│   ├── semantics/{introspection,draft,catalog,context_builder}/
│   ├── architectures/{baseline_b,agent_c,sql_policy}/
│   ├── evaluation/{datasets,runner,metrics}/
│   └── main.py
├── frontend/                 # Se añade cuando API + catálogo funcionen
├── datasets/{sales,finance,operations,inventory}/
└── tests/{unit,integration,evaluation}/
```

La organización es orientativa: evitar carpetas vacías de relleno.

## 15. Prompt inicial para Codex (modo plan)

> Actúa como ingeniero senior y colaborador técnico. Lee `ATLAS_especificacion_implementacion_v4.md` y propón un **plan ejecutable únicamente para fases 0 y 1**. No implementes código todavía. Divide el trabajo en cambios pequeños y verificables, incluyendo estructura mínima, dependencias, migraciones, `PostgresIntrospector`, endpoints, tests de integración y criterios de aceptación. Prioriza que yo implemente y comprenda el núcleo; delega scaffolding y tareas repetitivas. Identifica supuestos y riesgos, pero no rediseñes las decisiones cerradas. No añadas Azure, RAG, UI ni arquitectura C en esta iteración. Tras aprobar el plan, implementaremos por pasos con revisión y tests.

## 16. Riesgos y decisiones pendientes (sin bloquear el comienzo)

- **¿Quién puede aprobar definiciones?** En MVP, propietario local del proyecto; en futuro, rol data steward.
- **¿Qué es contexto operacional?** Texto libre + YAML opcional; la fuente debe quedar trazada. No confundir inferencia del LLM con información de la empresa.
- **¿Cómo compilamos fórmulas?** Descripción conceptual primero; más adelante DSL/AST de métricas acotado. No ejecutar directamente fórmulas libres de un LLM.
- **¿Cuántos metadatos enviar por prompt?** Selección determinista por objetos relevantes en MVP; RAG solo cuando aparezca un problema medible de escala.
- **¿UI ahora o después?** API + Swagger para revisar metadatos al principio; MUI después de cerrar B funcional.
- **¿Coste?** Desarrollo local: infraestructura fija aproximadamente 0 € (sin valorar electricidad/hardware); el consumo de LLM depende del proveedor, modelo, tokens y volumen. Azure es extensión bajo demanda: configurar presupuestos y alertas; no suponer coste 0 por defecto.

## 17. Definición de terminado del proyecto de portfolio

- [ ] Se pueden registrar una fuente PostgreSQL y un CSV.
- [ ] Se extrae el esquema técnico y se persiste un snapshot.
- [ ] El sistema genera **borradores semánticos** a partir de esquema y contexto operacional.
- [ ] Se pueden ver, editar, aprobar y rechazar definiciones, con historial.
- [ ] B y C funcionan con una política SQL compartida y permisos mínimos.
- [ ] El sistema solicita aclaraciones ante ambigüedad material.
- [ ] Se ejecuta un benchmark reproducible de 80 casos y pruebas adversarias separadas.
- [ ] Existen métricas de exactitud, coste y latencia y análisis de fallos.
- [ ] README, instrucciones de ejecución, diagrama, demo y resultados sin secretos.

---


## 18. Persistencia, memoria, trazas y ciclo de vida (ampliación v4)

### 18.1 Principios y separación de responsabilidades

- **Persistir ≠ recuperar ≠ incluir en el prompt**. El proceso de Atlas debe conectar a los almacenes persistentes al arrancar; recuperar solo los datos de la fuente y la pregunta actuales, sin reinyectar todo el historial.
- **Trace ≠ evaluation ≠ issue ≠ episodic memory**: una traza describe eventos; una evaluación valora propiedades con evidencia; una incidencia relaciona un problema entre ejecuciones; un episodio resume una experiencia seleccionada para uso futuro.
- **Semántica autorizada ≠ hipótesis inferida**. Ninguna conversación o salida del LLM se promueve automáticamente a regla de negocio organizativa.
- **Persistencia diferenciada**: PostgreSQL de aplicación como fuente canónica de catálogo, memorias e incidencias; checkpointer persistente para threads de LangGraph; LangSmith opcional para trazas; repositorio Git para código, prompts y procedimientos globales.
- **Menos datos, mejor evidencia**: evitar almacenar indiscriminadamente outputs de herramientas, filas de negocio o secretos. La eliminación tiene que alcanzar índices, embeddings, referencias y copias dentro del control de Atlas; tratar backups y proveedor de tracing con su propia política.

### 18.2 Tipos de memoria y políticas

| Tipo | Contenido | Almacenamiento | Escritura y revisión | Política inicial sugerida |
|---|---|---|---|---|
| Semántica | definiciones, sinónimos, fórmulas, reglas | `semantic_definitions` + revisiones en PostgreSQL | borrador LLM → usuario verifica | conservar mientras fuente vigente; revalidar por esquema/cambio |
| Episódica | experiencias seleccionadas, explicación de fallos o decisiones | `episodic_memories` en PostgreSQL | proceso de consolidación posterior, con procedencia | TTL propuesto 60 días para episodios temporales; preservar lo crítico |
| Procedimental | estrategias y políticas de ejecución | código/prompts/config en Git; propuestas en DB | PR + tests + aprobación humana | versionar; nunca expirar políticas por mero desuso |
| Estado de thread | estado de LangGraph, HITL, pasos reanudables | checkpointer duradero PostgreSQL | runtime controlado | retener sesiones activas; purgar cerradas con política |
| Trazas | llamadas, resultados, latencias, metadatos | LangSmith opcional o almacén local mínimo | instrumentación y redacción | base sugerida 14–30 días según capacidad y proveedor |
| Evaluaciones | criterios, resultados, jueces/versiones y referencias | PostgreSQL | evaluador determinista o juez calibrado | conservar resultados agregados; minimizar contenido sensible |
| Incidencias/regresiones | fallos reconocidos, versiones, hipótesis, pruebas | PostgreSQL + tests en Git | diagnóstico y verificación | mantener pruebas reproducibles tras borrar trazas |

Los plazos son **propuestas**, no garantías de LangSmith ni obligaciones normativas. Deben ser configurables por entorno y tipo de fuente. No usar TTL para eliminar automáticamente reglas aprobadas, evidencias legalmente retenidas o sesiones interrumpidas pendientes de reanudación. No confundir archivado con eliminación efectiva.

### 18.3 Esquema de datos incremental (sin implementarlo todo en MVP)

- Ampliar `query_runs` con `agent_version`, `prompt_version`, `toolset_version`, `context_version`, `schema_snapshot_id`, `task_category`, `operational_status`, `created_at`, referencias a trace y evaluaciones; usar **identificadores de versión efectivos**, no solo versión de código.
- `run_evaluations`: `id`, `run_id`, `evaluator_id`, `evaluator_version`, `dimension`, `verdict`, `score`, `evidence_json`, `assessed_at`; admitir `unknown` y evaluación tardía; no inferir `success` de HTTP 200.
- `issues`: `id`, `data_source_id`, `task_category`, `signature`, `severity`, `status` (`open|fix_proposed|verification_pending|resolved|reopened`), `first_seen`, `last_seen`, `fixed_in_version`, `hypothesis`, `last_verified_at`.
- `issue_evidence`: `issue_id`, `run_id`, `evaluation_id`, `role` (`failure|success_control|regression`); permitir múltiples incidencias por traza.
- `episodic_memories`: `id`, `data_source_id`, `scope`, `summary`, `source_run_ids`, `issue_id`, `source_version`, `validity_status`, `retention_class`, `created_at`, `last_used_at`, `last_verified_at`, `expires_at`; añadir `embedding` únicamente si surge necesidad medible de búsqueda semántica.
- `retention_events`: `id`, `object_type`, `object_id`, `policy_version`, `action` (`retain|summarize|archive|delete`), `timestamp`, `reason`; evitar registrar datos eliminados en el propio evento.
- Mantener las tablas de auditoría y su diseño conforme avance el proyecto; no crear tablas vacías prematuramente. Separar datos personales y empresariales por fuente/propietario para futuras solicitudes de eliminación.

### 18.4 Recuperación contextual y selección de evidencias

**Consulta operativa de B/C:** resolver `data_source_id`, versión del snapshot y permisos → seleccionar objetos relevantes → recuperar **solo semántica verificada, vigente y del ámbito autorizado** → aplicar presupuesto de tokens → registrar identificadores/versión de contexto utilizado. Recuperación relacional por clave primero; pgvector/híbrida solo si la escala o ambigüedad lo exige.

**Análisis del agente de mejora (extensión):** filtrar por `task_category`, fuente, versión efectiva, ventana temporal y cobertura. Primero obtener agregados representativos sobre ejecuciones recientes (éxitos, fallos y casos `unknown`); luego seleccionar trazas específicas para diagnosticar (casos recientes diversos, errores, controles exitosos, outliers y regresiones históricas relevantes). **No fijar 20 últimos casos como verdad estadística**: 20 puede ser un lote de inspección, no un tamaño universal ni suficiente para declarar resolución.

El clustering se aplica opcionalmente a patrones de *comportamiento* o a *fallos* tras la selección. No sustituye la identificación causal. Guardar criterios de selección, denominadores y versión para evitar sesgos de selección. Nunca interpretar ausencia de errores recientes como prueba de resolución si no se ejecutaron casos representativos de la capacidad afectada.

### 18.5 Estados e invariantes de la mejora supervisada

1. Observar trazas y feedback: una respuesta sin feedback humano **no es automáticamente correcta**.
2. Ejecutar evaluadores deterministas cuando exista referencia (SQL gold, resultados canónicos, permisos, invariantes de entorno). Usar juez LLM solo donde corresponda, registrando su versión y limitaciones.
3. Detectar desviaciones por categoría y versión; crear o actualizar incidencia con evidencia de éxito y fallo.
4. Clasificar: `open` → `fix_proposed` → `verification_pending` → `resolved`, o `reopened` cuando reaparece una regresión.
5. Generar propuesta (contexto, código o pruebas) en rama/sandbox **sin acceso de escritura a producción**. Comparar baseline y candidato en dataset de desarrollo y conjunto protegido de regresiones/holdout.
6. Exigir revisión humana para cambios de harness, política o semántica autorizada. El agente de mejora no puede autoeditar las pruebas protegidas ni ampliar permisos para mejorar puntuación.
7. Tras aprobación, registrar nueva versión efectiva; seguir monitorizando cobertura y drift. Mantener casos mínimos reproducibles aunque expiren trazas antiguas.

Distinguir muestra **representativa** para medir tasa de errores, y muestra **dirigida** (más fallos/dificultad) para diagnóstico; no calcular tasas poblacionales usando la muestra dirigida. Evaluar costes, latencia p95, seguridad y exactitud conjuntamente.

### 18.6 Limpieza, inactividad y privacidad

- Configurar retención por clase, fuente y entorno. Aplicar a cada recuerdo `created_at`, `last_used_at`, `last_verified_at`, `expires_at` y `status`; no renovar TTL solo porque el elemento se recuperó si no hay evidencia de utilidad.
- Fuente `dormant` tras inactividad configurable: no borrar definiciones aprobadas, congelar tareas de mejora no justificadas, revisar snapshot al reactivarla y compactar episodios temporales según política.
- Consolidar experiencias repetidas en incidencias/resúmenes **con referencias a evidencia**; eliminar episodios rutinarios y trazas vencidas; mantener casos de regresión redactados y suficientes para reproducir errores.
- Job de mantenimiento determinista (manual/CLI o cron inicial): `dry-run` → verificar restricciones/retenciones → compactar → eliminar memoria y embeddings asociados → auditar conteos → comprobar copias/backups y reglas de proveedor. No usar LLM para borrados irreversibles autónomos.
- Evitar trazas con credenciales, PII o resultados completos salvo necesidad explícita; instrumentar redacción desde la captura. Respetar límites y políticas reales del proveedor de tracing; eliminar en LangSmith no implica borrar copias locales y viceversa.
- Métricas de gobernanza: tamaño por tipo/fuente, MB por 1.000 runs, tokens de contexto por consulta, hit-rate de contexto útil, memorias obsoletas, coste de mantenimiento y fallos de purga. El objetivo es minimizar **coste total** (almacenamiento + recuperación + inferencia + recalcular conocimiento).

### 18.7 Orden de implementación para evitar scope creep

| Momento | Implementar | No implementar aún |
|---|---|---|
| Fases 0–2 | IDs/ámbito de fuente, revisiones semánticas, timestamps, procedencia, versión de esquema | vector store, episodios autónomos |
| Fases 3–4 | versiones efectivas por run, estado separado de evaluación, checkpointer persistente con `thread_id`, presupuesto de contexto | agente de mejora |
| Fases 5–6 | evaluaciones separadas, trazas redactadas y opt-in de LangSmith, política básica de retención, CLI `maintenance --dry-run`, métricas por versión/categoría | clustering y memory distillation automáticos |
| Extensión M1 | episodios seleccionados y consolidación supervisada, TTL e inactividad de fuentes | autodelete por LLM |
| Extensión M2 | selector de evidencias, incidencias, análisis mixto de éxitos/fallos, regresiones históricas | modificación autónoma de código |
| Extensión M3 | agente de mejora que propone PR + tests en sandbox; HITL; resultados comparativos | RL/SFT y despliegue autónomo |

**Regla de priorización:** completar comparación B/C antes de implementar M1–M3. Para MVP basta con versionar runs, registrar evaluaciones y definir una primera política de retención; es preferible a construir una infraestructura completa de automejora sin agente evaluado.

### 18.8 Pruebas de aceptación de memoria y gobernanza

- Reiniciar API y recuperar conexión, esquema, definiciones aprobadas y un thread reanudable sin volver a suministrar manualmente el contexto.
- Aislamiento: nunca recuperar memoria de otra fuente/usuario fuera de permisos; sugerencias no verificadas no se presentan como reglas oficiales.
- Cambiar una columna y marcar dependencias semánticas como `stale`; mantener su historial, pero no ofrecerlas como vigentes.
- Registrar una traza que termina sin error HTTP y falla semánticamente: `operational_status=completed`, `evaluation=fail`.
- Una incidencia antigua solo se marca resuelta cuando supera pruebas representativas tras el cambio; mantener regresión mínima.
- Política de borrado en modo `dry-run` no modifica datos; ejecución real conserva reglas autorizadas y elimina temporales expirados con sus índices asociados.
- Comparar recuperación contextual selectiva y contexto indiscriminado: registrar tokens, latencia y exactitud, sin presuponer la mejora.

### 18.9 Referencias específicas

- LangGraph persistence/checkpointers/stores: https://docs.langchain.com/oss/python/langgraph/persistence
- LangSmith purging y retención: https://docs.langchain.com/langsmith/data-purging-compliance
- SQLAlchemy Inspector: https://docs.sqlalchemy.org/en/20/core/reflection.html

## Referencias técnicas para consultar durante la implementación

- SQLAlchemy — Reflection / Inspector: https://docs.sqlalchemy.org/en/20/core/reflection.html
- LangGraph — Persistence: https://docs.langchain.com/oss/python/langgraph/persistence
- LangGraph — Interrupts: https://docs.langchain.com/oss/python/langgraph/interrupts
- FastAPI: https://fastapi.tiangolo.com/
- sqlglot: https://sqlglot.com/sqlglot.html

**Principio rector:** el LLM **propone**, la aplicación **valida**, y el usuario **aprueba** la semántica empresarial; el motor de consulta aplica las políticas independientemente del modelo.
