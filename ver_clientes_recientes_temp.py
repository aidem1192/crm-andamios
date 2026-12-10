from app.database import SessionLocal, Cliente

db = SessionLocal()
clientes = db.query(Cliente).order_by(Cliente.created_at.desc()).limit(8).all()
for c in clientes:
    print(f"id={c.id} nombre={c.nombre!r} telefono={c.telefono!r} domicilio={c.domicilio!r} created_at={c.created_at}")
db.close()
# trigger rebuild
