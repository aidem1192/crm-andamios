from app.database import SessionLocal, Gasto

db = SessionLocal()
rows = db.query(Gasto).filter(Gasto.concepto.ilike('%aguinaldo%')).all()
print(f"=== {len(rows)} gastos con 'aguinaldo' en el concepto ===")
for g in rows:
    print(f"id={g.id} fecha={g.fecha} concepto='{g.concepto}' monto={g.monto} categoria={g.categoria} "
          f"grupo_id={g.grupo_id} a_quien_se_le_pago='{g.a_quien_se_le_pago}' created_at={g.created_at}")
# ping 1797372321
