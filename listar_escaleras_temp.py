from app.database import SessionLocal, Material

db = SessionLocal()
materiales = db.query(Material).filter(Material.nombre.ilike("%escalera%")).order_by(Material.nombre).all()
print("=== MATERIALES CON 'escalera' EN PRODUCCION ===")
for m in materiales:
    print(f"id={m.id} nombre={m.nombre!r} tipo={m.tipo} stock={m.stock} "
          f"precio_venta={m.precio_venta} precio_renta_dia={m.precio_renta_dia} activo={m.activo}")
print("=== FIN ===")
db.close()
# trigger rebuild con startCommand temporal
