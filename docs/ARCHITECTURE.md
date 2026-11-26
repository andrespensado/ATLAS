# Arquitectura de MVP-0

```mermaid
flowchart LR
    Q[POST /questions] --> I[Introspección de esquema autorizado]
    I --> L[LLM: QueryPlan JSON]
    L --> V[Validación Pydantic y referencias]
    V --> C[Compilador SQLAlchemy]
    C --> P[Política AST sqlglot]
    P --> E[Ejecutor read-only PostgreSQL]
    E --> R[Filas JSON, SQL y estado]
```

El modelo solo elige elementos de un plan acotado. `compiler.py` comprueba tablas, columnas, relaciones FK y tipos de filtros y genera SQL con parámetros. `sql_policy.py` inspecciona la sentencia final y restringe el AST a un `SELECT` con objetos autorizados. `executor.py` añade transacción de lectura, timeout y límite de respuesta. El rol PostgreSQL de demostración aplica privilegios mínimos aunque falle una validación de aplicación.

La API consulta el esquema visible en cada pregunta. El contexto enviado al LLM contiene nombres, tipos, PK/FK y comentarios permitidos, pero no filas ni secretos. Los comentarios de la base pueden contener instrucciones maliciosas; el prompt los identifica como datos no confiables y las políticas de aplicación no dependen de que el modelo obedezca.

## Decisiones y límites

- Una sola fuente configurada por entorno y tres tablas autorizadas mantienen pequeño el contexto. Un catálogo persistente y el registro de fuentes pertenecen a la fase siguiente.
- La respuesta es estructurada; no se genera una explicación narrativa del resultado. `row_count` cuenta filas devueltas, no filas totales sin límite.
- Una ambigüedad empresarial, como «mejores clientes» sin criterio aprobado, debe producir una aclaración. No hay todavía catálogo de definiciones verificadas.
- El SQL mostrado conserva marcadores de parámetros. Los valores están vinculados durante la ejecución y no se interpolan en el texto.
- La evaluación de 12 casos es una prueba inicial del recorrido real. El benchmark B/C de 80 casos y sus métricas de coste, latencia y exactitud son posteriores.

## Camino hacia la especificación completa

La futura base de aplicación puede guardar fuentes, snapshots, contexto operacional, definiciones semánticas revisadas y ejecuciones. El servicio de consulta ya separa introspección, planificación, política y ejecución; la arquitectura C podrá reutilizar el ejecutor y la política. CSV, UI, LangGraph, evaluaciones extensas, memoria y Azure quedan fuera de MVP-0.
