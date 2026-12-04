# Pruebas de Uptime Mensual — payload de Canva

Pruebas automatizadas (Playwright + Chromium headless) con un cálculo independiente en Python (`ut_fixture.py`).

- `unif_test.py` — indicadores unificados (PR #6): dashboard = Excel = PDF = Canva en todos los filtros; payload con los campos previos + distribución completa y autofill con los 6 campos como `text`.
- `dist_test.py` — distribución Alto/Medio/Bajo del payload de Canva (PR #7).
- `pct_test.py` — normalización y validación de % Conectado (Mejora 8). Con un segundo argumento (ruta a un `index.html` de `main`) compara los resultados con la versión anterior.

```bash
pip install playwright openpyxl && python -m playwright install chromium
TZ=UTC python tests/unif_test.py
TZ=UTC python tests/dist_test.py
TZ=UTC python tests/pct_test.py index.html ruta/index_main.html
```

Variables opcionales: `UT_HTML` (ruta a `index.html`), `UT_LIBS` (carpeta `node_modules` local para no usar el CDN), `UT_FIXTURES` (carpeta de datos generados), `UT_HTML_BASE` (versión de referencia para compatibilidad).
Los archivos de datos se generan solos en `tests/fixtures/` (ignorado por git).
