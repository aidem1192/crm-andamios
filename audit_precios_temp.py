from app.database import SessionLocal, Material

db = SessionLocal()
materiales = db.query(Material).filter(Material.activo == True).order_by(Material.id).all()
print(f"=== INICIO === total_activos={len(materiales)}")
for m in materiales:
    print(f"id={m.id} nombre={m.nombre!r} tipo={m.tipo} stock={m.stock} precio_venta={m.precio_venta} precio_renta_dia={m.precio_renta_dia}")
print("=== FIN ===")
db.close()
# trigger rebuild con startCommand temporal
