from app.database import SessionLocal, Contrato
from app.services.saldo import calcular_saldo

db = SessionLocal()
contratos = db.query(Contrato).order_by(Contrato.id).all()
con_cargos = 0
for c in contratos:
    if not c.cargos_extra:
        continue
    con_cargos += 1
    total_cargos = sum(ce.monto for ce in c.cargos_extra)
    saldo = calcular_saldo(c)
    detalles = "; ".join(f"{ce.tipo}:{ce.concepto}=${ce.monto}" for ce in c.cargos_extra)
    print(
        f"{c.folio} (cliente_id={c.cliente_id}): cargos_extra=${total_cargos} [{detalles}] "
        f"| monto_devengado=${saldo['monto_devengado']} total_pagado=${saldo['total_pagado']} "
        f"saldo_pendiente=${saldo['saldo_pendiente']} estado_pago={c.estado_pago}"
    )

print(f"=== {con_cargos} contratos con cargos adicionales de {len(contratos)} totales ===")
db.close()
# trigger rebuild con startCommand temporal
