"""Script temporal: confirma que la migracion de conciliacion corrio bien
sobre los datos reales de produccion (metodos de pago, cuentas, config)."""
from app.database import SessionLocal, MetodoPago, CuentaFinanciera, ConfigEmpresa  # run

db = SessionLocal()
try:
    print("--- metodos de pago ---")
    for m in db.query(MetodoPago).order_by(MetodoPago.orden).all():
        print(f"id={m.id} nombre={m.nombre!r} activo={m.activo} cuenta={m.cuenta} tipo_tarjeta={m.tipo_tarjeta}")

    print("--- cuentas financieras ---")
    for c in db.query(CuentaFinanciera).all():
        print(f"tipo={c.tipo} nombre={c.nombre} saldo_inicial={c.saldo_inicial} fecha={c.fecha_saldo_inicial}")

    print("--- config empresa (comisiones) ---")
    cfg = db.query(ConfigEmpresa).filter(ConfigEmpresa.id == 1).first()
    if cfg:
        print(f"credito={cfg.comision_tarjeta_credito_pct} debito={cfg.comision_tarjeta_debito_pct}")
    else:
        print("sin fila config_empresa todavia (normal si nunca se guardo)")
finally:
    db.close()
