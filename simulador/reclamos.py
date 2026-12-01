"""Reclamos de clientes por WhatsApp y mail: texto libre, audios transcriptos, sarcasmo, varios temas en un mensaje.

Cada reclamo trae su etiqueta verdadera (motivo principal, motivos, guía mencionada, sentimiento) que la plataforma NO
ve: sirve para medir a `ai_classify` / `ai_extract` (300 reclamos etiquetados "a mano" = la muestra de evaluación).
"""

from __future__ import annotations

import random
from datetime import timedelta

MOTIVOS = ["demora", "no_entregado", "danio", "chofer", "cobro", "otro"]

T = {
    "demora": [
        "Hola, compré hace {dias} días y el paquete no llega. Me dijeron {prom} horas. {cierre}",
        "Excelente servicio eh, prometen {prom} hs y ya van {dias} días 👏👏 {cierre}",
        "buenas, el pedido {guia} sigue 'en camino' desde el {fecha}. Lo necesito para el finde",
        "¿Me pueden decir dónde está mi compra? Hace {dias} días que espero",
        "Llegó, pero tres días tarde. El regalo era para un cumpleaños que ya pasó.",
        "Increíble lo rápidos que son, seguro llega para Navidad del año que viene 🙃",
    ],
    "no_entregado": [
        "Dice 'no estaba en el domicilio' y estuve TODO el día en mi casa. {cierre}",
        "Me marcaron ausente a las {hora} y yo estaba ahí, ni tocaron el timbre. Guía {guia}",
        "El seguimiento dice entregado pero a mí no me llegó nada!!",
        "Tercera vez que dicen que no había nadie. Tengo portero y cámara, no vino nadie.",
        "me devolvieron el paquete al vendedor sin avisar, ¿por qué?",
    ],
    "danio": [
        "Llegó la caja aplastada y el producto roto. {cierre}",
        "El paquete vino mojado, se ve que lo dejaron bajo la lluvia",
        "Abrí la caja y la pantalla está partida. Quiero el cambio.",
    ],
    "chofer": [
        "El repartidor fue muy maleducado y me tiró el paquete por arriba de la reja",
        "El chofer me pidió plata extra para subir al departamento",
        "Vino un chico que no tenía identificación de la empresa, ¿es normal?",
    ],
    "cobro": [
        "Me cobraron envío dos veces en la tarjeta, revisen por favor",
        "Pagué envío express y tardó lo mismo que el normal. Quiero la diferencia.",
    ],
    "otro": [
        "¿Puedo cambiar la dirección de entrega de mi pedido {guia}?",
        "Hola, ¿hacen envíos a Tierra del Fuego?",
        "Quiero saber en qué horario pasan por mi zona",
    ],
}
CIERRES = ["Una vergüenza.", "Espero respuesta.", "Gracias.", "No compro más.", "Ya hice la denuncia en Defensa del Consumidor.",
           "", "Por favor solucionen.", "¿Alguien lee esto?"]
SENT = {"demora": "negativo", "no_entregado": "negativo", "danio": "negativo", "chofer": "negativo", "cobro": "negativo",
        "otro": "neutral"}


def _motivo(r: random.Random, e: dict) -> str:
    if e["ausentes_falsos"] or e["estado_final"] == "devuelto":
        return r.choices(["no_entregado", "demora", "chofer"], [0.65, 0.25, 0.10])[0]
    if e["tarde_cliente"]:
        return r.choices(["demora", "danio", "cobro"], [0.85, 0.08, 0.07])[0]
    return r.choices(MOTIVOS, [0.15, 0.10, 0.25, 0.2, 0.1, 0.2])[0]


def generar(r: random.Random, o: dict, e: dict) -> dict:
    m = _motivo(r, e)
    ts = (e["entregada_utc"] or e["despachada_utc"]) + timedelta(hours=r.uniform(1, 48))
    dias = max(2, int((ts - e["creada_utc"]).total_seconds() // 86400))
    menciona = r.random() < 0.55
    txt = r.choice(T[m]).format(dias=dias, prom=e["promesa_h"], guia=o["guia"] if menciona else "",
                                fecha=e["despachada_utc"].strftime("%d/%m"), hora=f"{r.randint(9, 19)}:{r.randint(0, 59):02d}",
                                cierre=r.choice(CIERRES)).replace("  ", " ").strip()
    if "{guia}" not in "".join(T[m]) and menciona:
        txt += f" (pedido {o['guia']})"
    motivos = [m]
    if r.random() < 0.18:  # varios temas en un mensaje
        m2 = r.choice([x for x in MOTIVOS if x not in (m, "otro")])
        txt += " Y además " + r.choice(T[m2]).format(dias=dias, prom=e["promesa_h"], guia="", fecha="", hora="",
                                                      cierre="").lower().strip()
        motivos.append(m2)
    canal = r.choices(["whatsapp", "mail", "whatsapp_audio"], [0.6, 0.25, 0.15])[0]
    if canal == "whatsapp_audio":
        txt = "[audio transcripto] eh hola sí mirá te escribo porque " + txt.lower().replace("!", "").replace("¿", "")
    sarcasmo = any(s in txt for s in ("Excelente servicio", "Increíble lo rápidos"))
    menciona = o["guia"].lower() in txt.lower()  # la etiqueta sale del texto final (antes podía marcar una guía ausente)
    return {"reclamo_id": f"RC-{r.getrandbits(36):011d}", "ts_utc": ts, "canal": canal,
            "cliente_id": o["cliente_id"], "texto": txt, "orden_id_real": o["orden_id"],
            "etiqueta_motivo": m, "etiqueta_motivos": motivos, "etiqueta_guia": o["guia"] if menciona else None,
            "etiqueta_sentimiento": SENT[m] if not sarcasmo else "negativo", "etiqueta_sarcasmo": sarcasmo}
