"""Script temporal (un solo uso): aplica la lista de precios NUEVA (2027) al
catalogo de materiales. Actualiza SOLO precio_venta y precio_renta_dia de los
ids canonicos listados abajo -- no toca stock, no toca ningun otro material,
no toca las variantes por color T-35/T-38/T-43/T-45/T-48 (son productos
distintos por tamano/color, confirmado con el usuario).

Confirmado contra PRECIOS2027.pdf el 9-dic-2026 (auditoria linea por linea).
id=81 (ESCALERA DE EXTENSION DE 4 A 8 MTS) es producto distinto de id=33
(escalera 6 a 12), con precio nuevo identico: venta=12322.00, renta=209.00.
id=1 (RODAPIE) ya tenia precio_venta=1100 antes de la importacion original;
la lista oficial no trae venta para rodapie, asi que NO se toca ese campo,
solo se actualiza precio_renta_dia.
"""
from app.database import SessionLocal, Material  # run

# id: (precio_venta_nuevo o None para no tocarlo, precio_renta_dia_nuevo)
PRECIOS_2027 = {
    56: (17639.00, 87.00),
    35: (6953.47, 41.00),
    50: (7082.00, 35.00),
    14: (1970.00, 24.00),
    18: (1261.00, 16.00),
    17: (1261.00, 16.00),
    29: (940.47, 10.00),
    12: (140.07, 10.00),
    54: (552.00, 10.00),
    65: (7082.00, 47.00),
    72: (830.00, 12.00),
    31: (6650.00, 58.00),
    16: (1471.00, 24.00),
    44: (1188.00, 10.00),
    43: (1150.00, 10.00),
    42: (1050.00, 10.00),
    41: (830.00, 12.00),
    40: (830.00, 12.00),
    39: (830.00, 12.00),
    38: (830.00, 12.00),
    37: (830.00, 12.00),
    36: (830.00, 12.00),
    34: (5338.00, 151.00),
    33: (12322.00, 209.00),
    32: (3300.00, 151.00),
    30: (1200.00, 29.00),
    28: (170.00, 4.00),
    27: (2001.00, 20.00),
    26: (2201.00, 20.00),
    25: (2802.00, 20.00),
    24: (3441.00, 20.00),
    23: (3661.83, 20.00),
    22: (2711.50, 21.00),
    21: (3151.17, 29.00),
    20: (2201.50, 18.00),
    19: (2201.50, 18.00),
    15: (1571.00, 24.00),
    13: (1360.68, 10.00),
    11: (2676.76, 18.00),
    1: (None, 18.00),   # RODAPIE: no tocar precio_venta
    4: (1653.83, 18.00),
    6: (2480.73, 17.00),
    2: (2101.05, 12.00),
    5: (1500.75, 12.00),
    8: (2701.35, 12.00),
    7: (3301.65, 14.00),
    3: (3901.95, 14.00),
    81: (12322.00, 209.00),
}

db = SessionLocal()
try:
    faltantes = []
    cambiados = 0
    for mid, (venta_nueva, renta_nueva) in PRECIOS_2027.items():
        m = db.query(Material).filter(Material.id == mid).first()
        if not m:
            faltantes.append(mid)
            continue
        antes = (m.nombre, m.precio_venta, m.precio_renta_dia)
        if venta_nueva is not None:
            m.precio_venta = venta_nueva
        m.precio_renta_dia = renta_nueva
        print(f"id={mid} nombre={antes[0]!r} venta: {antes[1]} -> {m.precio_venta} "
              f"| renta_dia: {antes[2]} -> {m.precio_renta_dia}")
        cambiados += 1
    db.commit()
    print(f"=== Materiales actualizados: {cambiados} de {len(PRECIOS_2027)} ===")
    if faltantes:
        print(f"=== ADVERTENCIA: ids no encontrados en la base: {faltantes} ===")
finally:
    db.close()
