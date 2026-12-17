"""Script temporal (solo lectura): cuenta cuantas cotizaciones existentes
tendrian su total/iva distintos si se recalculan con la regla correcta
(precio neto, IVA no se suma aparte), para decidir si vale la pena
corregirlas historicamente."""
from app.database import SessionLocal, Cotizacion  # run

IVA_PCT = 0.16

db = SessionLocal()
try:
    rows = db.query(Cotizacion).all()
    print(f"Total de cotizaciones: {len(rows)}")
    afectadas = 0
    for c in rows:
        base = (c.subtotal or 0) - (c.descuento_monto or 0)
        total_correcto = round(base, 2)
        if c.incluye_iva and abs((c.total or 0) - total_correcto) >= 0.01:
            afectadas += 1
            print(f"id={c.id} folio={c.folio} estado={c.estado} total_actual={c.total} total_correcto={total_correcto}")
    print(f"=== Cotizaciones afectadas: {afectadas} de {len(rows)} ===")
finally:
    db.close()
