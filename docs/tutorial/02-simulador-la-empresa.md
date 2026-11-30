# 02 — El simulador: la operación día por día

`simulador/empresa.py` genera 11 meses de operación. Por cada orden:

1. **Compra (OMS)**: ciudad, zona (A/B/C), peso, promesa comercial (48 h AMBA, 72 h interior).
2. **Despacho (WMS)**: la siguiente ola del depósito (9, 17 y en Rosario también 23 h), lunes a sábado sin feriados.
3. **Transportista**: según la participación en la ciudad; si supera su **capacidad diaria**, el envío se demora un día.
4. **Intentos**: lluvia **real** de Open-Meteo el día del intento, ausentes, direcciones erróneas, hasta 3 intentos.
5. **GPS**: salida, pings, llegada al domicilio, resultado; con duplicados, saltos de 50 km y celulares offline.
6. **Facturación** según el contrato vigente con IPC y gasoil reales; **reclamos** de clientes; **ERP** con provisiones.

## Lo reportado y la verdad

El simulador produce dos mundos. La plataforma solo ve lo **reportado** (lo que dicen los sistemas y los transportistas);
la **verdad** (qué visita existió, cuánto se debió facturar, cuánta penalidad corresponde) queda en `data/sim/verdad/`
para evaluar. Un "ausente" falso existe en lo reportado pero no tiene llegada de GPS.

## Calibración (con errores reales)

| Intento | Resultado | Problema |
|---|---|---|
| 1 | 33 % fuera de SLA | horas corridas: los domingos contaban |
| 2 | 12 % | la capacidad se saturaba con ruido de escala chica |
| 3 | 7–10 % fuera de SLA, 4–10 % tarde para el cliente | aceptable; los picos salen de Hot Sale y CyberMonday |

```bash
python -m simulador.run seed --escala 0.03 --reset    # ~158.000 órdenes, 870.000 eventos GPS, 45 s
```

**Bug real encontrado después:** la verdad comparaba horas **redondeadas** contra el SLA (24,004 h no era "tarde"). Lo
encontró la verificación contra la plataforma (capítulo 12).
