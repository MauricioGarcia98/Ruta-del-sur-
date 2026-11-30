"""Contratos de transporte en PDF (20-40 páginas) y sus adendas, generados desde simulador/data/contratos.yml.

Lo importante para la IA: las cláusulas que importan (plazo, penalidad, tope, ajuste, reentregas, fuerza mayor) están
en números de cláusula DISTINTOS en cada contrato y redactadas de forma distinta (porcentaje en letras y números,
"bonificación" vs "multa" vs "penalización", tablas de tramos). Alrededor hay páginas y páginas de texto legal genérico,
como en un contrato real. Las adendas sustituyen una cláusula: el asistente tiene que citar la versión vigente.
"""

from __future__ import annotations

import random
from pathlib import Path

from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from rutas_del_sur import contratos as ctr
from rutas_del_sur.montos import fmt_ars
from simulador import config as C

UNID = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once", "doce", "trece",
        "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve", "veinte", "veintiuno", "veintidós",
        "veintitrés", "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho", "veintinueve"]
DEC = {30: "treinta", 40: "cuarenta", 50: "cincuenta", 60: "sesenta", 70: "setenta", 80: "ochenta", 90: "noventa"}
CEN = {100: "ciento", 200: "doscientos", 300: "trescientos", 400: "cuatrocientos", 500: "quinientos", 600: "seiscientos",
       700: "setecientos", 800: "ochocientos", 900: "novecientos"}


def letras(n: int) -> str:
    """Número entero en letras (hasta 999.999), como se escribe en los contratos."""
    if n < 30:
        return UNID[n]
    if n < 100:
        d, u = divmod(n, 10)
        return DEC[d * 10] + ("" if not u else f" y {UNID[u]}")
    if n == 100:
        return "cien"
    if n < 1000:
        c, r = divmod(n, 100)
        return CEN[c * 100] + ("" if not r else " " + letras(r))
    m, r = divmod(n, 1000)
    pre = "mil" if m == 1 else letras(m).replace("uno", "un") + " mil"
    return pre + ("" if not r else " " + letras(r))


TITULOS_KEY = {"sla": "PLAZOS DE ENTREGA", "penalidad": "PENALIDADES POR INCUMPLIMIENTO", "ajuste": "PRECIO Y ACTUALIZACIÓN",
               "reentrega": "REENTREGAS Y DEVOLUCIONES", "fuerza_mayor": "CASO FORTUITO Y FUERZA MAYOR"}
TITULOS_GEN = ["PARTES", "OBJETO", "DEFINICIONES", "VIGENCIA", "OBLIGACIONES DEL TRANSPORTISTA", "OBLIGACIONES DE RUTAS DEL SUR",
               "SEGUROS", "PERSONAL Y RELACIÓN LABORAL", "CONFIDENCIALIDAD", "PROTECCIÓN DE DATOS PERSONALES",
               "FACTURACIÓN Y PAGO", "AUDITORÍA", "RESCISIÓN", "CESIÓN", "NOTIFICACIONES", "INDEMNIDAD",
               "SISTEMAS E INTEGRACIONES", "SEGURIDAD E HIGIENE", "ANTICORRUPCIÓN", "JURISDICCIÓN", "MISCELÁNEAS",
               "MEDIO AMBIENTE", "CALIDAD DE SERVICIO", "IMAGEN Y MARCA"]
FRASES = [
    "Las partes acuerdan que el presente se regirá por las disposiciones del Código Civil y Comercial de la Nación",
    "EL TRANSPORTISTA declara contar con la habilitación correspondiente expedida por la autoridad competente",
    "cualquier modificación deberá instrumentarse por escrito y con la firma de los representantes legales de ambas partes",
    "la falta de ejercicio de un derecho no implicará renuncia al mismo ni impedirá su ejercicio posterior",
    "EL TRANSPORTISTA mantendrá indemne a RUTAS DEL SUR frente a todo reclamo de terceros derivado de la prestación",
    "la información intercambiada tendrá carácter confidencial durante la vigencia y por dos (2) años posteriores",
    "los datos personales de los destinatarios serán tratados conforme la Ley N° 25.326 y su reglamentación",
    "el personal afectado al servicio dependerá exclusivamente de EL TRANSPORTISTA, quien asume todas las obligaciones laborales y previsionales",
    "las notificaciones se cursarán a los domicilios constituidos en el encabezado o a las direcciones de correo electrónico informadas",
    "EL TRANSPORTISTA deberá contratar y mantener vigentes los seguros de responsabilidad civil, carga y accidentes personales",
    "RUTAS DEL SUR podrá auditar en cualquier momento los registros operativos vinculados a los envíos",
    "EL TRANSPORTISTA deberá informar diariamente el estado de cada envío a través del canal de integración acordado",
    "las partes se someten a la jurisdicción de los Tribunales Ordinarios en lo Comercial de la Ciudad Autónoma de Buenos Aires",
    "la eventual nulidad de alguna cláusula no afectará la validez de las restantes",
    "EL TRANSPORTISTA garantiza que los vehículos afectados cuentan con la verificación técnica vehicular vigente",
]


