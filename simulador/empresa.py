"""La operación de Rutas del Sur, día por día (enero → fecha de corte).

Por cada orden: compra (OMS) → ola de despacho del depósito (WMS) → transportista (capacidad diaria que se satura)
→ intentos de entrega (lluvia REAL, domingos y feriados, ausentes, direcciones) → eventos GPS → facturación según el
contrato vigente (ajuste por IPC / gasoil reales) → reclamos de clientes.

Genera dos versiones de lo que pasó:
  - lo REPORTADO (lo que los sistemas y los transportistas dicen: intentos, facturas, GPS con ruido)
  - la VERDAD (qué intento existió de verdad, cuánto se debió facturar, cuánta penalidad corresponde)
La plataforma solo ve lo reportado. La verdad sirve para evaluar el análisis y a los agentes.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from rutas_del_sur import contratos as ctr
from rutas_del_sur import penalidades
from rutas_del_sur.tiempo import horas_habiles
from simulador import config as C
from simulador.escenario import Escenario

H = timedelta(hours=1)
OFF = timedelta(hours=C.UTC_OFFSET_AR)  # local = utc + OFF


def _id(*partes) -> str:
    return hashlib.blake2b("|".join(map(str, partes)).encode(), digest_size=8).hexdigest()


def _mes(d: date | datetime) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _mes_anterior(m: str) -> str:
    y, mm = map(int, m.split("-"))
    return f"{y - (mm == 1):04d}-{12 if mm == 1 else mm - 1:02d}"


@dataclass
class Dataset:
    ordenes: list[dict] = field(default_factory=list)
    ordenes_eventos: list[dict] = field(default_factory=list)   # cambios en el OMS (para CDC): dirección, cancelación, borrado
    despachos: list[dict] = field(default_factory=list)         # WMS (hora local sin zona)
    entregas: list[dict] = field(default_factory=list)          # verdad por orden despachada
    intentos: list[dict] = field(default_factory=list)          # reportados por el transportista (+ flag real)
    gps: list[tuple] = field(default_factory=list)
    facturas: list[dict] = field(default_factory=list)          # cabecera + resumen
    facturas_lineas: list[dict] = field(default_factory=list)   # anexo de re-entregas facturadas
    verdad_penalidades: list[dict] = field(default_factory=list)
    verdad_facturacion: list[dict] = field(default_factory=list)
    reclamos: list[dict] = field(default_factory=list)
    erp: list[dict] = field(default_factory=list)
    choferes: list[dict] = field(default_factory=list)


GPS_COLS = ("event_id", "device_id", "chofer_id", "transportista", "guia", "tipo", "ts_dispositivo", "ts_recibido",
            "lat", "lon", "precision_m", "bateria_pct")


class Indices:
    """IPC y gasoil reales para el ajuste de tarifas (con extrapolación del último mes publicado)."""

    def __init__(self, pub: dict):
        self.ipc = dict(pub["ipc_nivel"])
        self.gas = defaultdict(dict)
        for k, v in pub["gasoil"]["precios"].items():
            prov, m = k.split("|")
            self.gas[prov][m] = v
        self.prov = {c: v["provincia"] for c, v in pub["ciudades"].items()}

    @staticmethod
    def _get(serie: dict, m: str) -> float:
        if m in serie:
            return serie[m]
        ks = sorted(serie)
        if m < ks[0]:
            return serie[ks[0]]
        last, prev = serie[ks[-1]], serie[ks[-2]]
        n = (int(m[:4]) - int(ks[-1][:4])) * 12 + int(m[5:]) - int(ks[-1][5:])
        return last * (last / prev) ** n

    def ipc_f(self, m: str, base: str) -> float:
        return self._get(self.ipc, m) / self._get(self.ipc, base)

    def gas_f(self, ciudad: str, m: str, base: str) -> float:
        s = self.gas[self.prov[ciudad]]
        return self._get(s, m) / self._get(s, base)

    def factor(self, t: dict, ciudad: str, mes_servicio: str, usar_ipc_en_gasoil: bool = False) -> float:
        aj = t["ajuste"]
        ref = _mes_anterior(mes_servicio)
        if aj["frecuencia"] == "trimestral":
            mm = int(mes_servicio[5:])
            q0 = f"{mes_servicio[:4]}-{((mm - 1) // 3) * 3 + 1:02d}"
            ref = _mes_anterior(q0)
        ref = max(ref, aj["base"])
        if aj["tipo"] == "ipc":
            return self.ipc_f(ref, aj["base"])
        w = aj["peso_gasoil"]
        g = self.ipc_f(ref, aj["base"]) if usar_ipc_en_gasoil else self.gas_f(ciudad, ref, aj["base"])
        return (1 - w) * self.ipc_f(ref, aj["base"]) + w * g


class Empresa:
    def __init__(self, esc: Escenario, escala: float = C.ESCALA, desde: date = C.DESDE, hasta: date = C.HASTA,
                 semilla: int = 20260101):
        self.esc, self.escala, self.desde, self.hasta = esc, escala, desde, hasta
        self.rng = random.Random(semilla)
        self.pub = C.publicos()
        self.idx = Indices(self.pub)
        self.contratos = ctr.cargar(C.DATA / "contratos.yml")
        self.feriados = {date.fromisoformat(f["fecha"]) for f in self.pub["feriados"]}
        self.eventos_ecom = [(date.fromisoformat(e["desde"]), date.fromisoformat(e["hasta"]), e["evento"])
                             for e in self.pub["eventos_ecommerce"]]
        self.ds = Dataset()
        self.n_orden = 0
        # transportistas por ciudad y su share
        self.por_ciudad: dict[str, list[tuple[str, float]]] = defaultdict(list)
        for tid, t in self.contratos.items():
            for ciudad, sh in t["ciudades"].items():
                self.por_ciudad[ciudad].append((tid, sh))
        self.calidad = {tid: random.Random(f"cal{tid}").uniform(0.92, 1.12) for tid in self.contratos}
        self.choferes: dict[tuple[str, str], list[str]] = {}
        self.carga: Counter = Counter()  # (tid, ciudad, fecha) → entregas asignadas

    # ------------------------------------------------------------------ calendario
    def lluvia(self, ciudad: str, d: date) -> float:
        return self.pub["clima"].get(ciudad, {}).get(d.isoformat(), {}).get("lluvia_mm", 0.0)

    def habil(self, d: date) -> bool:
        return d.weekday() < 6 and d not in self.feriados

    def evento_ecom(self, d: date) -> str | None:
        return next((n for a, b, n in self.eventos_ecom if a <= d <= b), None)

    def volumen(self, ciudad: str, d: date) -> int:
        meses = (d.year - 2026) * 12 + d.month - 1 + d.day / 30
        v = C.ENTREGAS_DIA_ESCALA_1 * self.escala * C.CIUDADES[ciudad]["share"] * C.DIA_SEMANA[d.weekday()]
        v *= (1 + C.CRECIMIENTO_MENSUAL) ** meses
        ev = self.evento_ecom(d)
        v *= {"Hot Sale": 2.6, "CyberMonday": 2.9, "Black Friday": 1.9}.get(ev, 1.0)
        if d in self.feriados:
            v *= 0.6
        return max(0, round(self.rng.gauss(v, math.sqrt(v))))

    def capacidad(self, tid: str, ciudad: str, d: date) -> int:
        sh = dict(self.por_ciudad[ciudad])[tid]
        base = C.ENTREGAS_DIA_ESCALA_1 * self.escala * C.CIUDADES[ciudad]["share"] * sh * 1.05 * 1.36
        meses = (d.year - 2026) * 12 + d.month - 1
        return max(3, round(base * (1 + 0.004 * meses)))

    # ------------------------------------------------------------------ choferes
    def chofer(self, tid: str, ciudad: str, d: date) -> str:
        key = (tid, ciudad)
        if key not in self.choferes:
            n = max(3, round(12 * self.escala / 0.03 * dict(self.por_ciudad[ciudad])[tid] * C.CIUDADES[ciudad]["share"] * 3))
            self.choferes[key] = [f"{tid}-{ciudad[:3].upper()}-{i:03d}" for i in range(n)]
            for c in self.choferes[key]:
                self.ds.choferes.append({"chofer_id": c, "transportista": tid, "ciudad": ciudad, "alta": "2025-12-01"})
        ev = self.esc.activo("reemplazo_choferes", d)
        if ev and ev.params["transportista"] == tid:
            nuevos = f"{key}-nuevos"
            if nuevos not in self.choferes:
                self.choferes[nuevos] = [f"{tid}-{ciudad[:3].upper()}-N{i:02d}" for i in range(len(self.choferes[key]))]
                for c in self.choferes[nuevos]:
                    self.ds.choferes.append({"chofer_id": c, "transportista": tid, "ciudad": ciudad, "alta": ev.desde})
            pool = self.choferes[key][: len(self.choferes[key]) // 3] + self.choferes[nuevos]
            return self.rng.choice(pool)
        return self.rng.choice(self.choferes[key])

    # ------------------------------------------------------------------ simulación
    def correr(self) -> Dataset:
        d = self.desde
        while d <= self.hasta:
            for ciudad in C.CIUDADES:
                for _ in range(self.volumen(ciudad, d)):
                    self.orden(ciudad, d)
            d += timedelta(days=1)
        self.facturar()
        self.erp()
        return self.ds

    def zona(self, ciudad: str, d: date) -> C.Zona:
        zs = C.ZONAS_POR_CIUDAD[ciudad]
        w = [z.share for z in zs]
        ev = self.esc.activo("mezcla_zonas", d)
        if ev:
            w = [x * (ev.params["mult_zona_c"] if z.tier == "C" else 1) for x, z in zip(w, zs, strict=True)]
        return self.rng.choices(zs, w)[0]

    def despacho(self, ciudad: str, creada_local: datetime) -> tuple[datetime, int]:
        dep = C.CIUDADES[ciudad]["deposito"]
        olas = C.DEPOSITOS[dep]["olas"]
        d0 = creada_local.date()
        ev = self.esc.activo("despacho_tarde_rosario", d0) if ciudad == "Rosario" else None
        if ev:
            olas = [o for o in olas if o != 23]
        t = creada_local + timedelta(hours=2 + self.rng.random())  # preparación (picking)
        for k in range(10):
            dia = d0 + timedelta(days=k)
            if not self.habil(dia):
                continue
            for o in olas:
                ola = datetime.combine(dia, datetime.min.time()) + timedelta(hours=o)
                if ola >= t:
                    extra = timedelta(minutes=self.rng.randint(0, 50))
                    if ev and self.rng.random() < ev.params["prob_atraso"]:
                        extra += timedelta(hours=ev.params["demora_extra_h"] * self.rng.uniform(0.6, 1.4))
                    return ola + extra, o
        raise RuntimeError("sin ola de despacho")

    def siguiente_habil(self, t_local: datetime) -> datetime:
        while not self.habil(t_local.date()):
            t_local += timedelta(days=1)
            t_local = t_local.replace(hour=max(9, min(t_local.hour, 18)))
        if t_local.hour >= 22:
            t_local = datetime.combine(t_local.date() + timedelta(days=1), datetime.min.time()) + timedelta(hours=8 + self.rng.random() * 2.5)
            return self.siguiente_habil(t_local)
        if t_local.hour < 8:
            t_local = t_local.replace(hour=8 + int(self.rng.random() * 3))
        return t_local

    def orden(self, ciudad: str, d: date) -> None:
        r = self.rng
        self.n_orden += 1
        oid = f"OR-{d:%y%m}-{self.n_orden:07d}"
        z = self.zona(ciudad, d)
        hora = min(23.99, max(0.0, r.gauss(14, 4.5)))
        creada_local = datetime.combine(d, datetime.min.time()) + timedelta(hours=hora)
        creada = creada_local - OFF
        peso = round(min(60, r.lognormvariate(1.0, 0.9)), 2)
        prom = C.CIUDADES[ciudad]["promesa_h"]
        ev = self.esc.activo("promesa_48h_cordoba", d) if ciudad == "Córdoba" else None
        if ev:
            prom = ev.params["promesa_h"]
        ang, dist = r.uniform(0, 2 * math.pi), z.radio_km * math.sqrt(r.random())
        lat = z.lat + dist / 111 * math.cos(ang)
        lon = z.lon + dist / (111 * math.cos(math.radians(z.lat))) * math.sin(ang)
        guia = f"RDS{_id(oid)[:10].upper()}"
        o = {"orden_id": oid, "cliente_id": f"CL-{r.randint(1, int(400_000 * self.escala / 0.03)):07d}",
             "creada_utc": creada, "ciudad": ciudad, "zona_id": z.id, "tier": z.tier, "lat": round(lat, 5),
             "lon": round(lon, 5), "peso_kg": peso, "promesa_h": prom, "guia": guia,
             "canal_venta": r.choices(["tienda_propia", "marketplace", "b2b"], [0.45, 0.45, 0.10])[0],
             "estado": "creada", "borrada": False}
        self.ds.ordenes.append(o)
        # cancelación antes del despacho
        if r.random() < 0.02:
            self.ds.ordenes_eventos.append({"orden_id": oid, "ts_utc": creada + timedelta(hours=r.uniform(0.2, 3)),
                                            "tipo": "cancelacion", "detalle": "cliente"})
            o["estado"] = "cancelada"
            return
        if r.random() < 0.0015:  # órdenes de prueba que el OMS borra (DELETE físico)
            o["borrada"] = True
            self.ds.ordenes_eventos.append({"orden_id": oid, "ts_utc": creada + timedelta(hours=1), "tipo": "delete",
                                            "detalle": "orden de prueba"})
            return
        desp_local, ola = self.despacho(ciudad, creada_local)
        desp = desp_local - OFF
        cambio_tarde = False
        if r.random() < 0.03:  # cambio de dirección
            antes = r.random() < 0.75
            ts = creada + (desp - creada) * r.uniform(0.1, 0.9) if antes else desp + timedelta(hours=r.uniform(1, 10))
            cambio_tarde = not antes
            self.ds.ordenes_eventos.append({"orden_id": oid, "ts_utc": ts, "tipo": "cambio_direccion",
                                            "detalle": "antes_despacho" if antes else "despues_despacho"})
        dep = C.CIUDADES[ciudad]["deposito"]
        self.ds.despachos.append({"despacho_id": f"D-{_id(oid, 'd')[:12]}", "orden_id": oid, "deposito": dep,
                                  "ola": ola, "desp_utc": desp})
        # transportista
        tids = self.por_ciudad[ciudad]
        tid = r.choices([t for t, _ in tids], [s for _, s in tids])[0]
        t = self.contratos[tid]
        self.carga[(tid, ciudad, desp_local.date())] += 1
        sobrecarga = self.carga[(tid, ciudad, desp_local.date())] > self.capacidad(tid, ciudad, desp_local.date())
        sla = t["sla"]["horas"]
        tiempo = r.lognormvariate(math.log(0.3 * sla * self.calidad[tid]), 0.5)
        if sobrecarga:
            tiempo += 24 * r.uniform(0.8, 1.3)
        intento_local = self.siguiente_habil(desp_local + timedelta(hours=tiempo))
        mm = self.lluvia(ciudad, intento_local.date())
        if mm >= 10:  # con lluvia se tarda más (y a veces se pasa al día siguiente)
            extra = (0.25 if mm < 25 else 0.6) * tiempo + (24 if r.random() < (0.12 if mm < 25 else 0.35) else 0)
            intento_local = self.siguiente_habil(intento_local + timedelta(hours=extra))
        ev_fake = self.esc.activo("reemplazo_choferes", d)
        tasa_fake = ev_fake.params["tasa_ausente_falso"] if ev_fake and ev_fake.params["transportista"] == tid else 0.006
        intentos, entregada, estado, primer_valido = [], None, "devuelto", None
        for n in range(1, 5):
            chofer = self.chofer(tid, ciudad, intento_local.date())
            p_dir = 0.25 if cambio_tarde and n == 1 else 0.012
            if r.random() < tasa_fake:
                rep, real = "ausente", False
            else:
                x = r.random()
                rep = ("direccion_erronea" if x < p_dir else "ausente" if x < p_dir + 0.075 else
                       "rechazado" if x < p_dir + 0.085 else "entregado")
                real = True
            t_utc = intento_local - OFF
            intentos.append({"intento_id": _id(guia, n), "guia": guia, "orden_id": oid, "transportista": tid,
                             "n": n, "ts_utc": t_utc, "resultado": rep, "chofer_id": chofer, "visita_real": real})
            if real and primer_valido is None:
                primer_valido = t_utc
            self.gps_intento(guia, tid, ciudad, chofer, o, desp if n == 1 else None, t_utc, rep, real)
            if rep == "entregado":
                entregada, estado = t_utc, "entregado"
                break
            if rep == "rechazado" or n == 3 and real or n == 4:
                estado = "rechazado" if rep == "rechazado" else "devuelto"
                break
            sig = intento_local + timedelta(days=1)
            intento_local = self.siguiente_habil(sig.replace(hour=9) + timedelta(hours=r.uniform(0.5, 9)))
        self.ds.intentos.extend(intentos)
        reales = [i for i in intentos if i["visita_real"]]
        vence_local = desp_local + timedelta(hours=sla)
        e = {
            "orden_id": oid, "guia": guia, "transportista": tid, "ciudad": ciudad, "zona_id": z.id, "tier": z.tier,
            "banda_peso": ctr.banda_peso(peso), "peso_kg": peso, "creada_utc": creada, "despachada_utc": desp,
            "primer_intento_valido_utc": primer_valido, "entregada_utc": entregada, "estado_final": estado,
            "intentos_reportados": len(intentos), "intentos_reales": len(reales),
            "ausentes_falsos": len(intentos) - len(reales), "promesa_h": prom, "sla_h": sla,
            "sobrecarga": sobrecarga, "lluvia_vencimiento_mm": self.lluvia(ciudad, vence_local.date()),
            "mes_servicio": _mes(desp_local),
        }
        fin = entregada or (intentos[-1]["ts_utc"])
        hh = lambda a, b: horas_habiles(a + OFF, b + OFF, self.feriados)  # noqa: E731
        h_cli, h_sla, h_rep = hh(creada, fin), hh(desp, primer_valido or fin), hh(desp, intentos[0]["ts_utc"])
        # se compara SIN redondear (24,004 h es tarde); se guarda redondeado para mostrar
        e["horas_cliente"], e["tarde_cliente"] = round(h_cli, 2), h_cli > prom
        e["horas_sla_real"], e["tarde_sla_real"] = round(h_sla, 2), h_sla > sla
        e["horas_sla_reportado"], e["tarde_sla_reportado"] = round(h_rep, 2), h_rep > sla
        self.ds.entregas.append(e)
        o["estado"] = estado
        self.reclamo(o, e)

    # ------------------------------------------------------------------ GPS
    def gps_intento(self, guia, tid, ciudad, chofer, o, desp, t_utc, resultado, real) -> None:
        r = self.rng
        dep = C.DEPOSITOS[C.CIUDADES[ciudad]["deposito"]]
        dev = f"DV-{_id(chofer)[:8]}"
        inicio = desp + timedelta(minutes=20) if desp else t_utc - timedelta(hours=r.uniform(1.5, 4))
        offline = r.random() < 0.01  # celular sin señal: manda todo junto horas después
        pts = [("salida", inicio, dep["lat"], dep["lon"])]
        for k in (1, 2):
            f = k / 3
            pts.append(("ping", inicio + (t_utc - inicio) * f, dep["lat"] + (o["lat"] - dep["lat"]) * f,
                        dep["lon"] + (o["lon"] - dep["lon"]) * f))
        if real:
            pts.append(("llegada", t_utc - timedelta(minutes=r.uniform(1, 6)), o["lat"], o["lon"]))
            pts.append((resultado, t_utc, o["lat"], o["lon"]))
        else:  # "ausente" cargado desde otro lado (nunca fue al domicilio)
            f = r.uniform(0.2, 0.6)
            pts.append((resultado, t_utc, dep["lat"] + (o["lat"] - dep["lat"]) * f, dep["lon"] + (o["lon"] - dep["lon"]) * f))
        for k, (tipo, ts, lat, lon) in enumerate(pts):
            lat += r.gauss(0, 0.0003)
            lon += r.gauss(0, 0.0003)
            if tipo == "ping" and r.random() < 0.005:  # GPS que salta ~50 km
                lat += 0.45
            rec = ts + timedelta(seconds=r.uniform(1, 40))
            if offline:
                rec = t_utc + timedelta(hours=r.uniform(2, 3.5))
            ev = (_id(guia, t_utc, k), dev, chofer, tid, guia, tipo, ts, rec, round(lat, 6), round(lon, 6),
                  round(r.uniform(4, 25), 1), r.randint(8, 100))
            self.ds.gps.append(ev)
            if r.random() < 0.02:  # duplicado (reintento de la app)
                self.ds.gps.append(ev[:7] + (rec + timedelta(seconds=r.uniform(5, 300)),) + ev[8:])

    # ------------------------------------------------------------------ reclamos
    def reclamo(self, o: dict, e: dict) -> None:
        from simulador.reclamos import generar  # import local: módulo de textos
        r = self.rng
        p = (0.004 + (0.10 if e["tarde_cliente"] else 0) + (0.35 if e["estado_final"] == "devuelto" else 0)
             + (0.15 if e["ausentes_falsos"] else 0))
        if r.random() < p:
            self.ds.reclamos.append(generar(r, o, e))

    # ------------------------------------------------------------------ facturación
    def facturar(self) -> None:
        por_tm: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for e in self.ds.entregas:
            por_tm[(e["transportista"], e["mes_servicio"])].append(e)
        ultimo_mes = _mes(self.hasta)
        n_fact = Counter()
        for (tid, mes), ents in sorted(por_tm.items()):
            if mes >= ultimo_mes:
                continue  # el mes en curso todavía no se facturó
            t = self.contratos[tid]
            ev_s = self.esc.activo("sobrefacturacion", date.fromisoformat(mes + "-01"))
            ev_g = self.esc.activo("ajuste_gasoil_mal", date.fromisoformat(mes + "-01"))
            mal_gas = bool(ev_g and ev_g.params["transportista"] == tid)
            resumen: dict[tuple, dict] = {}
            lineas, neto_fact, neto_ok = [], 0.0, 0.0
            reent_pct = t["reentrega"]["pct_tarifa"] / 100 if t["reentrega"]["cobrable"] else 0.0
            rs = random.Random(f"fact{tid}{mes}")
            for e in ents:
                f_ok = self.idx.factor(t, e["ciudad"], mes)
                f_fac = self.idx.factor(t, e["ciudad"], mes, usar_ipc_en_gasoil=mal_gas)
                base = t["tarifas"][e["tier"]][e["banda_peso"]]
                tar_fac, tar_ok = round(base * f_fac, 2), round(base * f_ok, 2)
                e["tarifa_correcta"] = tar_ok
                k = (e["ciudad"], e["tier"], e["banda_peso"], tar_fac)
                rr = resumen.setdefault(k, {"cantidad": 0, "tarifa": tar_fac})
                rr["cantidad"] += 1
                neto_fact += tar_fac
                neto_ok += tar_ok
                re_rep = max(0, e["intentos_reportados"] - 1)
                re_real = max(0, e["intentos_reales"] - 1) if e["intentos_reales"] else 0
                for j in range(re_rep):
                    m = round(tar_fac * reent_pct, 2)
                    if m:
                        lineas.append({"guia": e["guia"], "fecha": (e["despachada_utc"] + timedelta(days=j + 1)).date(),
                                       "zona": e["zona_id"], "concepto": "Reentrega", "monto": m, "fantasma": False,
                                       "por_ausente_falso": j >= re_real})
                        neto_fact += m
                neto_ok += round(tar_ok * reent_pct, 2) * re_real
                if ev_s and ev_s.params["transportista"] == tid and re_rep == 0 and e["estado_final"] == "entregado" \
                        and rs.random() < ev_s.params["tasa"]:
                    m = round(tar_fac * max(reent_pct, 0.5), 2)
                    lineas.append({"guia": e["guia"], "fecha": (e["despachada_utc"] + timedelta(days=1)).date(),
                                   "zona": e["zona_id"], "concepto": "Reentrega", "monto": m, "fantasma": True,
                                   "por_ausente_falso": False})
                    neto_fact += m
            n_fact[tid] += 1
            y, mm = map(int, mes.split("-"))
            emision = date(y + (mm == 12), 1 if mm == 12 else mm + 1, 1) + timedelta(days=2 + rs.randint(0, 4))
            nro = f"A-{3 + list(self.contratos).index(tid):04d}-{int(mes[2:4]) * 1000 + n_fact[tid]:08d}"
            fid = f"F-{tid}-{mes}"
            neto_fact = round(neto_fact, 2)
            self.ds.facturas.append({
                "factura_id": fid, "numero": nro, "transportista": tid, "razon_social": t["razon_social"],
                "cuit": t["cuit"], "mes_servicio": mes, "emision": emision, "canal": t["canal"],
                "neto": neto_fact, "iva": round(neto_fact * 0.21, 2), "total": round(neto_fact * 1.21, 2),
                "resumen": [{"ciudad": c, "tier": ti, "banda_peso": b, **v} for (c, ti, b, _), v in sorted(resumen.items())],
                "contrato": t["contrato"]["numero"]})
            for ln in lineas:
                ln.update(factura_id=fid, transportista=tid)
            self.ds.facturas_lineas.extend(lineas)
            fantasmas = sum(ln["monto"] for ln in lineas if ln["fantasma"])
            self.ds.verdad_facturacion.append({
                "factura_id": fid, "transportista": tid, "mes_servicio": mes, "neto_facturado": neto_fact,
                "neto_correcto": round(neto_ok, 2), "diferencia": round(neto_fact - neto_ok, 2),
                "reentregas_fantasma_monto": round(fantasmas, 2),
                "reentregas_por_ausente_falso_monto": round(sum(ln["monto"] for ln in lineas if ln["por_ausente_falso"]), 2),
                "ajuste_mal_aplicado": mal_gas})
            self.ds.verdad_penalidades.append(self.penalidad(t, mes, ents, neto_ok))

    def penalidad(self, t: dict, mes: str, ents: list[dict], neto_ok: float) -> dict:
        tv = ctr.vigente(t, date.fromisoformat(mes + "-01"))
        fm = tv.penalidad.get("fuerza_mayor_lluvia_mm")
        comp = [e for e in ents if not (fm and e["lluvia_vencimiento_mm"] >= fm)]
        tarde = [e for e in comp if e["tarde_sla_real"]]
        f_ipc = self.idx.ipc_f(max(_mes_anterior(mes), t["ajuste"]["base"]), t["ajuste"]["base"])
        res = penalidades.calcular(tv.penalidad, len(comp), len(tarde), neto_ok,
                                   tarifa_tarde_total=sum(e["tarifa_correcta"] for e in tarde),
                                   excluidas_fuerza_mayor=len(ents) - len(comp), factor_ipc=f_ipc)
        tarde_rep = sum(e["tarde_sla_reportado"] for e in comp)
        return {"transportista": t["id"], "mes": mes, **res.dict(), "clausula": tv.clausula_penalidad,
                "clausula_tope": tv.clausula_tope, "documento": tv.documento, "adenda": tv.adenda,
                "tarde_segun_reporte_transportista": tarde_rep, "factor_ipc": round(f_ipc, 6)}

    # ------------------------------------------------------------------ ERP
    def erp(self) -> None:
        """Contabilidad: registra las facturas cuando LLEGAN (no en el mes del servicio) y provisiona a fin de mes."""
        for f in self.ds.facturas:
            rec = f["emision"] + timedelta(days=random.Random(f["factura_id"]).randint(2, 9))
            self.ds.erp.append({"asiento_id": f"AS-{_id(f['factura_id'])[:10]}", "fecha_contable": rec,
                                "cuenta": "5.1.02 Fletes tercerizados", "transportista_cuit": f["cuit"],
                                "comprobante": f["numero"], "debe": f["neto"], "haber": 0.0, "tipo": "factura"})
        por_mes = defaultdict(float)
        for f in self.ds.facturas:
            por_mes[f["mes_servicio"]] += f["neto"]
        prev = None
        for m in sorted(por_mes):
            if prev:
                est = round(por_mes[prev] * 1.02, 2)
                y, mm = map(int, m.split("-"))
                fin = date(y + (mm == 12), 1 if mm == 12 else mm + 1, 1) - timedelta(days=1)
                self.ds.erp.append({"asiento_id": f"PR-{m}", "fecha_contable": fin, "cuenta": "5.1.02 Fletes tercerizados",
                                    "transportista_cuit": None, "comprobante": f"PROVISION {m}", "debe": est, "haber": 0.0,
                                    "tipo": "provision"})
                self.ds.erp.append({"asiento_id": f"PR-{m}-R", "fecha_contable": fin + timedelta(days=1),
                                    "cuenta": "5.1.02 Fletes tercerizados", "transportista_cuit": None,
                                    "comprobante": f"REVERSION PROVISION {m}", "debe": 0.0, "haber": est, "tipo": "reversion"})
            prev = m


def simular(esc: Escenario, escala: float = C.ESCALA, hasta: date = C.HASTA, desde: date = C.DESDE) -> Dataset:
    return Empresa(esc, escala=escala, hasta=hasta, desde=desde).correr()
