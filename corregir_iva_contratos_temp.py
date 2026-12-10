from app.database import SessionLocal, Contrato
from app.services.saldo import calcular_saldo, estado_pago_de

IVA_PCT = 0.16

db = SessionLocal()
contratos = db.query(Contrato).order_by(Contrato.id).all()
actualizados = 0
for c in contratos:
    base = c.total_diario_con_descuento if c.total_diario_con_descuento is not None else c.total_diario
    if base is None:
        continue
    nuevo_total_con_iva = round(base, 2)
    nuevo_iva = round(base - (base / (1 + IVA_PCT)), 2)
    cambio = False

    if round(c.total_con_iva or 0, 2) != nuevo_total_con_iva or round(c.iva or 0, 2) != nuevo_iva:
        print(f"{c.folio}: total_con_iva {c.total_con_iva} -> {nuevo_total_con_iva}, iva {c.iva} -> {nuevo_iva}")
        c.total_con_iva = nuevo_total_con_iva
        c.iva = nuevo_iva
        cambio = True

    saldo = calcular_saldo(c)
    nuevo_estado = estado_pago_de(saldo["saldo_pendiente"], saldo["total_pagado"])
    if c.estado_pago != nuevo_estado:
        print(f"{c.folio}: estado_pago {c.estado_pago} -> {nuevo_estado} (saldo_pendiente={saldo['saldo_pendiente']})")
        c.estado_pago = nuevo_estado
        cambio = True

    if cambio:
        actualizados += 1

db.commit()
print(f"=== {actualizados} contratos actualizados de {len(contratos)} totales ===")
db.close()
# trigger rebuild con startCommand temporal
