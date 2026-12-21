"""Script temporal (un solo uso): segunda pasada de la lista de precios 2027.
Corrige los materiales que quedaron fuera de la primera aplicacion (21-dic)
porque el PDF trae un solo precio generico para "ANDAMIO DE PASILLO",
"ANDAMIO DE SERVICIO", "ANDAMIO DE ESCALERA SIN ESCALERA" y los
"MEDIO ANDAMIO ...", pero el catalogo los tiene divididos en variantes por
tubo T-35/T-38/T-43/T-45/T-48 -- confirmado con el usuario que es el mismo
producto, igual que las crucetas por color (que ya habian quedado bien en
la primera pasada). Tambien confirmado que BASE PLANA 1 METRO / BASE
REGULABLE U 1 METRO son el mismo producto que BASES REGULABLES PLANAS/U.
"""
from app.database import SessionLocal, Material  # run

# id: (precio_venta_nuevo, precio_renta_dia_nuevo)
PRECIOS_2027_PARTE2 = {
    55: (7964.00, 47.00),     # ANDAMIO DE ESCALERA S/E
    58: (6063.00, 35.00),     # ANDAMIO DE PASILLO T 43
    57: (6063.00, 35.00),     # ANDAMIO DE PASILLO T 45
    10: (6063.00, 35.00),     # ANDAMIO PASILLO T48
    61: (6463.00, 35.00),     # ANDAMIO DE SERVICIO T 43
    60: (6463.00, 35.00),     # ANDAMIO DE SERVICIO T 45
    59: (6463.00, 35.00),     # ANDAMIO DE SERVICIO T 48
    45: (4182.00, 29.00),     # MEDIO ANDAMIO PASILLO  T 35
    46: (4182.00, 29.00),     # MEDIO ANDAMIO PASILLO T 38
    47: (4182.00, 29.00),     # MEDIO ANDAMIO DE SERVICIO T 35
    48: (4182.00, 29.00),     # MEDIO ANDAMIO DE SERVICIO T 38
    52: (4607.91, 38.00),     # MEDIO ANDAMIO DE ESCALERA T 35
    53: (4607.91, 38.00),     # MEDIO ANDAMIO DE ESCALERA T 38
    51: (7082.00, 35.00),     # MEDIO ANDAMIO AMPLIO T 35
    49: (7082.00, 35.00),     # MEDIO ANDAMIO AMPLIO T 38
    122: (1150.00, 10.00),    # BASE PLANA 1 METRO (= BASES REGULABLES PLANAS)
    123: (1188.00, 10.00),    # BASE REGULABLE U 1 METRO (= BASES REGULABLES U)
}

db = SessionLocal()
try:
    faltantes = []
    cambiados = 0
    for mid, (venta_nueva, renta_nueva) in PRECIOS_2027_PARTE2.items():
        m = db.query(Material).filter(Material.id == mid).first()
        if not m:
            faltantes.append(mid)
            continue
        antes = (m.nombre, m.precio_venta, m.precio_renta_dia)
        m.precio_venta = venta_nueva
        m.precio_renta_dia = renta_nueva
        print(f"id={mid} nombre={antes[0]!r} venta: {antes[1]} -> {m.precio_venta} "
              f"| renta_dia: {antes[2]} -> {m.precio_renta_dia}")
        cambiados += 1
    db.commit()
    print(f"=== Materiales actualizados: {cambiados} de {len(PRECIOS_2027_PARTE2)} ===")
    if faltantes:
        print(f"=== ADVERTENCIA: ids no encontrados en la base: {faltantes} ===")
finally:
    db.close()
