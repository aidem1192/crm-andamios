"""
Cálculo de saldo pendiente de un contrato.

Regla de negocio: el material cobra renta día con día SOLO mientras está
afuera. Cada línea de contrato (la original del contrato, o una agregada
después) tiene su propia fecha de salida, y dentro de ella el material puede
regresar completo o por partes, en fechas distintas — cada parte deja de
generar cobro desde el día en que regresa; lo que no ha regresado sigue
acumulando hasta hoy (o hasta la fecha de corte del contrato, si ya cerró).

Las reglas de las 5:00 PM (salida) y las 10:00 AM (entrada) — ver
app/services/devolucion.py — aplican a cada evento de salida/entrada, no solo
al contrato en su conjunto.

monto_devengado = (base acumulada día por día de cada lote de material)
                   − descuento del contrato + IVA + cargos extra
saldo_pendiente = monto_devengado − total pagado (hasta el corte)
"""
from datetime import date
from collections import defaultdict

from app.services.devolucion import fecha_entrada_efectiva

IVA_PCT = 0.16


def _lotes_por_material(contrato):
    """Agrupa las líneas del contrato por material, en orden de antigüedad
    (FIFO) — la línea original del contrato primero, luego cada adición en
    el orden en que se agregó."""
    lotes = defaultdict(list)
    lineas_ordenadas = sorted(
        contrato.lineas,
        key=lambda l: (l.fecha_salida or contrato.fecha_inicio, l.id),
    )
    for l in lineas_ordenadas:
        salida = l.fecha_salida or contrato.fecha_inicio
        lotes[l.material_id].append({
            "restante": l.cantidad,
            "salida": salida,
            "precio": l.precio_unitario,
        })
    return lotes


def _eventos_devolucion(contrato, hasta: date | None):
    """Lee las notas de remisión tipo 'devolucion' del contrato como una
    bitácora cronológica de (material_id, cantidad, fecha_efectiva)."""
    eventos = []
    for nota in contrato.notas_remision:
        if nota.tipo != "devolucion":
            continue
        if hasta and nota.fecha > hasta:
            continue
        fecha_efectiva = fecha_entrada_efectiva(nota.fecha, nota.hora)
        for l in nota.lineas:
            eventos.append((nota.fecha, nota.id, l.material_id, l.cantidad, fecha_efectiva))
    eventos.sort(key=lambda e: (e[0], e[1]))
    return eventos


def calcular_saldo(contrato, hasta: date | None = None, excluir_pago_id: int | None = None) -> dict:
    cerrado = contrato.estado == "terminado" and contrato.fecha_devolucion is not None

    lotes_por_material = _lotes_por_material(contrato)
    eventos = _eventos_devolucion(contrato, hasta)

    base_acumulada = 0.0

    def _facturar(precio, cantidad, dias):
        nonlocal base_acumulada
        if cantidad > 0 and dias > 0:
            base_acumulada += precio * cantidad * dias

    # 1) Consumir, en orden, cada devolución (parcial o no) contra los lotes
    #    más antiguos del material correspondiente (FIFO).
    for _fecha_nota, _nota_id, material_id, cantidad, fecha_efectiva in eventos:
        restante_evento = cantidad
        for lote in lotes_por_material.get(material_id, []):
            if restante_evento <= 0:
                break
            if lote["restante"] <= 0:
                continue
            tomar = min(lote["restante"], restante_evento)
            dias = (fecha_efectiva - lote["salida"]).days + 1
            _facturar(lote["precio"], tomar, dias)
            lote["restante"] -= tomar
            restante_evento -= tomar
        # Si restante_evento > 0 aquí, la nota devolvió más de lo que había
        # pendiente para ese material — se ignora el excedente.

    # 2) Lo que siga sin devolver: si el contrato ya cerró, se cobra hasta la
    #    fecha de devolución final (con la misma regla de las 10am); si sigue
    #    activo, se cobra hasta hoy (o hasta 'hasta', para saldos históricos).
    if cerrado:
        hora_cierre = contrato.fecha_devolucion.strftime("%H:%M")
        fecha_cierre_ef = fecha_entrada_efectiva(contrato.fecha_devolucion.date(), hora_cierre)
        fecha_tope = min(fecha_cierre_ef, hasta) if hasta else fecha_cierre_ef
    else:
        fecha_tope = hasta or date.today()

    for lotes in lotes_por_material.values():
        for lote in lotes:
            if lote["restante"] <= 0:
                continue
            dias = (fecha_tope - lote["salida"]).days + 1
            _facturar(lote["precio"], lote["restante"], dias)

    cargos = sum(ce.monto for ce in contrato.cargos_extra)
    descuento_pct = contrato.descuento_pct or 0
    descuento = base_acumulada * (descuento_pct / 100)
    base_con_descuento = base_acumulada - descuento
    # El precio de renta es neto (ya incluye IVA, igual con o sin factura):
    # ya no se suma aparte. "iva" queda solo como desglose informativo.
    monto_devengado = round(base_con_descuento + cargos, 2)
    iva = round(base_con_descuento - (base_con_descuento / (1 + IVA_PCT)), 2)

    fecha_pago_corte = hasta or (contrato.fecha_devolucion.date() if cerrado else date.today())
    total_pagado = round(
        sum(p.monto for p in contrato.pagos if p.id != excluir_pago_id and p.fecha <= fecha_pago_corte), 2
    )
    saldo = round(monto_devengado - total_pagado, 2)

    if contrato.lineas:
        salida_min = min(l.fecha_salida or contrato.fecha_inicio for l in contrato.lineas)
        dias_devengados = max(1, (fecha_tope - salida_min).days + 1)
    else:
        dias_devengados = 1

    return {
        "dias_devengados": dias_devengados,
        "monto_devengado": monto_devengado,
        "total_pagado": total_pagado,
        "saldo_pendiente": saldo,
    }


def estado_pago_de(saldo_pendiente: float, total_pagado: float) -> str:
    if saldo_pendiente <= 0:
        return "pagado"
    if total_pagado > 0:
        return "parcial"
    return "pendiente"
