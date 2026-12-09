from app.database import SessionLocal, Material

db = SessionLocal()
m = db.query(Material).filter(Material.id == 81).first()
if m:
    print(f"antes: {m.nombre!r} venta={m.precio_venta} renta={m.precio_renta_dia}")
    m.precio_renta_dia = 130.0
    db.commit()
    print(f"despues: {m.nombre!r} venta={m.precio_venta} renta={m.precio_renta_dia}")
else:
    print("id=81 no encontrado")
db.close()
# trigger rebuild con startCommand temporal
