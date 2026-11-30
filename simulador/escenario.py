"""Escenario sellado: qué le pasó "por dentro" a Rutas del Sur en 2026.

Modo ``ciego``: se sortean en secreto entre 2 y 4 causas del catálogo (cuáles, desde cuándo, con qué fuerza y a qué
transportista o ciudad afectan). Se publica SOLO el hash SHA-256 (docs/casos/escenario_sellado.json); el detalle queda
en data/escenario_secreto.json (fuera del repo). El análisis se hace a ciegas, se commitea, y recién ahí:

    python -m simulador.escenario revelar

La lluvia NO se sortea: es la real de Open-Meteo y siempre está. El crecimiento del volumen tampoco (≈2 %/mes).
Modo ``historia``: escenario fijo y documentado, para tests e incidentes.
"""

from __future__ import annotations

import hashlib
import json
import random
import secrets
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRETO = ROOT / "data" / "escenario_secreto.json"
SELLO = ROOT / "docs" / "casos" / "escenario_sellado.json"
REVELADO = ROOT / "docs" / "casos" / "escenario_revelado.json"

CATALOGO = {
    "sobrefacturacion": "Un transportista factura re-entregas que no hizo (líneas fantasma en el anexo de la factura)",
    "promesa_48h_cordoba": "Comercial baja la promesa de entrega en Córdoba de 72 h a 48 h",
    "despacho_tarde_rosario": "El depósito de Rosario pierde el turno noche por falta de personal y despacha tarde",
    "reemplazo_choferes": "Un transportista reemplaza choferes: más 'no estaba en el domicilio' falsos (sin visita)",
    "mezcla_zonas": "Crecen las ventas en zonas periféricas (tarifa C): sube el costo por mezcla, no por precio",
    "ajuste_gasoil_mal": "Un transportista aplica el componente combustible del ajuste con el IPC en vez del gasoil",
}
# quién puede ser afectado por cada causa
CON_POLINOMICA = ["TN", "RS", "EP", "FC", "ED"]
TODOS = ["TN", "LA", "RS", "EP", "CL", "FC", "ED", "MY"]


@dataclass
class Evento:
    tipo: str
    desde: str
    params: dict = field(default_factory=dict)

    def activo(self, d: date) -> bool:
        return d >= date.fromisoformat(self.desde)


@dataclass
class Escenario:
    modo: str
    semilla: int
    eventos: list[Evento]
    sal: str = ""
    creado: str = ""

    def activo(self, tipo: str, d: date) -> Evento | None:
        e = next((e for e in self.eventos if e.tipo == tipo), None)
        return e if e and e.activo(d) else None

    def canonical(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, ensure_ascii=False)

    def sello(self) -> str:
        return hashlib.sha256(self.canonical().encode()).hexdigest()


def historia() -> Escenario:
    return Escenario("historia", 7, [
        Evento("sobrefacturacion", "2026-06-01", {"transportista": "ED", "tasa": 0.06}),
        Evento("despacho_tarde_rosario", "2026-08-01", {"demora_extra_h": 6, "prob_atraso": 0.35}),
        Evento("ajuste_gasoil_mal", "2026-05-01", {"transportista": "FC"}),
    ])


def _mes(rng: random.Random) -> str:
    return date(2026, rng.randint(4, 9), 1).isoformat()


