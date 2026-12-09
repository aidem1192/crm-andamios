"""
Script temporal: corrige el desastre de duplicados causado por la carga de
precios del 9-dic (los nombres del catalogo real no coincidian con los de
la lista oficial, asi que se crearon renglones nuevos en vez de actualizar
los existentes). Tambien revierte los precios al valor vigente HOY (la
nueva lista 2027 aplica hasta el 21-dic).

Para cada "fusion": el id CANONICO (el que ya existia, el que pueden tener
referenciado contratos viejos) se queda, recibe el stock contado y el precio
vigente de hoy; el id DUPLICADO (el que yo cree) se desactiva (activo=False),
nunca se borra.

Para los casos AMBIGUOS (una version "generica" que yo cree vs variantes por
color T35/T38/etc. que ya existian): solo desactivo mi duplicado, no toco
las variantes existentes.
"""
from app.database import SessionLocal, Material

db = SessionLocal()


def get(id_):
    m = db.query(Material).filter(Material.id == id_).first()
    if not m:
        print(f"  !! id={id_} no encontrado, se omite")
    return m


# canonical_id: (dup_id_or_None, venta_vigente_o_None_para_no_tocar, renta_vigente)
FUSIONES = {
    56: (None, 17639.0, 67.0),
    35: (None, 6953.47, 27.0),
    50: (None, 7082.0, 27.0),
    14: (None, 1970.0, 17.0),
    18: (None, 1261.0, 11.0),
    17: (None, 1261.0, 11.0),
    29: (None, 940.47, 8.0),
    12: (None, 140.07, 8.0),
    54: (None, 552.0, 8.0),
    65: (None, 7082.0, 37.0),
    72: (None, 830.0, 8.0),
    31: (None, 6650.0, 50.0),
    16: (None, 1471.0, 16.0),
    44: (69, 1188.0, 8.0),
    43: (70, 1150.0, 8.0),
    42: (71, 1050.0, 6.0),
    41: (73, 830.0, 8.0),
    40: (74, 830.0, 8.0),
    39: (75, 830.0, 8.0),
    38: (76, 830.0, 8.0),
    37: (77, 830.0, 8.0),
    36: (78, 830.0, 8.0),
    34: (79, 5338.0, 130.0),
    33: (80, 12322.0, 180.0),
    32: (82, 3300.0, 130.0),
    30: (83, 1200.0, 25.0),
    28: (84, 70.0, 4.0),
    27: (85, 2001.0, 17.0),
    26: (86, 2201.0, 17.0),
    25: (87, 2802.0, 17.0),
    24: (88, 3441.0, 17.0),
    23: (89, 3661.83, 19.0),
    22: (90, 2711.5, 19.0),
    21: (91, None, 20.0),
    20: (92, 2201.5, 13.0),
    19: (93, 2201.5, 13.0),
    15: (94, 1571.0, 16.0),
    13: (95, 1360.68, 8.0),
    11: (96, 2676.76, 11.0),
    1: (97, None, 14.0),
    4: (98, 1653.83, 13.0),
    6: (99, 2480.73, 12.0),
    2: (100, 2101.05, 8.0),
    5: (101, 1500.75, 8.0),
    8: (102, 2701.35, 8.0),
    7: (103, 3301.65, 8.0),
    3: (104, 3901.95, 8.0),
}

SOLO_DESACTIVAR = [62, 63, 64, 66, 67, 68]  # genericos ambiguos (mios) vs variantes por color ya existentes

print("=== FUSIONES ===")
for canonico_id, (dup_id, venta, renta) in FUSIONES.items():
    canonico = get(canonico_id)
    if not canonico:
        continue
    stock_antes = canonico.stock
    if venta is not None:
        canonico.precio_venta = venta
    canonico.precio_renta_dia = renta
    if dup_id:
        dup = get(dup_id)
        if dup:
            canonico.stock = (canonico.stock or 0) + (dup.stock or 0)
            dup.activo = False
            print(f"canonico id={canonico_id} {canonico.nombre!r}: stock {stock_antes}->{canonico.stock}, "
                  f"venta={canonico.precio_venta} renta={canonico.precio_renta_dia} | "
                  f"desactivado dup id={dup_id} {dup.nombre!r}")
            continue
    print(f"canonico id={canonico_id} {canonico.nombre!r}: venta={canonico.precio_venta} renta={canonico.precio_renta_dia} (sin duplicado)")

print("\n=== SOLO DESACTIVAR (genericos ambiguos) ===")
for dup_id in SOLO_DESACTIVAR:
    dup = get(dup_id)
    if dup:
        dup.activo = False
        print(f"desactivado id={dup_id} {dup.nombre!r} (stock={dup.stock})")

db.commit()
print("\n=== OK: cambios guardados ===")
db.close()
# trigger rebuild con startCommand temporal
