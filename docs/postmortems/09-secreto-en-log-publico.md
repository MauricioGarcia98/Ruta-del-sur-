# Postmortem 09 — La clave del admin de Airflow quedó en el log público del repo

**Fecha:** 2026-12-01 · **Severidad:** alta (credencial expuesta) · **Duración de la exposición:** ≈ 40 min · **Detectado por:** revisión del log antes de seguir

## Qué pasó
El workflow `up` guarda la salida de cada paso en `estado/plataforma.log`, la filtra y la commitea en
`docs/plataforma/ultima_corrida.log` para poder diagnosticar sin acceso a los logs de Actions. Para que Actions oculte un
secreto en su propia consola, el script imprime `::add-mask::<valor>`. Esa línea **contiene el secreto en claro** y el `tee`
la copiaba al archivo. El filtro tapaba patrones conocidos (`SharedAccessKey=`, `password=`, tokens JWT), pero la clave de
Airflow es un texto aleatorio sin prefijo: pasó el filtro y quedó en el commit del bot.

## Impacto
La clave daba acceso de administrador a la UI de Airflow (Container Apps, pública mientras la plataforma está levantada).
No hay evidencia de uso. La cadena de conexión de Event Hubs, que también se enmascara así, sí quedó tapada por el patrón
`SharedAccessKey=`.

## Arreglo
1. **Rotación**: `random_password.p["airflow-admin-r2"]` (clave nueva en el siguiente `apply`; el Container App toma una
   revisión nueva). `down` borra el Airflow entero.
2. **Filtro**: toda línea `::add-mask::…` se reemplaza por `::add-mask::***` antes de cualquier otro patrón. El valor
   enmascarado es, por definición, un secreto.
3. Se limpió el archivo actual. El valor sigue en el historial de git: no sirve porque la clave ya no existe.

## Lección
Un filtro por patrones solo tapa lo que uno imaginó. Tapar **por origen** (todo lo que el propio código marcó como secreto)
es más seguro que tapar por forma. Y revisar el log antes de seguir, aunque el paso "haya funcionado", encontró esto.
