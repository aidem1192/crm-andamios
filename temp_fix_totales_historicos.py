"""Script temporal (un solo uso): corrige contratos ya existentes cuyo
total_con_iva se guardo como la tarifa de UN SOLO DIA en vez del total del
periodo completo (tarifa_diaria_con_descuento * dias). No toca total_diario
ni total_diario_con_descuento (esos siguen siendo la tarifa por dia, correcta).
Es seguro: calcular_saldo() (el cobro real) nunca uso este campo, asi que no
cambia lo que ya se le cobro a nadie, solo corrige el total que se muestra/
imprime/reporta."""
from app.database import SessionLocal, Contrato  # run

IVA_PCT = 0.16

db = SessionLocal()
try:
    contratos = db.query(Contrato).all()
    cambiados = 0
    for c in contratos:
        dias = c.dias or 1
        tarifa = c.total_diario_con_descuento if c.total_diario_con_descuento is not None else (c.total_diario or 0)
        nuevo_total = round((tarifa or 0) * dias, 2)
        anterior = c.total_con_iva or 0
        if abs(nuevo_total - anterior) >= 0.01:
            print(f"id={c.id} folio={c.folio} dias={dias} tarifa_diaria={tarifa} "
                  f"antes={anterior} despues={nuevo_total}")
            c.total_con_iva = nuevo_total
            c.iva = round(nuevo_total - (nuevo_total / (1 + IVA_PCT)), 2)
            cambiados += 1
    db.commit()
    print(f"=== Contratos actualizados: {cambiados} de {len(contratos)} ===")
finally:
    db.close()
