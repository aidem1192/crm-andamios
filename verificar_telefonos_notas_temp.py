from app.database import SessionLocal, NotaRemision

db = SessionLocal()
notas = db.query(NotaRemision).order_by(NotaRemision.id.desc()).limit(10).all()
print(f"=== {len(notas)} notas mas recientes ===")
for n in notas:
    c = n.contrato
    cliente = c.cliente if c else None
    tel = cliente.telefono if cliente else None
    print(f"Nota {n.folio} (id={n.id}, tipo={n.tipo}) -> contrato {c.folio if c else '?'} "
          f"-> cliente '{cliente.nombre if cliente else '?'}' -> telefono: {tel or '(SIN TELEFONO)'}")

total = db.query(NotaRemision).count()
print(f"\n=== total de notas en el sistema: {total} ===")
# ping 1797005348
