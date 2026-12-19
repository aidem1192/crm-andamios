from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse, FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import func, cast, Date as SADate
from datetime import date, datetime, timedelta
from typing import Optional
from pydantic import BaseModel
from app.database import get_db, Contrato, Cliente, Material, LineaContrato, Pago, MetodoPago, Gasto, NotaRemision
from app.services.saldo import calcular_saldo, estado_pago_de
from app.services.devolucion import calcular_devolucion
from app.auth import require_admin, log_audit
import io

router = APIRouter(prefix="/api/reportes", tags=["reportes"])


# ─── utilidades de rango ────────────────────────────────────────────────────

def _rango(periodo: str, fecha_ini: Optional[str], fecha_fin: Optional[str]):
    """Devuelve (date_inicio, date_fin) según periodo o rango personalizado."""
    hoy = date.today()
    if fecha_ini and fecha_fin:
        return date.fromisoformat(fecha_ini), date.fromisoformat(fecha_fin)
    if periodo == "semana":
        lunes = hoy - timedelta(days=hoy.weekday())
        return lunes, hoy
    if periodo == "mes":
        return date(hoy.year, hoy.month, 1), hoy
    if periodo in ("año", "anio"):
        return date(hoy.year, 1, 1), hoy
    if periodo == "hoy":
        return hoy, hoy
    # default: mes actual
    return date(hoy.year, hoy.month, 1), hoy


# ─── resumen dashboard ──────────────────────────────────────────────────────

@router.get("/resumen")
def resumen(db: Session = Depends(get_db)):
    hoy = date.today()
    contratos_activos = db.query(Contrato).filter(Contrato.estado == "activo").all()
    todos_contratos = db.query(Contrato).all()
    contratos_no_cancelados = [c for c in todos_contratos if c.estado != "cancelado"]

    # El precio de catálogo ya incluye IVA (neto); no se suma aparte.
    ingreso_diario_activo = sum(
        (c.total_diario_con_descuento or c.total_diario)
        for c in contratos_activos
    )
    ingreso_total_historico = sum(c.total_con_iva or 0 for c in contratos_no_cancelados)
    ingreso_mes_actual = sum(
        c.total_con_iva or 0 for c in contratos_no_cancelados
        if c.created_at and c.created_at.year == hoy.year and c.created_at.month == hoy.month
    )

    total_clientes = db.query(Cliente).count()
    total_materiales_activos = db.query(Material).filter(Material.activo == True).count()

    piezas_en_obra = sum(
        max(0, l.cantidad - (l.cantidad_devuelta or 0))
        for c in contratos_activos for l in c.lineas
    )

    return {
        "contratos_activos": len(contratos_activos),
        "contratos_terminados": len([c for c in todos_contratos if c.estado == "terminado"]),
        "contratos_cancelados": len([c for c in todos_contratos if c.estado == "cancelado"]),
        "ingreso_diario_activo": round(ingreso_diario_activo, 2),
        "ingreso_mes_actual": round(ingreso_mes_actual, 2),
        "ingreso_total_historico": round(ingreso_total_historico, 2),
        "total_clientes": total_clientes,
        "total_materiales_activos": total_materiales_activos,
        "piezas_en_obra": piezas_en_obra,
    }


# ─── contratos por vencer ───────────────────────────────────────────────────

@router.get("/contratos-por-vencer")
def contratos_por_vencer(dias: int = 3, db: Session = Depends(get_db)):
    hoy = date.today()
    limite = hoy + timedelta(days=dias)
    activos = db.query(Contrato).filter(Contrato.estado == "activo").all()
    resultado = []
    for c in activos:
        if c.fecha_fin <= limite:
            dias_restantes = (c.fecha_fin - hoy).days
            resultado.append({
                "id": c.id,
                "folio": c.folio,
                "cliente": c.cliente.nombre if c.cliente else "",
                "fecha_fin": str(c.fecha_fin),
                "dias_restantes": dias_restantes,
                "vencido": dias_restantes < 0,
            })
    resultado.sort(key=lambda x: x["dias_restantes"])
    return resultado


# ─── alertas devolución ─────────────────────────────────────────────────────

