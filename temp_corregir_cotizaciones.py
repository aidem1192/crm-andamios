"""Script temporal (un solo uso): corrige cotizaciones existentes cuyo
total sumaba el IVA aparte del precio neto. No toca subtotal ni
descuento_monto (correctos); solo total e iva."""
from app.database import SessionLocal, Cotizacion  # run

IVA_PCT = 0.16

db = SessionLocal()
try:
    rows = db.query(Cotizacion).all()
    cambiadas = 0
    for c in rows:
        base = (c.subtotal or 0) - (c.descuento_monto or 0)
        total_correcto = round(base, 2)
        iva_correcto = round(total_correcto - (total_correcto / (1 + IVA_PCT)), 2) if c.incluye_iva else 0.0
        if abs((c.total or 0) - total_correcto) >= 0.01:
            print(f"id={c.id} folio={c.folio} antes_total={c.total} antes_iva={c.iva} "
                  f"despues_total={total_correcto} despues_iva={iva_correcto}")
            c.total = total_correcto
            c.iva = iva_correcto
            cambiadas += 1
    db.commit()
    print(f"=== Cotizaciones actualizadas: {cambiadas} de {len(rows)} ===")
finally:
    db.close()
