from app.database import SessionLocal, Material

db = SessionLocal()
materiales = db.query(Material).order_by(Material.nombre).all()
print("=== TODOS LOS MATERIALES EN PRODUCCION ===")
for m in materiales:
    print(f"id={m.id} nombre={m.nombre!r} tipo={m.tipo} stock={m.stock} "
          f"precio_venta={m.precio_venta} precio_renta_dia={m.precio_renta_dia} activo={m.activo}")
print("=== FIN ===", "total=", len(materiales))
db.close()
