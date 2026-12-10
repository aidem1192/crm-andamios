from app.database import SessionLocal, Contrato, NotaRemision, LineaNotaRemision


def siguiente_folio(db):
    count = db.query(NotaRemision).count() + 1
    return f"NR-{count:05d}"


db = SessionLocal()
contratos = db.query(Contrato).filter(Contrato.estado == "activo").order_by(Contrato.id).all()
creadas = 0
for c in contratos:
    ya_tiene = db.query(NotaRemision).filter(NotaRemision.contrato_id == c.id).first()
    if ya_tiene:
        continue
    if not c.lineas:
        continue

    folio = siguiente_folio(db)
    nota = NotaRemision(
        folio=folio,
        contrato_id=c.id,
        tipo="entrega",
        fecha=c.fecha_inicio,
        hora=None,
        lugar_obra=c.lugar_obra,
        entregado_por=None,
        recibido_por=None,
        observaciones="Nota generada automáticamente para contrato migrado del sistema anterior.",
    )
    db.add(nota)
    db.flush()
    for l in c.lineas:
        db.add(LineaNotaRemision(
            nota_id=nota.id,
            material_id=l.material_id,
            cantidad=l.cantidad,
            estado_material="bueno",
        ))
    creadas += 1
    print(f"{c.folio}: nota {folio} creada con {len(c.lineas)} lineas, fecha={c.fecha_inicio}")

db.commit()
print(f"=== {creadas} notas de salida creadas ===")
db.close()
# trigger rebuild con startCommand temporal
