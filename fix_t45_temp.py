from app.database import SessionLocal, Material

db = SessionLocal()
m = db.query(Material).filter(Material.id == 60).first()
if m:
    print(f"antes: {m.nombre!r} venta={m.precio_venta} renta={m.precio_renta_dia}")
    m.precio_venta = 6463.0
    db.commit()
    print(f"despues: {m.nombre!r} venta={m.precio_venta} renta={m.precio_renta_dia}")
else:
    print("id=60 no encontrado")
db.close()
# trigger rebuild con startCommand temporal