def _filler(rng: random.Random, n: int) -> str:
    frases = [rng.choice(FRASES) for _ in range(n)]
    return ". ".join(f[0].upper() + f[1:] for f in frases) + "."


def texto_penalidad(t: dict, pen: dict, rng: random.Random) -> list:
    cl_sla = t["clausulas"]["sla"]
    out = []
    if pen["tipo"] == "porcentaje":
        v, tol = int(pen["valor"]), pen["tolerancia_pct"]
        tol_txt = (f"que exceda el {letras(int(tol))} por ciento ({tol} %) del total de envíos despachados en el mes calendario"
                   if tol else "sin tolerancia alguna")
        variantes = [
            f"Por cada envío entregado fuera del plazo previsto en la cláusula {cl_sla}, {tol_txt}, EL TRANSPORTISTA "
            f"reconocerá a RUTAS DEL SUR una bonificación equivalente al {letras(v)} por ciento ({v} %) de la tarifa "
            f"aplicable a dicho envío.",
            f"El incumplimiento del plazo de entrega establecido en la cláusula {cl_sla} dará lugar a una penalización del "
            f"{v} % ({letras(v)} por ciento) sobre la tarifa del envío demorado. La penalización se aplicará únicamente a los "
            f"envíos demorados {('en exceso del ' + str(tol) + ' % del total mensual') if tol else 'desde el primero'}.",
        ]
        out.append(rng.choice(variantes))
    elif pen["tipo"] == "monto_fijo":
        v, tol = int(pen["valor"]), pen["tolerancia_pct"]
        aj = (" Dicho importe se actualizará mensualmente según la variación del Índice de Precios al Consumidor (IPC) "
              "publicado por el INDEC, tomando como base el mes de diciembre de 2025.") if pen.get("ajusta_ipc") else \
             " Dicho importe es fijo y no está sujeto a actualización."
        tol_txt = f", en la medida en que superen el {tol} % de los envíos del mes" if tol else ""
        out.append(f"Por cada envío cuya entrega supere el plazo de la cláusula {cl_sla}{tol_txt}, EL TRANSPORTISTA abonará "
                   f"a RUTAS DEL SUR una multa de PESOS {letras(v).upper()} ({fmt_ars(v, 0)}).{aj}")
    else:
        out.append(f"Se considerará nivel de cumplimiento mensual al porcentaje de envíos entregados dentro del plazo de la "
                   f"cláusula {cl_sla} sobre el total de envíos despachados en el mes. Cuando el nivel de cumplimiento sea "
                   f"inferior a los umbrales de la tabla siguiente, se aplicará sobre el monto neto facturado del mes el "
                   f"descuento correspondiente al tramo más exigente que resulte aplicable:")
        out.append([["Nivel de cumplimiento", "Descuento sobre la factura del mes"]] +
                   [[f"Menor a {tr['cumplimiento_menor_a']} %", f"{tr['pct_factura']} %"] for tr in pen["tramos"]])
    if pen.get("fuerza_mayor_lluvia_mm"):
        mm = pen["fuerza_mayor_lluvia_mm"]
        out.append(f"No se computarán a los fines de esta cláusula los envíos cuya fecha de vencimiento del plazo coincida con "
                   f"un día en que la precipitación registrada en la ciudad de destino sea igual o superior a {letras(int(mm))} "
                   f"milímetros ({mm} mm), conforme los registros meteorológicos oficiales.")
    return out


