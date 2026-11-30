import importlib
import sys

MODS = {"1": "inc01_gps_offline", "2": "inc02_columnas_renombradas", "3": "inc03_factura_duplicada",
        "4": "inc04_wms_horario_chile", "5": "inc05_clausula_derogada", "6": "inc06_monto_x10",
        "7": "inc07_reintento_doble", "8": "inc08_transportista_nuevo"}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in MODS:
        raise SystemExit("uso: python -m simulador.caos <1-8>\n" + "\n".join(f"  {k} {v}" for k, v in MODS.items()))
    importlib.import_module(f"simulador.caos.{MODS[sys.argv[1]]}").main()