@router.get("/alertas-devolucion")
def alertas_devolucion(db: Session = Depends(get_db)):
    ahora = datetime.now()
    activos = db.query(Contrato).filter(Contrato.estado == "activo").all()
    alertas = []
    for c in activos:
        if c.fecha_fin < ahora.date():
            chk = calcular_devolucion(c.fecha_fin, ahora)
            alertas.append({
                "id": c.id,
                "folio": c.folio,
                "cliente": c.cliente.nombre if c.cliente else "",
                "fecha_fin": str(c.fecha_fin),
                "fecha_limite": chk["fecha_limite"],
                "dia_extra": chk["dia_extra"],
                "mensaje": chk["mensaje"],
            })
    return alertas


# ─── materiales en obra ─────────────────────────────────────────────────────

@router.get("/materiales-en-obra")
def materiales_en_obra(db: Session = Depends(get_db)):
    activos = db.query(Contrato).filter(Contrato.estado == "activo").all()
    conteo = {}
    for c in activos:
        for l in c.lineas:
            nombre = l.material.nombre if l.material else "?"
            en_campo = max(0, l.cantidad - (l.cantidad_devuelta or 0))
            conteo[nombre] = conteo.get(nombre, 0) + en_campo

    materiales = db.query(Material).filter(Material.activo == True).all()
    resultado = []
    for m in materiales:
        resultado.append({
            "material": m.nombre,
            "en_obra": conteo.get(m.nombre, 0),
            "ubicacion": m.ubicacion,
            "estado": m.estado,
        })
    resultado.sort(key=lambda x: -x["en_obra"])
    return resultado


# ─── materiales más rentados ────────────────────────────────────────────────

@router.get("/materiales-mas-rentados")
def materiales_mas_rentados(limite: int = 20, db: Session = Depends(get_db)):
    """Ranking histórico de materiales por veces rentado, cantidad total e ingreso generado."""
    lineas = (
        db.query(LineaContrato)
        .join(Contrato, LineaContrato.contrato_id == Contrato.id)
        .filter(Contrato.estado != "cancelado")
        .all()
    )
    agregados: dict[int, dict] = {}
    for l in lineas:
        mid = l.material_id
        if mid not in agregados:
            agregados[mid] = {
                "material_id": mid,
                "material": l.material.nombre if l.material else "?",
                "veces_rentado": 0,
                "cantidad_total": 0,
                "ingreso_generado": 0.0,
            }
        agregados[mid]["veces_rentado"] += 1
        agregados[mid]["cantidad_total"] += l.cantidad
        agregados[mid]["ingreso_generado"] += l.total_linea or 0

    resultado = sorted(agregados.values(), key=lambda x: -x["ingreso_generado"])
    for r in resultado:
        r["ingreso_generado"] = round(r["ingreso_generado"], 2)
    return resultado[:limite]


# ─── cuentas por cobrar ─────────────────────────────────────────────────────

@router.get("/cuentas-por-cobrar")
def cuentas_por_cobrar(db: Session = Depends(get_db)):
    """Contratos con saldo pendiente de pago, acumulado día con día mientras el
    material no se haya devuelto por completo (no se calcula sobre estado_pago
    almacenado porque ese campo solo se actualiza cuando entra un pago nuevo —
    aquí se recalcula en vivo para cada contrato, no importa cuándo fue el último pago)."""
    hoy = date.today()
    contratos = db.query(Contrato).filter(Contrato.estado != "cancelado").all()
    filas = []
    total_saldo = 0.0
    for c in contratos:
        s = calcular_saldo(c)
        saldo = s["saldo_pendiente"]
        if saldo <= 0:
            continue
        filas.append({
            "contrato_id": c.id,
            "folio": c.folio,
            "cliente": c.cliente.nombre if c.cliente else "",
            "cliente_telefono": c.cliente.telefono if c.cliente else "",
            "estado_contrato": c.estado,
            "estado_pago": estado_pago_de(saldo, s["total_pagado"]),
            "dias_devengados": s["dias_devengados"],
            "monto_devengado": s["monto_devengado"],
            "total_pagado": s["total_pagado"],
            "saldo_pendiente": saldo,
            "fecha_inicio": str(c.fecha_inicio),
            "dias_desde_inicio": (hoy - c.fecha_inicio).days,
        })
        total_saldo += saldo

    filas.sort(key=lambda x: -x["saldo_pendiente"])
    return {"total_saldo_pendiente": round(total_saldo, 2), "contratos": filas}


# ─── estado de movimientos por cliente ─────────────────────────────────────

