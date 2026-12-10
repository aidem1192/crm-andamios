from app.database import SessionLocal, Cliente

db = SessionLocal()
c = db.query(Cliente).filter(Cliente.id == 2212).first()
if c:
    print(f"antes: {c.nombre!r}")
    c.nombre = "SERGIO ANTONIO REYES TARANGO"
    db.commit()
    print(f"despues: {c.nombre!r}")
else:
    print("id=2212 no encontrado")
db.close()
# trigger rebuild con startCommand temporal
