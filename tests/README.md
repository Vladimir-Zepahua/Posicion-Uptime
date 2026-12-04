# Pruebas de Uptime Mensual — payload de Canva

Pruebas automatizadas (Playwright + Chromium headless) con un cálculo independiente en Python (`ut_fixture.py`).

- `unif_test.py` — indicadores unificados (PR #6): dashboard = Excel = PDF = Canva en todos los filtros; payload con los campos previos + distribución completa y autofill con los 6 campos como `text`.
- `dist_test.py` — distribución Alto/Medio/Bajo del payload de Canva (PR #7).

```bash
pip install playwright openpyxl && python -m playwright install chromium
TZ=UTC python tests/unif_test.py
TZ=UTC python tests/dist_test.py
```

Variables opcionales: `UT_HTML` (ruta a `index.html`), `UT_LIBS` (carpeta `node_modules` local para no usar el CDN), `UT_FIXTURES` (carpeta de datos generados).
Los archivos de datos se generan solos en `tests/fixtures/` (ignorado por git).