@router.get("/estado-movimientos")
def estado_movimientos(db: Session = Depends(get_db)):
    """Material que sigue pendiente de devolver, agrupado por cliente/contrato,
    junto con el último movimiento (entrega/devolución) registrado."""
    hoy = date.today()
    contratos = db.query(Contrato).filter(Contrato.estado == "activo").all()

    resultado = []
    for c in contratos:
        ultima_nota = (
            db.query(NotaRemision)
            .filter(NotaRemision.contrato_id == c.id)
            .order_by(NotaRemision.created_at.desc())
            .first()
        )
        for l in c.lineas:
            pendiente = max(0, l.cantidad - (l.cantidad_devuelta or 0))
            if pendiente <= 0:
                continue
            resultado.append({
                "cliente_id": c.cliente_id,
                "cliente": c.cliente.nombre if c.cliente else "",
                "contrato_id": c.id,
                "contrato_folio": c.folio,
                "material": l.material.nombre if l.material else "",
                "cantidad_entregada": l.cantidad,
                "cantidad_devuelta": l.cantidad_devuelta or 0,
                "cantidad_pendiente": pendiente,
                "fecha_inicio": str(c.fecha_inicio),
                "fecha_fin": str(c.fecha_fin),
                "dias_en_campo": (hoy - c.fecha_inicio).days,
                "vencido": c.fecha_fin < hoy,
                "ultimo_movimiento": {
                    "tipo": ultima_nota.tipo,
                    "fecha": str(ultima_nota.fecha),
                    "folio": ultima_nota.folio,
                } if ultima_nota else None,
                "_orden": ultima_nota.created_at if ultima_nota and ultima_nota.created_at else datetime.min,
            })

    # Más reciente primero; sin notas de remisión al final.
    resultado.sort(key=lambda x: x["_orden"], reverse=True)
    for r in resultado:
        del r["_orden"]
    return resultado


# ─── ingresos por mes ───────────────────────────────────────────────────────

@router.get("/ingresos-por-mes")
def ingresos_por_mes(meses: int = 6, db: Session = Depends(get_db)):
    hoy = date.today()
    contratos = db.query(Contrato).all()

    buckets: dict[str, float] = {}
    cursor = date(hoy.year, hoy.month, 1)
    claves_ordenadas = []
    for i in range(meses):
        clave = f"{cursor.year}-{cursor.month:02d}"
        buckets[clave] = 0.0
        claves_ordenadas.append(clave)
        if cursor.month == 1:
            cursor = date(cursor.year - 1, 12, 1)
        else:
            cursor = date(cursor.year, cursor.month - 1, 1)

    for c in contratos:
        if not c.created_at or c.estado == "cancelado":
            continue
        clave = f"{c.created_at.year}-{c.created_at.month:02d}"
        if clave in buckets:
            buckets[clave] += c.total_con_iva or 0

    claves_ordenadas.reverse()
    return [{"mes": clave, "ingreso": round(buckets[clave], 2)} for clave in claves_ordenadas]


# ─── ingresos por periodo (con pagos) ──────────────────────────────────────