def clausulas_clave(t: dict, rng: random.Random) -> dict[str, list]:
    k = t["clausulas"]
    sla = t["sla"]["horas"]
    aj = t["ajuste"]
    if aj["tipo"] == "ipc":
        aj_txt = (f"Las tarifas del Anexo I se actualizarán con frecuencia {aj['frecuencia']} según la variación del IPC "
                  f"(INDEC) entre el mes base (diciembre de 2025) y el mes anterior al de prestación del servicio.")
    else:
        w = int(aj["peso_gasoil"] * 100)
        aj_txt = (f"Las tarifas se actualizarán mensualmente mediante la siguiente fórmula polinómica: Tarifa = Tarifa base × "
                  f"({(100 - w) / 100:.2f} × IPC(m-1)/IPC(base) + {w / 100:.2f} × GO(m-1)/GO(base)), donde IPC es el Índice de "
                  f"Precios al Consumidor del INDEC y GO el precio promedio del gasoil grado 2 en surtidor en la provincia de "
                  f"prestación publicado por la Secretaría de Energía; base: diciembre de 2025. El componente de combustible "
                  f"NO podrá ajustarse por IPC.")
    re = t["reentrega"]
    re_txt = (f"Cada nueva visita al domicilio originada en la ausencia del destinatario, debidamente acreditada con registro "
              f"de geolocalización, se facturará al {re['pct_tarifa']} % de la tarifa del envío. No se facturarán reentregas "
              f"originadas en causas imputables a EL TRANSPORTISTA." if re["cobrable"] else
              "Las reentregas no generarán cargo adicional alguno para RUTAS DEL SUR, cualquiera sea su causa.")
    pen = t["penalidad"]
    return {
        k["sla"]: [f"EL TRANSPORTISTA se obliga a realizar el primer intento de entrega dentro de las {letras(sla)} ({sla}) "
                   f"horas contadas desde el despacho del envío en el depósito de RUTAS DEL SUR, sin computar domingos ni "
                   f"feriados nacionales. Se considera cumplido el plazo con el primer intento de entrega documentado, siempre "
                   f"que el registro de geolocalización acredite la presencia en el domicilio de destino."],
        k["penalidad"]: texto_penalidad(t, pen, rng),
        k["tope"]: [f"La suma de las penalidades aplicables en un mes calendario no podrá exceder el "
                    f"{letras(int(pen['tope_pct_factura']))} por ciento ({pen['tope_pct_factura']} %) del monto neto (sin IVA) "
                    f"correctamente facturado por EL TRANSPORTISTA en dicho mes."],
        k["ajuste"]: [aj_txt],
        k["reentrega"]: [re_txt],
        k["fuerza_mayor"]: ["Ninguna de las partes será responsable por el incumplimiento de sus obligaciones cuando éste obedezca "
                            "a caso fortuito o fuerza mayor en los términos del artículo 1730 del Código Civil y Comercial. "
                            "Las condiciones climáticas solo constituirán fuerza mayor en los supuestos expresamente previstos en "
                            "este contrato."],
    }


def _estilos():
    ss = getSampleStyleSheet()
    return {"t": ParagraphStyle("t", parent=ss["Title"], fontSize=15), "h": ParagraphStyle("h", parent=ss["Heading3"], spaceBefore=10),
            "p": ParagraphStyle("p", parent=ss["BodyText"], alignment=TA_JUSTIFY, fontSize=9.5, leading=13)}


def _tabla(rows):
    tb = Table(rows, hAlign="LEFT")
    tb.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, "#555555"), ("BACKGROUND", (0, 0), (-1, 0), "#e5e5e5"),
                            ("FONTSIZE", (0, 0), (-1, -1), 8.5)]))
    return tb


