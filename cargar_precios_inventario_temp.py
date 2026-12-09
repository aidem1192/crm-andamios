"""
Script temporal: actualiza precios (lista oficial 2027) y carga el inventario
de bodegas (1604, 1602, 1414, 1410). Hace UPSERT por nombre (no duplica si ya
existe); si no hay dato de inventario para un producto, no toca su stock actual.
"""
# trigger rebuild con startCommand temporal
from app.database import SessionLocal, Material, LineaKit

db = SessionLocal()

# (nombre, precio_venta, precio_renta_dia, stock_total_o_None)
PRODUCTOS = [
    ("ANDAMIO DE PASILLO", 6063.00, 35.00, None),
    ("ANDAMIO DE SERVICIO", 6463.00, 35.00, None),
    ("ANDAMIO DE ESCALERA SIN ESCALERA", 7964.00, 47.00, None),
    ("ANDAMIO DE ESCALERA", 17639.00, 87.00, None),
    ("ANDAMIO AMPLIO", 7082.00, 47.00, None),
    ("MEDIO ANDAMIO DE PASILLO", 4182.00, 29.00, None),
    ("MEDIO ANDAMIO DE SERVICIO", 4182.00, 29.00, None),
    ("MEDIO ANDAMIO DE ESCALERA", 4607.91, 38.00, None),
    ("MEDIO ANDAMIO AMPLIO", 7082.00, 35.00, None),
    ("BARANDAL SIMPLE", 552.00, 10.00, 208),
    ("BASES REGULABLES U", 1188.00, 10.00, 329),
    ("BASES REGULABLES PLANAS", 1150.00, 10.00, 110),
    ("BASES SIMPLES", 1050.00, 10.00, None),
    ("CRUCETA ROJA T-33", 830.00, 12.00, 1706),
    ("CRUCETA NEGRA T-35", 830.00, 12.00, 206),
    ("CRUCETA BLANCA T-38", 830.00, 12.00, 138),
    ("CRUCETA ROSA T-43", 830.00, 12.00, 594),
    ("CRUCETA AZUL T-45", 830.00, 12.00, 307),
    ("CRUCETA VERDE T-47", 830.00, 12.00, 144),
    ("CRUCETA NARANJA T-48", 830.00, 12.00, 23),
    ("ESCALERA DE ANDAMIO", 6953.47, 41.00, 97),
    ("ESCALERA DE 3 A 6 MTS", 5338.00, 151.00, None),
    ("ESCALERA DE 6 A 12 MTS", 12322.00, 209.00, None),
    ("ESCALERA DE EXTENSIÓN DE 4 A 8 MTS", 12322.00, 209.00, None),
    ("ESCALERA DE TIJERA DE 2.30 MTS", 3300.00, 151.00, 11),
    ("ESQUINERO DE FORMAS MENONITAS", 1200.00, 29.00, None),
    ("JUNTAS ORTOGONALES", 940.47, 10.00, None),
    ("GANCHO DE PUNTAL", 170.00, 4.00, 156),
    ("MARCO DE CIMBRA 1.00 MTS", 2001.00, 20.00, None),
    ("MARCO DE CIMBRA 1.20 MTS", 2201.00, 20.00, 66),
    ("MARCO DE CIMBRA 1.50 MTS", 2802.00, 20.00, 114),
    ("MARCO DE CIMBRA 1.80 MTS", 3441.00, 20.00, 25),
    ("MARCO DE CIMBRA 2.00 MTS", 3661.83, 20.00, 336),
    ("MARCO AMPLIO", 2711.50, 21.00, 166),
    ("MARCO DE ESCALERA", 3151.17, 29.00, 171),
    ("MARCO DE PASILLO", 2201.50, 18.00, 625),
    ("MARCO DE SERVICIO", 2201.50, 18.00, 1054),
    ("MEDIO MARCO DE SERVICIO", 1261.00, 16.00, 82),
    ("MEDIO MARCO DE PASILLO", 1261.00, 16.00, 58),
    ("MEDIO MARCO AMPLIO", 1471.00, 24.00, 30),
    ("MEDIO MARCO DE ESCALERA", 1571.00, 24.00, 26),
    ("MARCO ARCO DE SERVICIO", 1970.00, 24.00, 21),
    ("PASAMANOS DE ANDAMIO DE ESCALERA", 1360.68, 10.00, None),
    ("PINES", 140.07, 10.00, 1104),
    ("PUNTAL METÁLICOS", 2676.76, 18.00, 921),
    ("RODAPIÉ", None, 18.00, None),
    ("RUEDA DE HULE", 1653.83, 18.00, 122),
    ("TABLÓN METÁLICO", 2480.73, 17.00, 717),
    ("VIGA METÁLICA DE 1.50 MTS", 2101.05, 12.00, 26),
    ("VIGA METÁLICA DE 1.00 MTS", 1500.75, 12.00, 4),
    ("VIGA METÁLICA DE 2.00 MTS", 2701.35, 12.00, 99),
    ("VIGA METÁLICA DE 2.5 MTS", 3301.65, 14.00, 20),
    ("VIGA METÁLICA DE 3.00 MTS", 3901.95, 14.00, 124),
    # Pendiente de validar físicamente (bodega 1602); mismo precio que Cruceta roja T-33
    ("CRUCETA ROJA PEQUEÑA (bodega 1602, validar)", 830.00, 12.00, 222),
    # Hardware sin precio oficial — precio $0 temporal, stock real confirmado
    ("L DE ROSCA 38 CM", 0.0, 0.0, 56),
    ("L DE ROSCA 43 CM", 0.0, 0.0, 51),
    ("L DE ROSCA 33 CM", 0.0, 0.0, 111),
    ("L DE ROSCA 27 CM", 0.0, 0.0, 132),
    ("L DE 10 CM", 0.0, 0.0, 228),
    ("SEPARADOR 34.5 CM", 0.0, 0.0, 58),
    ("SEPARADOR 29.5 CM", 0.0, 0.0, 154),
    ("SEPARADOR 24.5 CM", 0.0, 0.0, 166),
    ("ABRAZADERA TIPO OMEGA", 0.0, 0.0, 91),
    ("ABRAZADERA PARA ANDAMIO", 0.0, 0.0, 210),
    ("SEGURO PARA ANDAMIO", 0.0, 0.0, 620),
    ("BISAGRAS", 0.0, 0.0, 358),
    ("TORNILLO (bodega 1602, sin identificar)", 0.0, 0.0, 70),
]

