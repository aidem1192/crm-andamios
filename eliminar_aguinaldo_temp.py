from app.database import SessionLocal, Gasto

db = SessionLocal()
g = db.query(Gasto).filter(Gasto.id == 7).first()
if not g:
    print("=== No se encontro el gasto id=7, no se borro nada ===")
else:
    print(f"ANTES: id={g.id} fecha={g.fecha} concepto='{g.concepto}' monto={g.monto} "
          f"a_quien_se_le_pago='{g.a_quien_se_le_pago}'")
    db.delete(g)
    db.commit()
    print(f"=== Gasto id=7 'AGUINALDOS' ($7755.42) eliminado correctamente ===")
# ping 1797372413