@router.get("/ingresos-periodo")
def ingresos_periodo(
    periodo: str = "mes",
    fecha_ini: Optional[str] = None,
    fecha_fin: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ini, fin = _rango(periodo, fecha_ini, fecha_fin)

    # Pagos recibidos en el periodo
    pagos = (
        db.query(Pago)
        .filter(Pago.fecha >= ini, Pago.fecha <= fin)
        .all()
    )
    total_cobrado = sum(p.monto for p in pagos)

    # Contratos creados en el periodo (cast compatible con SQLite y Postgres)
    contratos = (
        db.query(Contrato)
        .filter(
            Contrato.estado != "cancelado",
            cast(Contrato.created_at, SADate) >= ini,
            cast(Contrato.created_at, SADate) <= fin,
        )
        .all()
    )
    total_facturado = sum(c.total_con_iva or 0 for c in contratos)

    # Gastos del periodo
    gastos = (
        db.query(Gasto)
        .filter(Gasto.fecha >= ini, Gasto.fecha <= fin)
        .all()
    )
    total_gastos = sum(g.monto for g in gastos)

    # Métodos de pago
    metodos: dict[str, float] = {}
    for p in pagos:
        nombre = p.metodo_pago.nombre if p.metodo_pago else "Sin método"
        metodos[nombre] = metodos.get(nombre, 0) + p.monto

    # Semanas del periodo para tendencia
    semanas: dict[str, float] = {}
    cursor = ini
    while cursor <= fin:
        lunes = cursor - timedelta(days=cursor.weekday())
        clave = lunes.isoformat()
        semanas.setdefault(clave, 0.0)
        cursor += timedelta(days=1)

    for p in pagos:
        lunes = p.fecha - timedelta(days=p.fecha.weekday())
        clave = lunes.isoformat()
        if clave in semanas:
            semanas[clave] += p.monto

    tendencia_semanas = [
        {"semana": k, "cobrado": round(v, 2)}
        for k, v in sorted(semanas.items())
    ]

    from app.services.conciliacion import calcular_flujo_periodo
    por_cuenta = [calcular_flujo_periodo(db, "caja", ini, fin), calcular_flujo_periodo(db, "banco", ini, fin)]

    return {
        "periodo": {"ini": ini.isoformat(), "fin": fin.isoformat()},
        "total_cobrado": round(total_cobrado, 2),
        "total_facturado": round(total_facturado, 2),
        "total_gastos": round(total_gastos, 2),
        "utilidad": round(total_cobrado - total_gastos, 2),
        "por_cuenta": por_cuenta,
        "num_contratos": len(contratos),
        "num_pagos": len(pagos),
        "metodos_pago": [
            {"metodo": k, "monto": round(v, 2)}
            for k, v in sorted(metodos.items(), key=lambda x: -x[1])
        ],
        "tendencia_semanas": tendencia_semanas,
        "pagos": [
            {
                "folio": p.folio,
                "fecha": p.fecha.isoformat(),
                "contrato": p.contrato.folio if p.contrato else "",
                "cliente": p.contrato.cliente.nombre if p.contrato and p.contrato.cliente else "",
                "metodo": p.metodo_pago.nombre if p.metodo_pago else "",
                "monto": p.monto,
                "referencia": p.referencia or "",
                "pagado_por": p.pagado_por or "",
            }
            for p in sorted(pagos, key=lambda x: x.fecha, reverse=True)
        ],
        "gastos": [
            {
                "id": g.id,
                "fecha": g.fecha.isoformat(),
                "concepto": g.concepto,
                "categoria": g.categoria,
                "monto": g.monto,
                "notas": g.notas or "",
            }
            for g in sorted(gastos, key=lambda x: x.fecha, reverse=True)
        ],
    }


# ─── CRUD gastos ────────────────────────────────────────────────────────────

# ─── contratos con factura vs cliente mostrador ─────────────────────────────

@router.get("/por-facturacion")
def contratos_por_facturacion(
    periodo: str = "mes",
    fecha_ini: Optional[str] = None,
    fecha_fin: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Desglosa los contratos del periodo entre los que van con factura y los
    de cliente mostrador (sin factura), para control fiscal."""
    ini, fin = _rango(periodo, fecha_ini, fecha_fin)

    contratos = (
        db.query(Contrato)
        .filter(
            Contrato.estado != "cancelado",
            cast(Contrato.created_at, SADate) >= ini,
            cast(Contrato.created_at, SADate) <= fin,
        )
        .order_by(Contrato.created_at.desc())
        .all()
    )

    con_factura = [c for c in contratos if c.con_factura]
    sin_factura = [c for c in contratos if not c.con_factura]

    def _resumen_grupo(grupo):
        return {
            "cantidad": len(grupo),
            "total": round(sum(c.total_con_iva or 0 for c in grupo), 2),
        }

    return {
        "periodo": {"ini": ini.isoformat(), "fin": fin.isoformat()},
        "con_factura": _resumen_grupo(con_factura),
        "sin_factura": _resumen_grupo(sin_factura),
        "contratos": [
            {
                "id": c.id,
                "folio": c.folio,
                "cliente": c.cliente.nombre if c.cliente else "",
                "fecha_inicio": str(c.fecha_inicio),
                "total_con_iva": c.total_con_iva,
                "con_factura": bool(c.con_factura),
                "estado": c.estado,
            }
            for c in contratos
        ],
    }


class GastoCreate(BaseModel):
    fecha: date
    concepto: str
    monto: float
    categoria: str = "otros"
    notas: Optional[str] = None


@router.get("/gastos")
def listar_gastos(
    fecha_ini: Optional[str] = None,
    fecha_fin: Optional[str] = None,
    db: Session = Depends(get_db),
):
    q = db.query(Gasto).order_by(Gasto.fecha.desc())
    if fecha_ini:
        q = q.filter(Gasto.fecha >= date.fromisoformat(fecha_ini))
    if fecha_fin:
        q = q.filter(Gasto.fecha <= date.fromisoformat(fecha_fin))
    return [
        {"id": g.id, "fecha": g.fecha.isoformat(), "concepto": g.concepto,
         "categoria": g.categoria, "monto": g.monto, "notas": g.notas or ""}
        for g in q.all()
    ]


@router.post("/gastos", status_code=201)
def crear_gasto(data: GastoCreate, request: Request, db: Session = Depends(get_db)):
    g = Gasto(**data.model_dump())
    db.add(g)
    db.flush()
    log_audit(db, request, "crear_gasto", "gasto", g.id, f"Gasto registrado: {g.concepto} ${g.monto:.2f}")
    db.commit()
    db.refresh(g)
    return {"id": g.id, "fecha": g.fecha.isoformat(), "concepto": g.concepto,
            "categoria": g.categoria, "monto": g.monto, "notas": g.notas or ""}


@router.put("/gastos/{gasto_id}")
def actualizar_gasto(gasto_id: int, data: GastoCreate, request: Request,
                      db: Session = Depends(get_db), _=Depends(require_admin)):
    g = db.query(Gasto).filter(Gasto.id == gasto_id).first()
    if not g:
        raise HTTPException(status_code=404, detail="Gasto no encontrado")
    for k, v in data.model_dump().items():
        setattr(g, k, v)
    log_audit(db, request, "editar_gasto", "gasto", gasto_id, f"Gasto editado: {g.concepto} ${g.monto:.2f}")
    db.commit()
    db.refresh(g)
    return {"id": g.id, "fecha": g.fecha.isoformat(), "concepto": g.concepto,
            "categoria": g.categoria, "monto": g.monto, "notas": g.notas or ""}


@router.delete("/gastos/{gasto_id}")
def eliminar_gasto(gasto_id: int, request: Request,
                    db: Session = Depends(get_db), _=Depends(require_admin)):
    g = db.query(Gasto).filter(Gasto.id == gasto_id).first()
    if not g:
        raise HTTPException(status_code=404, detail="Gasto no encontrado")
    log_audit(db, request, "eliminar_gasto", "gasto", gasto_id, f"Gasto eliminado: {g.concepto} ${g.monto:.2f}")
    db.delete(g)
    db.commit()
    return {"ok": True}


# ─── exportar Excel ─────────────────────────────────────────────────────────

@router.get("/exportar")
def exportar_excel(
    periodo: str = "mes",
    fecha_ini: Optional[str] = None,
    fecha_fin: Optional[str] = None,
    db: Session = Depends(get_db),
):
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        raise HTTPException(status_code=500, detail="openpyxl no disponible")

    ini, fin = _rango(periodo, fecha_ini, fecha_fin)

    # ── datos ──
    pagos = db.query(Pago).filter(Pago.fecha >= ini, Pago.fecha <= fin).all()
    contratos = (
        db.query(Contrato)
        .filter(
            Contrato.estado != "cancelado",
            cast(Contrato.created_at, SADate) >= ini,
            cast(Contrato.created_at, SADate) <= fin,
        )
        .all()
    )
    gastos = db.query(Gasto).filter(Gasto.fecha >= ini, Gasto.fecha <= fin).all()

    wb = openpyxl.Workbook()

    naranja = "FF6B00"
    gris = "F2F2F2"
    hdr_font = Font(bold=True, color="FFFFFF")
    hdr_fill = PatternFill("solid", fgColor=naranja)
    sub_fill = PatternFill("solid", fgColor=gris)
    thin = Side(style="thin", color="CCCCCC")
    borde = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center")
    right_a = Alignment(horizontal="right")

    def _hdr(ws, row, cols):
        for ci, text in enumerate(cols, 1):
            c = ws.cell(row=row, column=ci, value=text)
            c.font = hdr_font
            c.fill = hdr_fill
            c.border = borde
            c.alignment = center

    def _autowidth(ws):
        for col in ws.columns:
            max_len = max((len(str(cell.value or "")) for cell in col), default=10)
            ws.column_dimensions[get_column_letter(col[0].column)].width = min(max_len + 4, 50)

    def _titulo(ws, texto, ncols):
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
        c = ws.cell(row=1, column=1, value=texto)
        c.font = Font(bold=True, size=13, color=naranja)
        c.alignment = center
        ws.cell(row=2, column=1, value=f"Periodo: {ini} al {fin}").font = Font(italic=True, color="888888")
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncols)

    # ── Hoja 1: Resumen ──
    ws = wb.active
    ws.title = "Resumen"
    total_cobrado = sum(p.monto for p in pagos)
    total_facturado = sum(c.total_con_iva or 0 for c in contratos)
    total_gastos_sum = sum(g.monto for g in gastos)
    _titulo(ws, "Resumen del periodo", 2)
    datos_resumen = [
        ("Contratos creados", len(contratos)),
        ("Pagos recibidos", len(pagos)),
        ("Total facturado (contratos)", round(total_facturado, 2)),
        ("Total cobrado (pagos)", round(total_cobrado, 2)),
        ("Total gastos", round(total_gastos_sum, 2)),
        ("Utilidad estimada", round(total_cobrado - total_gastos_sum, 2)),
    ]
    for ri, (k, v) in enumerate(datos_resumen, 3):
        ws.cell(row=ri, column=1, value=k).font = Font(bold=True)
        cell = ws.cell(row=ri, column=2, value=v)
        cell.alignment = right_a
        if isinstance(v, float):
            cell.number_format = '"$"#,##0.00'
        ws.cell(row=ri, column=1).fill = sub_fill if ri % 2 == 0 else PatternFill()
        ws.cell(row=ri, column=2).fill = sub_fill if ri % 2 == 0 else PatternFill()
    _autowidth(ws)

    # ── Hoja 2: Pagos ──
    ws2 = wb.create_sheet("Pagos")
    cols_p = ["Folio", "Fecha", "Contrato", "Cliente", "Método", "Referencia", "Pagado por", "Monto"]
    _titulo(ws2, "Detalle de pagos recibidos", len(cols_p))
    _hdr(ws2, 3, cols_p)
    for ri, p in enumerate(sorted(pagos, key=lambda x: x.fecha), 4):
        row_data = [
            p.folio, str(p.fecha),
            p.contrato.folio if p.contrato else "",
            p.contrato.cliente.nombre if p.contrato and p.contrato.cliente else "",
            p.metodo_pago.nombre if p.metodo_pago else "",
            p.referencia or "",
            p.pagado_por or "",
            p.monto,
        ]
        for ci, val in enumerate(row_data, 1):
            cell = ws2.cell(row=ri, column=ci, value=val)
            cell.border = borde
            if ci == 8:
                cell.number_format = '"$"#,##0.00'
                cell.alignment = right_a
    # totales por método
    ws2.cell(row=len(pagos) + 5, column=1, value="Totales por método de pago").font = Font(bold=True)
    metodos: dict[str, float] = {}
    for p in pagos:
        nombre = p.metodo_pago.nombre if p.metodo_pago else "Sin método"
        metodos[nombre] = metodos.get(nombre, 0) + p.monto
    for ri, (nombre, monto) in enumerate(sorted(metodos.items(), key=lambda x: -x[1]), len(pagos) + 6):
        ws2.cell(row=ri, column=1, value=nombre).font = Font(bold=True)
        c = ws2.cell(row=ri, column=2, value=round(monto, 2))
        c.number_format = '"$"#,##0.00'
        c.alignment = right_a
    _autowidth(ws2)

    # ── Hoja 3: Contratos ──
    ws3 = wb.create_sheet("Contratos")
    cols_c = ["Folio", "Fecha", "Cliente", "Lugar obra", "Días", "Total s/IVA", "IVA", "Total c/IVA", "Estado"]
    _titulo(ws3, "Contratos del periodo", len(cols_c))
    _hdr(ws3, 3, cols_c)
    for ri, c in enumerate(sorted(contratos, key=lambda x: x.created_at or datetime.min), 4):
        row_data = [
            c.folio,
            str(c.created_at.date()) if c.created_at else "",
            c.cliente.nombre if c.cliente else "",
            c.lugar_obra or "",
            c.dias,
            c.total_diario_con_descuento or c.total_diario,
            c.iva or 0,
            c.total_con_iva or 0,
            c.estado,
        ]
        for ci, val in enumerate(row_data, 1):
            cell = ws3.cell(row=ri, column=ci, value=val)
            cell.border = borde
            if ci in (6, 7, 8):
                cell.number_format = '"$"#,##0.00'
                cell.alignment = right_a
    _autowidth(ws3)

    # ── Hoja 4: Gastos ──
    ws4 = wb.create_sheet("Gastos")
    cols_g = ["Fecha", "Concepto", "Categoría", "Monto", "Notas"]
    _titulo(ws4, "Gastos del periodo", len(cols_g))
    _hdr(ws4, 3, cols_g)
    for ri, g in enumerate(sorted(gastos, key=lambda x: x.fecha), 4):
        row_data = [str(g.fecha), g.concepto, g.categoria, g.monto, g.notas or ""]
        for ci, val in enumerate(row_data, 1):
            cell = ws4.cell(row=ri, column=ci, value=val)
            cell.border = borde
            if ci == 4:
                cell.number_format = '"$"#,##0.00'
                cell.alignment = right_a
    # total gastos
    total_row = len(gastos) + 4
    ws4.cell(row=total_row, column=3, value="TOTAL").font = Font(bold=True)
    tc = ws4.cell(row=total_row, column=4, value=round(total_gastos_sum, 2))
    tc.font = Font(bold=True)
    tc.number_format = '"$"#,##0.00'
    tc.alignment = right_a
    _autowidth(ws4)

    # ── Hoja 5: Tendencia semanal ──
    ws5 = wb.create_sheet("Tendencia semanal")
    semanas: dict[str, float] = {}
    cursor_d = ini
    while cursor_d <= fin:
        lunes = cursor_d - timedelta(days=cursor_d.weekday())
        semanas.setdefault(lunes.isoformat(), 0.0)
        cursor_d += timedelta(days=1)
    for p in pagos:
        lunes = p.fecha - timedelta(days=p.fecha.weekday())
        clave = lunes.isoformat()
        if clave in semanas:
            semanas[clave] += p.monto
    _titulo(ws5, "Cobros por semana", 2)
    _hdr(ws5, 3, ["Semana (lunes)", "Cobrado"])
    for ri, (sem, monto) in enumerate(sorted(semanas.items()), 4):
        ws5.cell(row=ri, column=1, value=sem).border = borde
        cell = ws5.cell(row=ri, column=2, value=round(monto, 2))
        cell.number_format = '"$"#,##0.00'
        cell.alignment = right_a
        cell.border = borde
    _autowidth(ws5)

    # ── Hoja 6: Materiales más rentados (histórico completo, no por periodo) ──
    ws6 = wb.create_sheet("Materiales mas rentados")
    lineas_hist = (
        db.query(LineaContrato)
        .join(Contrato, LineaContrato.contrato_id == Contrato.id)
        .filter(Contrato.estado != "cancelado")
        .all()
    )
    agregados: dict[int, dict] = {}
    for l in lineas_hist:
        mid = l.material_id
        if mid not in agregados:
            agregados[mid] = {"material": l.material.nombre if l.material else "?",
                               "veces_rentado": 0, "cantidad_total": 0, "ingreso_generado": 0.0}
        agregados[mid]["veces_rentado"] += 1
        agregados[mid]["cantidad_total"] += l.cantidad
        agregados[mid]["ingreso_generado"] += l.total_linea or 0
    ranking = sorted(agregados.values(), key=lambda x: -x["ingreso_generado"])

    cols_m = ["Material", "Veces rentado", "Cantidad total rentada", "Ingreso generado"]
    _titulo(ws6, "Materiales mas rentados (historico completo)", len(cols_m))
    _hdr(ws6, 3, cols_m)
    for ri, r in enumerate(ranking, 4):
        for ci, val in enumerate([r["material"], r["veces_rentado"], r["cantidad_total"], round(r["ingreso_generado"], 2)], 1):
            cell = ws6.cell(row=ri, column=ci, value=val)
            cell.border = borde
            if ci == 4:
                cell.number_format = '"$"#,##0.00'
                cell.alignment = right_a
    _autowidth(ws6)

    # ── Hoja 7: Cuentas por cobrar (saldo acumulado día con día, no por periodo) ──
    ws7 = wb.create_sheet("Cuentas por cobrar")
    contratos_deuda = db.query(Contrato).filter(Contrato.estado != "cancelado").all()
    filas_deuda = []
    for c in contratos_deuda:
        s = calcular_saldo(c)
        if s["saldo_pendiente"] > 0:
            filas_deuda.append((c, s))
    filas_deuda.sort(key=lambda x: -x[1]["saldo_pendiente"])
    total_por_cobrar = sum(s["saldo_pendiente"] for _, s in filas_deuda)

    cols_cc = ["Folio", "Cliente", "Teléfono", "Fecha inicio", "Días desde inicio", "Días devengados",
               "Monto devengado", "Total pagado", "Saldo pendiente", "Estado pago", "Estado contrato"]
    _titulo(ws7, "Cuentas por cobrar", len(cols_cc))
    _hdr(ws7, 3, cols_cc)
    hoy_cc = date.today()
    for ri, (c, s) in enumerate(filas_deuda, 4):
        row_data = [
            c.folio, c.cliente.nombre if c.cliente else "", c.cliente.telefono if c.cliente else "",
            str(c.fecha_inicio), (hoy_cc - c.fecha_inicio).days, s["dias_devengados"],
            s["monto_devengado"], s["total_pagado"], s["saldo_pendiente"],
            estado_pago_de(s["saldo_pendiente"], s["total_pagado"]), c.estado,
        ]
        for ci, val in enumerate(row_data, 1):
            cell = ws7.cell(row=ri, column=ci, value=val)
            cell.border = borde
            if ci in (7, 8, 9):
                cell.number_format = '"$"#,##0.00'
                cell.alignment = right_a
    total_row_cc = len(filas_deuda) + 5
    ws7.cell(row=total_row_cc, column=8, value="TOTAL POR COBRAR").font = Font(bold=True)
    tc_cc = ws7.cell(row=total_row_cc, column=9, value=round(total_por_cobrar, 2))
    tc_cc.font = Font(bold=True)
    tc_cc.number_format = '"$"#,##0.00'
    tc_cc.alignment = right_a
    _autowidth(ws7)

    # ── stream ──
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    nombre_archivo = f"Reporte_ADN_{ini}_{fin}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre_archivo}"'},
    )


# ─── corte de caja semanal (PDF) ────────────────────────────────────────────

@router.get("/corte-caja")
def corte_caja_pdf(lunes: Optional[str] = None, db: Session = Depends(get_db)):
    """Genera el corte de caja de una semana (lunes a domingo) en PDF:
    total cobrado por método de pago, detalle de pagos, y espacio de firma."""
    from app.services.generar_corte_caja import generar_corte_caja
    from app.database import ConfigEmpresa

    if lunes:
        dia_ref = date.fromisoformat(lunes)
    else:
        dia_ref = date.today()
    inicio_semana = dia_ref - timedelta(days=dia_ref.weekday())
    fin_semana = inicio_semana + timedelta(days=6)

    pagos = (
        db.query(Pago)
        .filter(Pago.fecha >= inicio_semana, Pago.fecha <= fin_semana)
        .order_by(Pago.fecha)
        .all()
    )
    gastos = (
        db.query(Gasto)
        .filter(Gasto.fecha >= inicio_semana, Gasto.fecha <= fin_semana)
        .all()
    )

    metodos: dict[str, float] = {}
    for p in pagos:
        nombre = p.metodo_pago.nombre if p.metodo_pago else "Sin método"
        metodos[nombre] = metodos.get(nombre, 0) + p.monto

    cfg = db.query(ConfigEmpresa).filter(ConfigEmpresa.id == 1).first()

    from app.services.conciliacion import calcular_flujo_periodo
    por_cuenta = [
        calcular_flujo_periodo(db, "caja", inicio_semana, fin_semana),
        calcular_flujo_periodo(db, "banco", inicio_semana, fin_semana),
    ]

    data = {
        "empresa_nombre": (cfg.nombre if cfg else None) or "Andamios y Derivados del Norte",
        "lunes": inicio_semana,
        "domingo": fin_semana,
        "metodos": [{"metodo": k, "monto": round(v, 2)} for k, v in sorted(metodos.items(), key=lambda x: -x[1])],
        "pagos": [{
            "folio": p.folio, "fecha": p.fecha,
            "cliente": p.contrato.cliente.nombre if p.contrato and p.contrato.cliente else "",
            "contrato": p.contrato.folio if p.contrato else "",
            "metodo": p.metodo_pago.nombre if p.metodo_pago else "",
            "monto": p.monto,
        } for p in pagos],
        "total_cobrado": round(sum(p.monto for p in pagos), 2),
        "total_gastos": round(sum(g.monto for g in gastos), 2),
        "por_cuenta": por_cuenta,
    }

    output_path = generar_corte_caja(data)
    return FileResponse(
        path=str(output_path),
        filename=f"CorteCaja_{inicio_semana.isoformat()}.pdf",
        media_type="application/pdf",
    )
