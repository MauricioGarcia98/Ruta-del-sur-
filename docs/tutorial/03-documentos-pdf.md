# 03 — Contratos y facturas en PDF (incluidas las escaneadas)

La IA tiene que trabajar con documentos que se parezcan a los reales.

## Contratos (`simulador/documentos/contratos_pdf.py`)

20 a 38 páginas cada uno. Las cláusulas que importan están en **números distintos en cada contrato** (la penalidad de TN es
la 9.2, la de LA la 11.1) y **redactadas distinto**: "bonificación del veinte por ciento (20 %)", "penalización del 20 %
(veinte por ciento)", "multa de PESOS UN MIL OCHOCIENTOS ($ 1.800)", tablas de tramos. Alrededor, texto legal genérico.
Las adendas *sustituyen* una cláusula desde una fecha.

**Bug real:** cuando la penalidad y el tope compartían sección (9.2 y 9.4), el título de la sección salía genérico
("PARTES") en vez de "PENALIDADES POR INCUMPLIMIENTO". Lo detectó el partidor de cláusulas del capítulo 10.

## Facturas (`facturas_pdf.py`)

Resumen por zona y peso + **anexo con cada reentrega facturada** (guía, fecha, zona, importe). Las de Flete Cuyo y Envíos
Delta llegan **escaneadas**: se dibujan como imagen con Pillow, se tuercen ±1,8°, se agrega polvo de escáner, un sello
"RECIBIDO" y se guardan como PDF de imágenes: el texto solo sale por OCR.