def contrato(t: dict, out: Path) -> Path:
    rng = random.Random(f"contrato{t['id']}")
    st = _estilos()
    clave = clausulas_clave(t, rng)
    tipos = {v: k for k, v in t["clausulas"].items()}
    secciones_clave: dict[int, str] = {}
    for n in t["clausulas"].values():  # si penalidad y tope comparten sección, el título es el de penalidades
        sec = int(n.split(".")[0])
        if tipos[n] in TITULOS_KEY or sec not in secciones_clave:
            secciones_clave[sec] = tipos[n] if tipos[n] in TITULOS_KEY else secciones_clave.get(sec, tipos[n])
    n_sec = max(22, max(secciones_clave) + 3)
    gen = iter(rng.sample(TITULOS_GEN, len(TITULOS_GEN)) * 2)
    story = [Paragraph(f"CONTRATO DE PRESTACIÓN DE SERVICIOS DE TRANSPORTE Y DISTRIBUCIÓN N° {t['contrato']['numero']}", st["t"]),
             Paragraph(f"Entre RUTAS DEL SUR S.A., CUIT 30-71000111-8, con domicilio en Av. Corrientes 1234, CABA (en adelante "
                       f"\"RUTAS DEL SUR\"), y {t['razon_social'].upper()}, CUIT {t['cuit']} (en adelante \"EL TRANSPORTISTA\"), "
                       f"se celebra el presente contrato en la Ciudad Autónoma de Buenos Aires, a los {t['contrato']['firma'][8:]} "
                       f"días del mes {t['contrato']['firma'][5:7]} de {t['contrato']['firma'][:4]}, con vigencia a partir del "
                       f"{t['contrato']['vigencia_desde']}, sujeto a las siguientes cláusulas:", st["p"]), Spacer(1, 8)]
    filler_por_sub = max(3, round(t["contrato"]["paginas"] * 47 / (n_sec * 4)))
    for s in range(1, n_sec + 1):
        tipo_sec = secciones_clave.get(s)
        titulo = TITULOS_KEY.get(tipo_sec, None) or next(gen)
        story.append(Paragraph(f"CLÁUSULA {s}. {titulo}", st["h"]))
        subs = max([int(n.split(".")[1]) for n in t["clausulas"].values() if int(n.split(".")[0]) == s] + [rng.randint(2, 5)])
        for sub in range(1, subs + 1):
            num = f"{s}.{sub}"
            bloques = clave.get(num) or [_filler(rng, filler_por_sub)]
            for i, b in enumerate(bloques):
                if isinstance(b, list):
                    story.append(_tabla(b))
                else:
                    story.append(Paragraph((f"<b>{num}.</b> " if i == 0 else "") + b, st["p"]))
    story += [PageBreak(), Paragraph("ANEXO I — TARIFAS POR ENVÍO (ARS, sin IVA, base diciembre de 2025)", st["h"])]
    rows = [["Zona", "Hasta 5 kg", "De 5 a 20 kg", "Más de 20 kg"]]
    for tier, vals in t["tarifas"].items():
        rows.append([f"Zona {tier}"] + [fmt_ars(v, 0) for v in vals])
    story.append(_tabla(rows))
    zonas = [z for z in C.ZONAS if z.ciudad in t["ciudades"]]
    story.append(Spacer(1, 6))
    story.append(Paragraph("Zonas: " + "; ".join(f"{z.nombre} ({z.ciudad}) = Zona {z.tier}" for z in zonas) + ".", st["p"]))
    story += [Spacer(1, 30), Paragraph("En prueba de conformidad se firman dos ejemplares de un mismo tenor y a un solo efecto.", st["p"])]
    p = out / f"contrato_{t['id']}_{t['contrato']['numero']}.pdf"
    out.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(p), pagesize=A4, leftMargin=2.2 * cm, rightMargin=2.2 * cm, topMargin=2 * cm, bottomMargin=2 * cm,
                      title=f"Contrato {t['contrato']['numero']}", author="Rutas del Sur S.A. — Legales").build(story)
    return p


def adenda(t: dict, a: dict, out: Path) -> Path:
    rng = random.Random(f"adenda{t['id']}{a['numero']}")
    st = _estilos()
    t2 = {**t, "penalidad": a["penalidad"]}
    clausulas = []
    if a["clausula"] == "Segunda":
        clausulas.append(("PRIMERA", ["Se actualizan los domicilios electrónicos para notificaciones: operaciones@"
                                      f"{t['id'].lower()}.com.ar y transportistas@rutasdelsur.com.ar."]))
    clausulas.append((a["clausula"].upper(), [f"Se sustituye el texto de la cláusula {a['modifica']} del Contrato "
                                              f"{t['contrato']['numero']}, que quedará redactada de la siguiente manera:"]
                      + texto_penalidad(t2, a["penalidad"], rng)))
    clausulas.append(("TERCERA" if a["clausula"] == "Segunda" else "SEGUNDA",
                      [f"Lo dispuesto en la presente adenda regirá para los servicios prestados a partir del "
                       f"{a['vigencia_desde']}. Las restantes cláusulas del contrato mantienen su plena vigencia."]))
    story = [Paragraph(f"ADENDA N° {a['numero']} AL CONTRATO N° {t['contrato']['numero']}", st["t"]),
             Paragraph(f"Entre RUTAS DEL SUR S.A. y {t['razon_social'].upper()} (CUIT {t['cuit']}), en la Ciudad Autónoma de "
                       f"Buenos Aires, el {a['fecha']}, en virtud de: {a['motivo'].lower()}, acuerdan:", st["p"])]
    for nom, bloques in clausulas:
        story.append(Paragraph(f"CLÁUSULA {nom}", st["h"]))
        for b in bloques:
            story.append(_tabla(b) if isinstance(b, list) else Paragraph(b, st["p"]))
    p = out / f"adenda_{t['id']}_{a['numero']}_{t['contrato']['numero']}.pdf"
    SimpleDocTemplate(str(p), pagesize=A4, title=f"Adenda {a['numero']} {t['contrato']['numero']}").build(story)
    return p


def generar_todos(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    ps = []
    for t in ctr.cargar(C.DATA / "contratos.yml").values():
        ps.append(contrato(t, out))
        ps += [adenda(t, a, out) for a in t.get("adendas", [])]
    return ps


if __name__ == "__main__":
    for p in generar_todos(C.SALIDA / "documentos" / "contratos"):
        print(p)
