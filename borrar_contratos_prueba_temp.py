from app.database import SessionLocal, Contrato, EventoAgenda

db = SessionLocal()
folios = ["ADN-00001", "ADN-00002"]
for folio in folios:
    c = db.query(Contrato).filter(Contrato.folio == folio).first()
    if not c:
        print(f"{folio}: no encontrado")
        continue
    eventos = db.query(EventoAgenda).filter(EventoAgenda.contrato_id == c.id).all()
    for e in eventos:
        print(f"{folio}: borrando evento de agenda ligado id={e.id}")
        db.delete(e)
    print(f"{folio}: borrando contrato id={c.id} cliente_id={c.cliente_id} ({len(c.lineas)} lineas, {len(c.pagos)} pagos, {len(c.notas_remision)} notas)")
    db.delete(c)
db.commit()
print("=== OK: contratos de prueba eliminados ===")
db.close()
# trigger rebuild con startCommand temporal