# Componentes del kit "PAR DE FORMAS MENONITAS": piezas sin precio propio
# (no se rentan/venden sueltas, solo existen para calcular disponibilidad del kit)
PIEZAS_KIT_MENONITA = [
    ("FORMA MENONITA (pieza)", 78),
    ("TORNILLO (forma menonita)", 117),
    ("SEPARADOR (forma menonita)", 117),
]


def upsert(nombre, precio_venta, precio_renta_dia, stock, tipo="pieza", descripcion=None):
    m = db.query(Material).filter(Material.nombre.ilike(nombre)).first()
    if m:
        m.precio_venta = precio_venta
        m.precio_renta_dia = precio_renta_dia
        if stock is not None and tipo == "pieza":
            m.stock = stock
        accion = "actualizado"
    else:
        m = Material(
            nombre=nombre, tipo=tipo, estado="bueno", ubicacion="bodega",
            precio_venta=precio_venta, precio_renta_dia=precio_renta_dia,
            stock=(stock or 0) if tipo == "pieza" else 0,
            descripcion=descripcion,
        )
        db.add(m)
        db.flush()
        accion = "creado"
    print(f"{accion}: {nombre!r} venta={precio_venta} renta={precio_renta_dia} stock={m.stock if tipo=='pieza' else '-'}")
    return m


print("=== LISTA DE PRECIOS + INVENTARIO ===")
for nombre, venta, renta, stock in PRODUCTOS:
    upsert(nombre, venta, renta, stock)

print("\n=== PIEZAS DEL KIT 'PAR DE FORMAS MENONITAS' ===")
piezas_creadas = {}
for nombre, stock in PIEZAS_KIT_MENONITA:
    piezas_creadas[nombre] = upsert(nombre, 0.0, 0.0, stock)

print("\n=== KIT 'PAR DE FORMAS MENONITAS' ===")
kit = db.query(Material).filter(Material.nombre.ilike("PAR DE FORMAS MENONITAS")).first()
if kit:
    kit.precio_venta = 6650.00
    kit.precio_renta_dia = 58.00
    kit.tipo = "kit_fijo"
    kit.stock = 0
    print(f"actualizado kit: {kit.nombre!r}")
else:
    kit = Material(
        nombre="PAR DE FORMAS MENONITAS", tipo="kit_fijo", estado="bueno", ubicacion="bodega",
        precio_venta=6650.00, precio_renta_dia=58.00, stock=0,
    )
    db.add(kit)
    db.flush()
    print(f"creado kit: {kit.nombre!r}")

db.query(LineaKit).filter(LineaKit.kit_id == kit.id).delete()
componentes = [
    (piezas_creadas["FORMA MENONITA (pieza)"], 2),
    (piezas_creadas["TORNILLO (forma menonita)"], 3),
    (piezas_creadas["SEPARADOR (forma menonita)"], 3),
]
for pieza, cantidad in componentes:
    db.add(LineaKit(kit_id=kit.id, pieza_id=pieza.id, cantidad=cantidad))
    print(f"  componente: {cantidad} x {pieza.nombre!r}")

db.commit()
print("\n=== OK: cambios guardados ===")
db.close()
