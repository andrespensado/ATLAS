# Antes de publicar Atlas en GitHub

## Para publicar el código ahora

- [ ] Crear un repositorio en tu cuenta de GitHub y subir el commit local. Si usas GitHub CLI: `gh repo create ATLAS --public --source . --remote origin --push`. Con la interfaz web, crea un repositorio vacío, añade su URL como `origin` y ejecuta `git push -u origin main`.
- [ ] Comprobar que la acción **CI** termina en verde. Si falla, no ocultar el fallo: revisar los logs de la acción.

Se verificó localmente que `.env` está excluido de Git, no hay clave LLM en los archivos y pasan 29 pruebas con Compose. El README indica expresamente que la prueba con un LLM real sigue pendiente, por lo que el código puede publicarse ya con esa limitación visible.

## Para declarar validado el recorrido con LLM real

- [ ] Copiar `.env.example` a `.env` y rellenar `ATLAS_LLM_API_KEY`, `ATLAS_LLM_MODEL` y, si usas OpenRouter, `ATLAS_LLM_BASE_URL=https://openrouter.ai/api/v1`. Elige un modelo que admita JSON mode. **Nunca subas `.env` ni pegues la clave en un issue, captura o commit.**
- [ ] Ejecutar `docker compose up -d --build --wait`, comprobar `/health` y hacer una pregunta desde `/docs`.
- [ ] Ejecutar `uv run python scripts/smoke.py` y revisar sus 12 resultados. Si alguno falla, anotar modelo, fecha, pregunta, `status` y SQL devuelto; no declarar 12/12 si el resultado real fue distinto.
- [ ] Actualizar en el README el estado observado: proveedor/modelo, fecha y resultado del smoke test, sin incluir la clave.

## Decisiones personales opcionales

- [ ] Elegir una licencia si quieres permitir reutilización del código. Un repositorio público sin licencia puede verse, pero no concede permisos amplios de reutilización.
- [ ] Añadir una captura de `/docs` y una ejecución exitosa del smoke test, sin clave ni URL que contenga secretos.
- [ ] Repetir `uv run python -m pytest -q` tras cambios de código. Si Windows bloquea `uv run`, usa `.venv/Scripts/python.exe -m pytest -q`.

## Qué puedes afirmar en una entrevista

El MVP-0 demuestra una ruta completa de pregunta a `QueryPlan`, SQL compilado, validación AST y ejecución restringida sobre PostgreSQL. La evidencia automatizada comprueba la seguridad y el comportamiento del backend; los resultados con LLM real dependen del smoke test que ejecutes. La comparación B/C, la semántica revisada y el benchmark de 80 casos todavía son fases futuras.