def sortear(semilla: int | None = None) -> Escenario:
    semilla = semilla if semilla is not None else secrets.randbits(48)
    rng = random.Random(semilla)
    tipos = rng.sample(sorted(CATALOGO), rng.randint(2, 4))
    usados: set[str] = set()
    eventos = []
    for t in tipos:
        def tr(pool: list[str]) -> str:
            libres = [x for x in pool if x not in usados] or pool
            x = rng.choice(libres)
            usados.add(x)
            return x
        if t == "sobrefacturacion":
            p = {"transportista": tr(TODOS), "tasa": round(rng.uniform(0.03, 0.10), 3)}
        elif t == "promesa_48h_cordoba":
            p = {"promesa_h": 48}
        elif t == "despacho_tarde_rosario":
            p = {"demora_extra_h": rng.choice([4, 6, 8]), "prob_atraso": round(rng.uniform(0.25, 0.5), 2)}
        elif t == "reemplazo_choferes":
            p = {"transportista": tr(TODOS), "tasa_ausente_falso": round(rng.uniform(0.04, 0.10), 3)}
        elif t == "mezcla_zonas":
            p = {"mult_zona_c": round(rng.uniform(1.6, 2.4), 2)}
        else:
            p = {"transportista": tr(CON_POLINOMICA)}
        eventos.append(Evento(t, _mes(rng), p))
    eventos.sort(key=lambda e: e.desde)
    return Escenario("ciego", semilla, eventos, sal=secrets.token_hex(16), creado=datetime.now(UTC).isoformat())


def sellar(esc: Escenario) -> str:
    SECRETO.parent.mkdir(parents=True, exist_ok=True)
    SECRETO.write_text(json.dumps(asdict(esc), indent=2, ensure_ascii=False), encoding="utf-8")
    SELLO.parent.mkdir(parents=True, exist_ok=True)
    SELLO.write_text(json.dumps({
        "sha256": esc.sello(), "creado": esc.creado,
        "como_verificar": "python -m simulador.escenario revelar (recalcula el hash del escenario secreto)",
        "catalogo_de_causas_posibles": CATALOGO,
        "siempre_presentes_no_sorteadas": ["lluvia real (Open-Meteo)", "crecimiento del volumen ≈2 %/mes",
                                           "inflación real (IPC INDEC) en las tarifas"],
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    return esc.sello()


def _desde_dict(raw: dict) -> Escenario:
    return Escenario(raw["modo"], raw["semilla"], [Evento(**e) for e in raw["eventos"]], raw.get("sal", ""),
                     raw.get("creado", ""))


def cargar(modo: str = "auto") -> Escenario:
    """auto: revelado si existe; si no, el secreto; si no, historia."""
    if modo == "historia":
        return historia()
    if modo in ("auto", "revelado") and REVELADO.exists():
        esc = _desde_dict(json.loads(REVELADO.read_text(encoding="utf-8")))
        sello = json.loads(SELLO.read_text(encoding="utf-8"))["sha256"]
        if esc.sello() != sello:
            raise SystemExit("El escenario revelado no coincide con el sello publicado")
        return esc
    if modo in ("auto", "ciego") and SECRETO.exists():
        return _desde_dict(json.loads(SECRETO.read_text(encoding="utf-8")))
    if modo == "auto":
        return historia()
    raise SystemExit(f"No hay escenario '{modo}' (¿falta sortear? python -m simulador.escenario sortear)")


def revelar() -> Escenario:
    esc = _desde_dict(json.loads(SECRETO.read_text(encoding="utf-8")))
    sello = json.loads(SELLO.read_text(encoding="utf-8"))["sha256"]
    ok = esc.sello() == sello
    print(f"hash publicado: {sello}\nhash del secreto: {esc.sello()}\n{'✔ coincide' if ok else '✘ NO coincide'}")
    if not ok:
        raise SystemExit(1)
    REVELADO.write_text(json.dumps(asdict(esc), indent=2, ensure_ascii=False), encoding="utf-8")
    for e in esc.eventos:
        print(f"  {e.desde}  {e.tipo:24s} {e.params}")
    return esc


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "sortear":
        if SECRETO.exists() and "--forzar" not in sys.argv:
            raise SystemExit("Ya hay un escenario secreto (usar --forzar para reemplazarlo)")
        print("sello:", sellar(sortear()))
    elif cmd == "revelar":
        revelar()
    else:
        raise SystemExit("uso: python -m simulador.escenario sortear|revelar")
