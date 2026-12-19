"""Cálculo de saldos de Banco y Caja para la conciliación de cuentas.

Regla de negocio: cada método de pago (MetodoPago.cuenta) indica si el
ingreso cae en 'banco' o en 'caja'. Si el método es tarjeta
(MetodoPago.tipo_tarjeta = 'credito'/'debito'), al monto cobrado se le resta
la comisión bancaria configurada en ConfigEmpresa, porque eso es lo que
realmente termina llegando al banco. Los gastos se clasifican igual, por su
campo de texto Gasto.metodo_pago (no tiene FK a MetodoPago).

saldo_registrado = saldo_inicial + ingresos_netos - egresos
"""
from datetime import date
from sqlalchemy.orm import Session
from app.database import CuentaFinanciera, MetodoPago, Pago, Gasto, ConfigEmpresa

GASTO_CUENTA_POR_METODO = {
    "efectivo": "caja",
    "transferencia": "banco",
    "tarjeta": "banco",
    "cheque": "banco",
}

FECHA_MINIMA = date(1900, 1, 1)


def obtener_tasas_comision(db: Session) -> tuple[float, float]:
    """Devuelve (tasa_credito, tasa_debito) como fracción (0.03 = 3%)."""
    cfg = db.query(ConfigEmpresa).filter(ConfigEmpresa.id == 1).first()
    credito = (cfg.comision_tarjeta_credito_pct or 0.0) / 100 if cfg else 0.0
    debito = (cfg.comision_tarjeta_debito_pct or 0.0) / 100 if cfg else 0.0
    return credito, debito


def _movimientos_cuenta(db: Session, tipo_cuenta: str, desde: date, hasta: date) -> dict:
    """Ingresos (netos de comisión) y egresos de una cuenta entre dos fechas,
    sin saldo inicial — el bloque común entre el saldo acumulado
    (calcular_saldo_cuenta) y el flujo de un periodo (calcular_flujo_periodo)."""
    tasa_credito, tasa_debito = obtener_tasas_comision(db)

    pagos = (
        db.query(Pago)
        .join(MetodoPago, Pago.metodo_pago_id == MetodoPago.id)
        .filter(
            MetodoPago.cuenta == tipo_cuenta,
            Pago.fecha >= desde,
            Pago.fecha <= hasta,
        )
        .order_by(Pago.fecha)
        .all()
    )
    total_ingresos = 0.0
    total_comisiones = 0.0
    detalle_ingresos = []
    for p in pagos:
        tasa = tasa_credito if p.metodo_pago.tipo_tarjeta == "credito" else (
            tasa_debito if p.metodo_pago.tipo_tarjeta == "debito" else 0.0
        )
        comision = round(p.monto * tasa, 2)
        total_ingresos += p.monto
        total_comisiones += comision
        detalle_ingresos.append({
            "id": p.id, "folio": p.folio, "fecha": str(p.fecha), "monto": p.monto,
            "metodo_pago": p.metodo_pago.nombre, "comision": comision,
            "neto": round(p.monto - comision, 2),
            "contrato_folio": p.contrato.folio if p.contrato else "",
            "cliente_nombre": p.contrato.cliente.nombre if p.contrato and p.contrato.cliente else "",
        })

    gastos = (
        db.query(Gasto)
        .filter(Gasto.fecha >= desde, Gasto.fecha <= hasta)
        .order_by(Gasto.fecha)
        .all()
    )
    detalle_egresos = []
    total_egresos = 0.0
    for g in gastos:
        if GASTO_CUENTA_POR_METODO.get(g.metodo_pago, "banco") != tipo_cuenta:
            continue
        total_egresos += g.monto
        detalle_egresos.append({
            "id": g.id, "fecha": str(g.fecha), "concepto": g.concepto,
            "monto": g.monto, "metodo_pago": g.metodo_pago,
        })

    return {
        "total_ingresos": round(total_ingresos, 2),
        "total_comisiones": round(total_comisiones, 2),
        "total_egresos": round(total_egresos, 2),
        "detalle_ingresos": detalle_ingresos,
        "detalle_egresos": detalle_egresos,
    }


def calcular_flujo_periodo(db: Session, tipo_cuenta: str, ini: date, fin: date) -> dict:
    """Lo que entra y lo que sale de una cuenta (banco/caja) dentro de un
    rango de fechas, SIN saldo inicial — para reportes de periodo (p.ej.
    'lo que queda esta semana en caja/banco'), a diferencia de
    calcular_saldo_cuenta que da el saldo acumulado desde que se capturó."""
    cuenta = db.query(CuentaFinanciera).filter(CuentaFinanciera.tipo == tipo_cuenta).first()
    mov = _movimientos_cuenta(db, tipo_cuenta, ini, fin)
    neto = round(mov["total_ingresos"] - mov["total_comisiones"] - mov["total_egresos"], 2)
    return {
        "cuenta": tipo_cuenta,
        "nombre": cuenta.nombre if cuenta else tipo_cuenta.capitalize(),
        "total_ingresos": mov["total_ingresos"],
        "total_comisiones": mov["total_comisiones"],
        "total_egresos": mov["total_egresos"],
        "neto": neto,
    }


def calcular_saldo_cuenta(db: Session, tipo_cuenta: str, hasta: date) -> dict:
    cuenta = db.query(CuentaFinanciera).filter(CuentaFinanciera.tipo == tipo_cuenta).first()
    saldo_inicial = (cuenta.saldo_inicial or 0.0) if cuenta else 0.0
    fecha_inicio = (cuenta.fecha_saldo_inicial if cuenta and cuenta.fecha_saldo_inicial else FECHA_MINIMA)

    mov = _movimientos_cuenta(db, tipo_cuenta, fecha_inicio, hasta)
    total_ingresos = mov["total_ingresos"]
    total_comisiones = mov["total_comisiones"]
    total_egresos = mov["total_egresos"]
    detalle_ingresos = mov["detalle_ingresos"]
    detalle_egresos = mov["detalle_egresos"]

    saldo_registrado = round(saldo_inicial + total_ingresos - total_comisiones - total_egresos, 2)

    return {
        "cuenta": tipo_cuenta,
        "nombre": cuenta.nombre if cuenta else tipo_cuenta.capitalize(),
        "saldo_inicial": round(saldo_inicial, 2),
        "fecha_saldo_inicial": str(cuenta.fecha_saldo_inicial) if cuenta and cuenta.fecha_saldo_inicial else None,
        "hasta": str(hasta),
        "total_ingresos": round(total_ingresos, 2),
        "total_comisiones": round(total_comisiones, 2),
        "total_egresos": round(total_egresos, 2),
        "saldo_registrado": saldo_registrado,
        "detalle_ingresos": detalle_ingresos,
        "detalle_egresos": detalle_egresos,
    }
