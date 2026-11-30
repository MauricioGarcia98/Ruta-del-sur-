# Postmortem 07 — Airflow reintenta una descarga y el archivo entra dos veces

**Severidad:** media (estados duplicados) · **Estado:** resuelto · **Runbook:** [reprocesar-landing](../runbooks/reprocesar-landing.md)

## Cómo se provoca
`python -m simulador.caos 7`: la respuesta de la API de Rápido Sur guardada dos veces con nombres distintos.

## Causa raíz
Timeout en el primer intento después de escribir el archivo; el reintento escribe otro.

## Solución
Idempotencia en dos capas: (1) el nombre en la landing depende del **contenido** (`sha256`), así que un reintento sobrescribe en vez de duplicar (`guardar_portal` devuelve `ya_estaba`); (2) silver deduplica por (transportista, guía, intento) y guarda `veces_recibido`.

## Detección
Test `test_guardar_portal_idempotente_y_cuarentena` (Airflow).

## Evidencia
```sql
SELECT count(*) FROM <cat>.silver.intentos WHERE veces_recibido > 1;
```

## Qué aprendimos
- Los datos de proveedores fallan de formas previsibles: hay que decidir **antes** dónde se ataja cada una (borde, silver, gold o persona).
- Cada defensa tiene un test que la mantiene viva.
