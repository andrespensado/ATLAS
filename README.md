# Atlas MVP-0

Atlas responde preguntas en español sobre una base PostgreSQL ficticia. El LLM produce un `QueryPlan` tipado; Atlas valida el plan, compila SQL parametrizado y ejecuta la consulta con un rol de solo lectura. La respuesta contiene filas estructuradas y el SQL utilizado. Este repositorio implementa el primer núcleo de la [especificación técnica v4](ATLAS_especificacion_implementacion_v4.md).

**Estado:** API y PostgreSQL operativos, pruebas automáticas y 12 casos de comprobación preparados. La integración con un proveedor LLM real necesita una clave del propietario y todavía debe verificarse con ese proveedor.

## Ejecutar en local

Requisitos: Docker Desktop o Docker Engine con Compose. Para ejecutar las pruebas fuera de Docker, también Python 3.12 o superior y `uv`.

1. Copia `.env.example` a `.env`.
2. Rellena `ATLAS_LLM_API_KEY` y `ATLAS_LLM_MODEL`. Para OpenRouter, usa `ATLAS_LLM_BASE_URL=https://openrouter.ai/api/v1` y un identificador de modelo de la forma `proveedor/modelo`. El modelo elegido debe admitir Chat Completions y `response_format={"type":"json_object"}`. Para la API de OpenAI, deja `ATLAS_LLM_BASE_URL` vacío.
3. Ejecuta `docker compose up -d --build --wait`.
4. Abre `http://127.0.0.1:8000/docs` o comprueba `http://127.0.0.1:8000/health`.

Ejemplo con PowerShell:

```powershell
$body = @{ question = '¿Cuántos clientes hay?' } | ConvertTo-Json
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/questions' -Method Post -ContentType 'application/json; charset=utf-8' -Body $body
```

Ejemplo con `curl`:

```bash
curl -X POST http://127.0.0.1:8000/questions \
  -H 'Content-Type: application/json' \
  -d '{"question":"¿Cuántos clientes hay?"}'
```

La respuesta incluye `status`, `sql` con parámetros sin interpolar, `columns`, `rows`, `row_count`, `truncated` y `request_id`. `row_count` indica filas devueltas. `status=clarify` pide un criterio que falta; `status=unsupported` indica que el plan no cabe en la gramática admitida. `/health` comprueba la base de datos, no la clave LLM.

La base demo se expone en `127.0.0.1:5438` y la API en `127.0.0.1:8000`. Los datos de `clientes`, `pedidos` y `devoluciones` se crean al inicializar el volumen. Las credenciales de la base son públicas y válidas únicamente para este entorno ficticio. Si cambias `ATLAS_READER_PASSWORD` tras crear el volumen, modifica también el rol y la URL de conexión; cambiar solo `.env` no actualiza PostgreSQL.

## Verificar

Con Compose levantado:

```bash
uv sync --locked
uv run python -m pytest -q
uv run python scripts/smoke.py
```

Las pruebas automáticas usan un planificador simulado y comprueban introspección, permisos, política SQL, límites y API. Las siete pruebas de integración se omiten si PostgreSQL no responde en `127.0.0.1:5438`; CI levanta Compose para ejecutarlas. `scripts/smoke.py` hace **12 llamadas reales al proveedor LLM** y compara resultados escalares y una aclaración con [casos de referencia](evaluation/mvp0_cases.json), que incluyen SQL de referencia verificado contra la base demo. Tiene coste y puede presentar variabilidad entre modelos. Un fallo devuelve código de salida 1 y requiere revisar la pregunta, el plan y el SQL antes de atribuirle una causa.

Para publicar el proyecto, sigue la [lista de tareas del propietario](docs/PUBLISH_CHECKLIST.md). La [arquitectura y los límites](docs/ARCHITECTURE.md) explican qué demuestra este MVP-0 y qué queda para las siguientes fases.

## Seguridad y alcance

- El usuario `atlas_reader` tiene `SELECT` solo en las tres tablas demo; la ejecución abre una transacción de lectura con timeout de 5 segundos.
- Se permiten hasta 100 filas y aproximadamente 1 MB de filas serializadas. Esquema y comentarios son datos no confiables; el LLM no recibe muestras de filas ni credenciales.
- El plan admite joins por FK, filtros tipados, `COUNT`, `SUM`, `AVG`, agrupación, orden y límite. No ejecuta SQL libre del LLM, CTE, subconsultas ni funciones arbitrarias.
- No hay autenticación de usuarios, catálogo semántico ni fuentes dinámicas. La API está limitada a `127.0.0.1` por Compose; no la expongas públicamente con esta configuración.
