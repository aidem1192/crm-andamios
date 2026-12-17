from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional, List
from datetime import date, datetime
from app.database import (
    get_db, Contrato, LineaContrato, Cliente, Material, Usuario, CargoExtra,
    NotaRemision, LineaNotaRemision, SolicitudCancelacion,
)
from app.services.numero_a_letra import numero_a_letra
from app.services.devolucion import calcular_devolucion, fecha_inicio_efectiva
from app.services.saldo import calcular_saldo
from app.services import excel_io
from app.auth import verify_password, log_audit, require_admin, get_session_user
import os

router = APIRouter(prefix="/api/contratos", tags=["contratos"])

# PIN del dueño para autorizar descuentos (sobreescribible con la variable de entorno PIN_DESCUENTO)
PIN_DESCUENTO = os.environ.get("PIN_DESCUENTO", "1234")
IVA_PCT = 0.16


class LineaContratoSchema(BaseModel):
    material_id: int
    cantidad: int
    precio_unitario: float


class CargoExtraSchema(BaseModel):
    concepto: str
    monto: float
    tipo: str = "otro"


class ContratoCreate(BaseModel):
    cliente_id: int
    fecha_inicio: date
    hora_entrega: Optional[str] = None  # "HH:MM" — si es 17:00 o después, ese día no se cobra
    fecha_fin: date
    lugar_obra: Optional[str] = None
    personas_autorizadas: Optional[str] = None
    lugar_celebracion: Optional[str] = "ANDAMIOS Y DERIVADOS"
    descuento_pct: float = 0.0
    pin_descuento: Optional[str] = None
    notas: Optional[str] = None
    con_factura: bool = False
    lineas: List[LineaContratoSchema]
    cargos_extra: List[CargoExtraSchema] = []


def _calcular_totales(lineas_data: list, descuento_pct: float, dias: int = 1):
    """El precio de catálogo es neto (ya incluye IVA): se cobra igual con o sin
    factura, el IVA ya no se suma aparte. 'iva' es solo el desglose informativo
    de cuánto de ese total neto corresponde a IVA, para la facturación/reportes.

    total_diario / total_con_descuento son la tarifa POR DÍA (catálogo).
    iva / total_con_iva son el TOTAL DEL CONTRATO completo: la tarifa diaria
    (ya con descuento) multiplicada por los días del periodo contratado."""
    total_diario = sum(l["cantidad"] * l["precio_unitario"] for l in lineas_data)
    descuento_monto = total_diario * (descuento_pct / 100)
    total_con_descuento = total_diario - descuento_monto
    total_con_iva = round(total_con_descuento * max(dias, 1), 2)
    iva = round(total_con_iva - (total_con_iva / (1 + IVA_PCT)), 2)
    return total_diario, total_con_descuento, iva, total_con_iva


def _siguiente_folio(db: Session) -> str:
    count = db.query(Contrato).count() + 1
    return f"ADN-{count:05d}"


@router.get("")
def listar_contratos(db: Session = Depends(get_db)):
    contratos = db.query(Contrato).order_by(Contrato.created_at.desc()).all()
    result = []
    for c in contratos:
        result.append({
            "id": c.id,
            "folio": c.folio,
            "cliente": c.cliente.nombre if c.cliente else "",
            "fecha_inicio": str(c.fecha_inicio),
            "fecha_fin": str(c.fecha_fin),
            "dias": c.dias,
            "total_con_iva": c.total_con_iva,
            "estado": c.estado,
        })
    return result


@router.get("/plantilla-excel")
def descargar_plantilla_contratos():
    buf = excel_io.plantilla_contratos()
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=plantilla_contratos_activos.xlsx"},
    )


@router.post("/importar-excel")
async def importar_contratos_excel(request: Request, archivo: UploadFile = File(...), db: Session = Depends(get_db)):
    """Carga masiva de contratos activos (migración). Cada fila es una línea de
    material; varias filas con el mismo 'grupo' forman un solo contrato."""
    if not archivo.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="El archivo debe ser un Excel (.xlsx)")

    contenido = await archivo.read()
    try:
        filas = excel_io.leer_filas(contenido)
    except Exception:
        raise HTTPException(status_code=400, detail="No se pudo leer el archivo. Verifica que sea un .xlsx válido.")

    grupos: dict[str, list] = {}
    orden_grupos: list[str] = []
    for idx, fila in enumerate(filas, start=2):
        grupo = excel_io.limpiar_texto(fila.get("grupo"))
        if not grupo:
            continue
        if grupo not in grupos:
            grupos[grupo] = []
            orden_grupos.append(grupo)
        grupos[grupo].append((idx, fila))

    creados = 0
    errores = []
    for grupo in orden_grupos:
        filas_grupo = grupos[grupo]
        primer_idx = filas_grupo[0][0]
        try:
            primera = filas_grupo[0][1]
            nombre_cliente = excel_io.limpiar_texto(primera.get("cliente_nombre"))
            if not nombre_cliente:
                raise ValueError("falta cliente_nombre")
            cliente = db.query(Cliente).filter(Cliente.nombre.ilike(nombre_cliente)).first()
            if not cliente:
                raise ValueError(f"cliente '{nombre_cliente}' no existe (impórtalo primero en Clientes)")

            fecha_ini_raw = primera.get("fecha_inicio")
            fecha_fin_raw = primera.get("fecha_fin")
            fecha_ini = fecha_ini_raw.date() if isinstance(fecha_ini_raw, datetime) else date.fromisoformat(str(fecha_ini_raw))
            fecha_fin = fecha_fin_raw.date() if isinstance(fecha_fin_raw, datetime) else date.fromisoformat(str(fecha_fin_raw))
            if fecha_fin < fecha_ini:
                raise ValueError("fecha_fin es anterior a fecha_inicio")
            dias = (fecha_fin - fecha_ini).days + 1

            descuento_pct = float(primera.get("descuento_pct") or 0)
            con_factura_raw = excel_io.limpiar_texto(primera.get("con_factura"))
            con_factura = (con_factura_raw or "no").strip().lower() in ("si", "sí", "1", "true")
            folio_deseado = excel_io.limpiar_texto(primera.get("folio"))
            if folio_deseado and db.query(Contrato).filter(Contrato.folio == folio_deseado).first():
                raise ValueError(f"el folio '{folio_deseado}' ya existe")

            lineas_data = []
            for fidx, fila in filas_grupo:
                nombre_material = excel_io.limpiar_texto(fila.get("material_nombre"))
                if not nombre_material:
                    raise ValueError(f"fila {fidx}: falta material_nombre")
                material = db.query(Material).filter(Material.nombre.ilike(nombre_material)).first()
                if not material:
                    raise ValueError(f"fila {fidx}: material '{nombre_material}' no existe (impórtalo primero en Materiales)")
                cantidad = int(fila.get("cantidad") or 0)
                if cantidad <= 0:
                    raise ValueError(f"fila {fidx}: cantidad debe ser mayor a 0")
                precio_unitario = float(fila.get("precio_unitario") or 0)
                lineas_data.append({
                    "material_id": material.id, "cantidad": cantidad, "precio_unitario": precio_unitario,
                })

            total_diario, total_con_descuento, iva, total_con_iva = _calcular_totales(
                lineas_data, descuento_pct, dias)

            contrato = Contrato(
                folio=folio_deseado or _siguiente_folio(db),
                cliente_id=cliente.id,
                fecha_inicio=fecha_ini,
                fecha_fin=fecha_fin,
                dias=dias,
                lugar_obra=excel_io.limpiar_texto(primera.get("lugar_obra")),
                total_diario=total_diario,
                descuento_pct=descuento_pct,
                descuento_autorizado=descuento_pct > 0,
                total_diario_con_descuento=total_con_descuento,
                iva=iva,
                total_con_iva=total_con_iva,
                incluye_iva=True,
                con_factura=con_factura,
                estado="activo",
                notas=excel_io.limpiar_texto(primera.get("notas")),
            )
            db.add(contrato)
            db.flush()
            for l in lineas_data:
                db.add(LineaContrato(
                    contrato_id=contrato.id,
                    material_id=l["material_id"],
                    cantidad=l["cantidad"],
                    precio_unitario=l["precio_unitario"],
                    total_linea=l["cantidad"] * l["precio_unitario"],
                    fecha_salida=fecha_ini,
                ))
            creados += 1
        except (ValueError, TypeError) as e:
            errores.append(f"Grupo '{grupo}' (fila {primer_idx}): {e}")

    log_audit(db, request, "importar_contratos", "contrato", None,
              f"Importación Excel: {creados} contratos activos creados")
    db.commit()
    return {"creados": creados, "total_grupos": len(orden_grupos), "errores": errores}


@router.get("/solicitudes-cancelacion")
def listar_solicitudes_cancelacion(estado: Optional[str] = None, db: Session = Depends(get_db)):
    # Debe ir ANTES de GET /{contrato_id} en el archivo: FastAPI resuelve
    # rutas en orden de registro, y "/{contrato_id}" (con 1 solo segmento,
    # igual que esta) la capturaría primero si quedara después.
    q = db.query(SolicitudCancelacion)
    if estado:
        q = q.filter(SolicitudCancelacion.estado == estado)
    solicitudes = q.order_by(SolicitudCancelacion.fecha_solicitud.desc()).limit(100).all()
    return [{
        "id": s.id,
        "contrato_id": s.contrato_id,
        "contrato_folio": s.contrato.folio if s.contrato else "",
        "cliente_nombre": s.contrato.cliente.nombre if s.contrato and s.contrato.cliente else "",
        "motivo": s.motivo or "",
        "solicitado_por": s.solicitado_por or "",
        "estado": s.estado,
        "fecha_solicitud": s.fecha_solicitud.isoformat() if s.fecha_solicitud else None,
        "resuelto_por": s.resuelto_por or "",
        "fecha_resolucion": s.fecha_resolucion.isoformat() if s.fecha_resolucion else None,
        "motivo_rechazo": s.motivo_rechazo or "",
    } for s in solicitudes]


@router.get("/{contrato_id}")
def obtener_contrato(contrato_id: int, db: Session = Depends(get_db)):
    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    lineas = []
    for l in c.lineas:
        lineas.append({
            "id": l.id,
            "material_id": l.material_id,
            "material_nombre": l.material.nombre if l.material else "",
            "cantidad": l.cantidad,
            "cantidad_devuelta": l.cantidad_devuelta or 0,
            "precio_unitario": l.precio_unitario,
            "total_linea": l.total_linea,
            "precio_venta": l.material.precio_venta if l.material else 0,
            "fecha_salida": str(l.fecha_salida) if l.fecha_salida else str(c.fecha_inicio),
        })
    return {
        "id": c.id,
        "folio": c.folio,
        "cliente_id": c.cliente_id,
        "cliente": {
            "id": c.cliente.id,
            "nombre": c.cliente.nombre,
            "telefono": c.cliente.telefono,
            "domicilio": c.cliente.domicilio,
            "rfc": c.cliente.rfc,
            "referencias": [{"nombre": r.nombre, "telefono": r.telefono, "direccion": r.direccion}
                            for r in c.cliente.referencias],
        } if c.cliente else None,
        "fecha_inicio": str(c.fecha_inicio),
        "fecha_fin": str(c.fecha_fin),
        "dias": c.dias,
        "lugar_obra": c.lugar_obra,
        "personas_autorizadas": c.personas_autorizadas,
        "lugar_celebracion": c.lugar_celebracion,
        "total_diario": c.total_diario,
        "descuento_pct": c.descuento_pct,
        "total_diario_con_descuento": c.total_diario_con_descuento,
        "iva": c.iva,
        "total_con_iva": c.total_con_iva,
        "importe_letra": numero_a_letra(c.total_con_iva or 0),
        "con_factura": bool(c.con_factura),
        "estado": c.estado,
        "notas": c.notas,
        "motivo_cancelacion": c.motivo_cancelacion,
        "fecha_devolucion": c.fecha_devolucion.isoformat() if c.fecha_devolucion else None,
        "dia_extra_cobrado": c.dia_extra_cobrado,
        "lineas": lineas,
        "cargos_extra": [
            {"id": ce.id, "concepto": ce.concepto, "monto": ce.monto,
             "tipo": ce.tipo, "created_at": str(ce.created_at)[:10]}
            for ce in c.cargos_extra
        ],
        "total_cargos_extra": round(sum(ce.monto for ce in c.cargos_extra), 2),
    }


@router.get("/{contrato_id}/estado-material")
def estado_material(contrato_id: int, db: Session = Depends(get_db)):
    """Devuelve el estado de devolución por línea de contrato."""
    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    lineas = []
    for l in c.lineas:
        devuelta = l.cantidad_devuelta or 0
        lineas.append({
            "material_id": l.material_id,
            "material_nombre": l.material.nombre if l.material else "",
            "cantidad": l.cantidad,
            "cantidad_devuelta": devuelta,
            "pendiente": max(0, l.cantidad - devuelta),
        })
    todo_devuelto = all(row["pendiente"] == 0 for row in lineas) if lineas else False
    return {"lineas": lineas, "todo_devuelto": todo_devuelto}


@router.post("", status_code=201)
def crear_contrato(data: ContratoCreate, request: Request, db: Session = Depends(get_db)):
    # Validar cliente
    cliente = db.query(Cliente).filter(Cliente.id == data.cliente_id).first()
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    if cliente.lista_negra:
        motivo = f" Motivo: {cliente.motivo_lista_negra}" if cliente.motivo_lista_negra else ""
        raise HTTPException(status_code=403, detail=f"Este cliente está en la lista negra y no puede rentar material.{motivo}")

    # Validar descuento: el cliente debe estar autorizado Y requiere el PIN del gerente
    if data.descuento_pct > 0:
        if not cliente.descuento_autorizado:
            raise HTTPException(status_code=403,
                                detail="Este cliente no está autorizado para descuento. Actívalo desde Clientes si corresponde.")
        if data.pin_descuento != PIN_DESCUENTO:
            raise HTTPException(status_code=403, detail="PIN de descuento incorrecto. Se requiere autorización del gerente.")

    # Validar fechas (la hora de entrega puede recorrer el día de inicio al siguiente — ver fecha_inicio_efectiva)
    fecha_inicio = fecha_inicio_efectiva(data.fecha_inicio, data.hora_entrega)
    if data.fecha_fin < fecha_inicio:
        raise HTTPException(status_code=400, detail="La fecha de fin no puede ser anterior a la fecha de inicio")
    dias = (data.fecha_fin - fecha_inicio).days + 1

    # Validar líneas
    if not data.lineas:
        raise HTTPException(status_code=400, detail="El contrato debe tener al menos una línea de material")

    lineas_data = []
    for l in data.lineas:
        material = db.query(Material).filter(Material.id == l.material_id).first()
        if not material:
            raise HTTPException(status_code=404, detail=f"Material {l.material_id} no encontrado")
        lineas_data.append({
            "material_id": l.material_id,
            "cantidad": l.cantidad,
            "precio_unitario": l.precio_unitario,
        })

    total_diario, total_con_descuento, iva, total_con_iva = _calcular_totales(lineas_data, data.descuento_pct, dias)

    folio = _siguiente_folio(db)
    contrato = Contrato(
        folio=folio,
        cliente_id=data.cliente_id,
        fecha_inicio=fecha_inicio,
        fecha_fin=data.fecha_fin,
        dias=dias,
        lugar_obra=data.lugar_obra,
        personas_autorizadas=data.personas_autorizadas,
        lugar_celebracion=data.lugar_celebracion,
        total_diario=total_diario,
        descuento_pct=data.descuento_pct,
        descuento_autorizado=data.descuento_pct > 0,
        total_diario_con_descuento=total_con_descuento,
        iva=iva,
        total_con_iva=total_con_iva,
        incluye_iva=True,
        con_factura=data.con_factura,
        notas=data.notas,
    )
    db.add(contrato)
    db.flush()

    for l in lineas_data:
        linea = LineaContrato(
            contrato_id=contrato.id,
            material_id=l["material_id"],
            cantidad=l["cantidad"],
            precio_unitario=l["precio_unitario"],
            total_linea=l["cantidad"] * l["precio_unitario"],
        )
        db.add(linea)

    for ce in data.cargos_extra:
        cargo = CargoExtra(
            contrato_id=contrato.id,
            concepto=ce.concepto,
            monto=ce.monto,
            tipo=ce.tipo,
        )
        db.add(cargo)

    log_audit(db, request, "crear_contrato", "contrato", contrato.id,
              f"Contrato {contrato.folio} creado para {cliente.nombre}")
    db.commit()
    db.refresh(contrato)
    return {"id": contrato.id, "folio": contrato.folio}


@router.get("/{contrato_id}/pagare")
def descargar_pagare(contrato_id: int, db: Session = Depends(get_db)):
    from app.services.generar_pagare import generar_pagare

    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")

    lineas_data = []
    for l in c.lineas:
        lineas_data.append({
            "material": l.material.nombre if l.material else "",
            "cantidad": l.cantidad,
            "valor_convencional": (l.material.precio_venta or 0) if l.material else 0,
        })

    contrato_data = {
        "folio": c.folio,
        "cliente_nombre": c.cliente.nombre if c.cliente else "",
        "cliente_telefono": c.cliente.telefono or "",
        "cliente_domicilio": c.cliente.domicilio or "",
        "cliente_rfc": c.cliente.rfc or "",
        "lineas": lineas_data,
        "fecha_inicio": c.fecha_inicio,
        "lugar_obra": c.lugar_obra or "",
        "lugar_celebracion": c.lugar_celebracion or "CHIHUAHUA, CHIHUAHUA",
    }

    output_path = generar_pagare(contrato_data)
    return FileResponse(
        path=str(output_path),
        filename=f"Pagare_{c.folio}.docx",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@router.get("/{contrato_id}/pagare-papel")
def descargar_pagare_papel(contrato_id: int, db: Session = Depends(get_db)):
    """PDF con solo el texto variable, calibrado (primer borrador) para
    imprimir directo sobre el pagaré preimpreso (serie 'Estrella')."""
    from app.services.generar_pagare_papel import generar_pagare_papel

    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")

    total_conv = sum(
        (l.material.precio_venta or 0) * l.cantidad for l in c.lineas if l.material
    )

    data = {
        "folio": c.folio,
        "fecha_inicio": c.fecha_inicio,
        "lugar_celebracion": c.lugar_celebracion or "Chihuahua, Chihuahua",
        "total_conv": total_conv,
        "cliente_nombre": c.cliente.nombre if c.cliente else "",
        "cliente_domicilio": c.cliente.domicilio or "",
        "cliente_poblacion": "Chihuahua, Chih.",
        "cliente_telefono": c.cliente.telefono if c.cliente else "",
    }
    output_path = generar_pagare_papel(data)
    return FileResponse(
        path=str(output_path),
        filename=f"PagarePapel_{c.folio}.pdf",
        media_type="application/pdf",
    )


@router.get("/{contrato_id}/pdf")
def descargar_contrato(contrato_id: int, db: Session = Depends(get_db)):
    from app.services.generar_contrato import generar_contrato, OUTPUT_DIR
    from pathlib import Path

    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")

    lineas_data = []
    for l in c.lineas:
        lineas_data.append({
            "material": l.material.nombre if l.material else "",
            "cantidad": l.cantidad,
            "precio_unitario": l.precio_unitario,
            "total_diario": l.total_linea,
            "valor_convencional": (l.material.precio_venta or 0) if l.material else 0,
        })

    contrato_data = {
        "folio": c.folio,
        "cliente_nombre": c.cliente.nombre,
        "cliente_telefono": c.cliente.telefono or "",
        "cliente_domicilio": c.cliente.domicilio or "",
        "cliente_rfc": c.cliente.rfc or "",
        "referencias": [{"nombre": r.nombre, "telefono": r.telefono or "", "direccion": r.direccion or ""}
                        for r in c.cliente.referencias],
        "lineas": lineas_data,
        "total_diario": c.total_diario_con_descuento if c.total_diario_con_descuento else c.total_diario,
        "total_con_iva": c.total_con_iva,
        "fecha_inicio": c.fecha_inicio,
        "fecha_fin": c.fecha_fin,
        "dias": c.dias,
        "lugar_obra": c.lugar_obra or "",
        "personas_autorizadas": c.personas_autorizadas or "",
        "lugar_celebracion": c.lugar_celebracion or "ANDAMIOS Y DERIVADOS",
    }

    output_path = generar_contrato(contrato_data)
    return FileResponse(
        path=str(output_path),
        filename=f"Contrato_{c.folio}.docx",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


class CancelarContratoBody(BaseModel):
    password_admin: str
    motivo: Optional[str] = None


@router.post("/{contrato_id}/cancelar")
def cancelar_contrato(contrato_id: int, body: CancelarContratoBody, request: Request,
                      db: Session = Depends(get_db)):
    """Cancela un contrato. Requiere la contraseña de un usuario con rol 'admin'."""
    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    if c.estado == "cancelado":
        raise HTTPException(status_code=400, detail="El contrato ya está cancelado.")
    if c.estado == "terminado":
        raise HTTPException(status_code=400, detail="No se puede cancelar un contrato ya terminado.")

    admins = db.query(Usuario).filter(Usuario.rol == "admin", Usuario.activo == True).all()
    if not admins or not any(verify_password(body.password_admin, a.password_hash) for a in admins):
        raise HTTPException(status_code=403, detail="Clave de administrador incorrecta.")

    c.estado = "cancelado"
    c.motivo_cancelacion = body.motivo
    log_audit(db, request, "cancelar_contrato", entidad="contrato", entidad_id=c.id,
              descripcion=f"Contrato {c.folio} cancelado. Motivo: {body.motivo or '(sin motivo)'}")
    db.commit()
    db.refresh(c)

    return {"id": c.id, "folio": c.folio, "estado": c.estado, "motivo_cancelacion": c.motivo_cancelacion}


class SolicitarCancelacionBody(BaseModel):
    motivo: Optional[str] = None


@router.post("/{contrato_id}/solicitar-cancelacion", status_code=201)
def solicitar_cancelacion_contrato(contrato_id: int, body: SolicitarCancelacionBody, request: Request,
                                   db: Session = Depends(get_db)):
    """Pide cancelar un contrato sin la clave de administrador: queda pendiente
    hasta que un admin la apruebe o rechace desde el aviso del CRM."""
    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    if c.estado == "cancelado":
        raise HTTPException(status_code=400, detail="El contrato ya está cancelado.")
    if c.estado == "terminado":
        raise HTTPException(status_code=400, detail="No se puede cancelar un contrato ya terminado.")

    ya_pendiente = db.query(SolicitudCancelacion).filter(
        SolicitudCancelacion.contrato_id == contrato_id,
        SolicitudCancelacion.estado == "pendiente",
    ).first()
    if ya_pendiente:
        raise HTTPException(status_code=400, detail="Ya hay una solicitud de cancelación pendiente para este contrato.")

    user = get_session_user(request)
    solicitud = SolicitudCancelacion(
        contrato_id=contrato_id,
        motivo=body.motivo,
        solicitado_por=user["nombre"] if user else None,
    )
    db.add(solicitud)
    log_audit(db, request, "solicitar_cancelacion_contrato", entidad="contrato", entidad_id=c.id,
              descripcion=f"Solicitó cancelar el contrato {c.folio}. Motivo: {body.motivo or '(sin motivo)'}")
    db.commit()
    db.refresh(solicitud)
    return {"id": solicitud.id, "estado": solicitud.estado}


@router.post("/solicitudes-cancelacion/{solicitud_id}/aprobar")
def aprobar_solicitud_cancelacion(solicitud_id: int, request: Request,
                                  db: Session = Depends(get_db), _=Depends(require_admin)):
    s = db.query(SolicitudCancelacion).filter(SolicitudCancelacion.id == solicitud_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")
    if s.estado != "pendiente":
        raise HTTPException(status_code=400, detail="Esta solicitud ya fue resuelta.")

    c = s.contrato
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    if c.estado == "cancelado":
        raise HTTPException(status_code=400, detail="El contrato ya está cancelado.")
    if c.estado == "terminado":
        raise HTTPException(status_code=400, detail="No se puede cancelar un contrato ya terminado.")

    user = get_session_user(request)
    c.estado = "cancelado"
    c.motivo_cancelacion = s.motivo
    s.estado = "aprobada"
    s.resuelto_por = user["nombre"] if user else None
    s.fecha_resolucion = datetime.utcnow()
    log_audit(db, request, "aprobar_cancelacion_contrato", entidad="contrato", entidad_id=c.id,
              descripcion=f"Aprobó la solicitud de cancelación del contrato {c.folio}")
    db.commit()
    return {"id": s.id, "estado": s.estado, "contrato_estado": c.estado}


class RechazarSolicitudBody(BaseModel):
    motivo_rechazo: Optional[str] = None


@router.post("/solicitudes-cancelacion/{solicitud_id}/rechazar")
def rechazar_solicitud_cancelacion(solicitud_id: int, body: RechazarSolicitudBody, request: Request,
                                   db: Session = Depends(get_db), _=Depends(require_admin)):
    s = db.query(SolicitudCancelacion).filter(SolicitudCancelacion.id == solicitud_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")
    if s.estado != "pendiente":
        raise HTTPException(status_code=400, detail="Esta solicitud ya fue resuelta.")

    user = get_session_user(request)
    s.estado = "rechazada"
    s.resuelto_por = user["nombre"] if user else None
    s.fecha_resolucion = datetime.utcnow()
    s.motivo_rechazo = body.motivo_rechazo
    log_audit(db, request, "rechazar_cancelacion_contrato", entidad="contrato", entidad_id=s.contrato_id,
              descripcion=f"Rechazó la solicitud de cancelación del contrato {s.contrato.folio if s.contrato else ''}")
    db.commit()
    return {"id": s.id, "estado": s.estado}


@router.post("/{contrato_id}/marcar-con-factura")
def marcar_con_factura(contrato_id: int, request: Request, db: Session = Depends(get_db)):
    """Permite pedir factura en cualquier momento (aunque ya esté pagado o cerrado),
    sin necesidad de haberlo marcado desde la creación del contrato."""
    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    if c.con_factura:
        return {"id": c.id, "con_factura": True}
    c.con_factura = True
    log_audit(db, request, "marcar_con_factura", "contratos", contrato_id,
              "Se marcó el contrato para facturar")
    db.commit()
    return {"id": c.id, "con_factura": True}


@router.post("/calcular-totales")
def calcular_totales(data: dict):
    """Endpoint para calcular totales en tiempo real desde el frontend."""
    lineas = data.get("lineas", [])
    descuento_pct = float(data.get("descuento_pct", 0))
    dias = int(data.get("dias") or 1)
    total_diario, total_con_descuento, iva, total_con_iva = _calcular_totales(lineas, descuento_pct, dias)
    return {
        "total_diario": round(total_diario, 2),
        "total_con_descuento": round(total_con_descuento, 2),
        "iva": round(iva, 2),
        "total_con_iva": round(total_con_iva, 2),
        "importe_letra": numero_a_letra(total_con_iva),
    }


# ---------------------------------------------------------------------------
# Devolución de material
# ---------------------------------------------------------------------------

class DevolucionBody(BaseModel):
    fecha_devolucion: datetime  # ISO 8601, ej. "2026-07-06T09:30:00"


@router.get("/{contrato_id}/verificar-devolucion")
def verificar_devolucion(contrato_id: int, fecha_devolucion: str, db: Session = Depends(get_db)):
    """
    Verifica si una fecha/hora de devolución está dentro de la gracia (antes de las 10 AM
    del siguiente día hábil) sin guardar nada. Útil para mostrar preview en el formulario.
    """
    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    try:
        dt_devolucion = datetime.fromisoformat(fecha_devolucion)
    except ValueError:
        raise HTTPException(status_code=400, detail="Formato de fecha inválido. Usa ISO 8601.")
    if dt_devolucion.tzinfo is not None:
        dt_devolucion = dt_devolucion.replace(tzinfo=None)

    return calcular_devolucion(c.fecha_fin, dt_devolucion)


@router.post("/{contrato_id}/devolucion")
def registrar_devolucion(contrato_id: int, body: DevolucionBody, request: Request,
                          db: Session = Depends(get_db)):
    """
    Registra la devolución real del material y determina si se cobra día extra.
    Cambia el estado del contrato a 'terminado'.
    """
    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    if c.estado == "terminado":
        raise HTTPException(status_code=400, detail="El contrato ya fue cerrado.")

    fecha_devolucion = body.fecha_devolucion
    if fecha_devolucion.tzinfo is not None:
        fecha_devolucion = fecha_devolucion.replace(tzinfo=None)

    resultado = calcular_devolucion(c.fecha_fin, fecha_devolucion)

    c.fecha_devolucion = fecha_devolucion
    c.dia_extra_cobrado = resultado["dia_extra"]
    c.estado = "terminado"
    # El cobro real (incluyendo si cae o no dentro de la gracia de las 10am)
    # lo calcula calcular_saldo() a partir de fecha_devolucion día por día —
    # aquí ya no se modifican total_con_iva/iva/dias para evitar doble conteo.

    log_audit(db, request, "registrar_devolucion", "contrato", c.id,
              f"Devolución registrada para {c.folio}" + (" (día extra cobrado)" if resultado["dia_extra"] else ""))
    db.commit()
    db.refresh(c)

    saldo = calcular_saldo(c)
    return {
        **resultado,
        "contrato_id": c.id,
        "folio": c.folio,
        "estado": c.estado,
        "total_con_iva_final": saldo["monto_devengado"],
    }


# ─── Cargos extra ─────────────────────────────────────────────────────────────

class CargoExtraIn(BaseModel):
    concepto: str
    monto: float
    tipo: str = "otro"  # danio | reposicion | otro


@router.get("/{contrato_id}/cargos-extra")
def listar_cargos_extra(contrato_id: int, db: Session = Depends(get_db)):
    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    return [
        {"id": ce.id, "concepto": ce.concepto, "monto": ce.monto,
         "tipo": ce.tipo, "created_at": str(ce.created_at)[:10]}
        for ce in c.cargos_extra
    ]


@router.post("/{contrato_id}/cargos-extra", status_code=201)
def agregar_cargo_extra(contrato_id: int, body: CargoExtraIn, request: Request,
                        db: Session = Depends(get_db)):
    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    ce = CargoExtra(
        contrato_id=contrato_id,
        concepto=body.concepto.strip(),
        monto=round(body.monto, 2),
        tipo=body.tipo,
    )
    db.add(ce)
    log_audit(db, request, "cargo_extra", "contratos", contrato_id,
              f"Cargo extra: {body.concepto} ${body.monto:.2f}")
    db.commit()
    db.refresh(ce)
    return {"id": ce.id, "concepto": ce.concepto, "monto": ce.monto, "tipo": ce.tipo}


@router.delete("/{contrato_id}/cargos-extra/{cargo_id}")
def eliminar_cargo_extra(contrato_id: int, cargo_id: int, request: Request,
                         db: Session = Depends(get_db), _=Depends(require_admin)):
    ce = db.query(CargoExtra).filter(
        CargoExtra.id == cargo_id,
        CargoExtra.contrato_id == contrato_id,
    ).first()
    if not ce:
        raise HTTPException(status_code=404, detail="Cargo no encontrado")
    log_audit(db, request, "eliminar_cargo_extra", "contratos", contrato_id,
              f"Eliminado cargo: {ce.concepto} ${ce.monto:.2f}")
    db.delete(ce)
    db.commit()
    return {"ok": True}


# ─── Agregar material a un contrato existente ─────────────────────────────────

class LineaAgregarIn(BaseModel):
    material_id: int
    cantidad: int
    precio_unitario: float


class AgregarMaterialIn(BaseModel):
    fecha: date
    hora_salida: Optional[str] = None  # "HH:MM" — si es 17:00 o después, ese día no se cobra
    entregado_por: Optional[str] = None
    recibido_por: Optional[str] = None
    lineas: List[LineaAgregarIn]


def _siguiente_folio_remision(db: Session) -> str:
    count = db.query(NotaRemision).count() + 1
    return f"NR-{count:05d}"


@router.post("/{contrato_id}/lineas", status_code=201)
def agregar_material(contrato_id: int, data: AgregarMaterialIn, request: Request,
                      db: Session = Depends(get_db)):
    """Agrega material extra a un contrato ya activo (el cliente regresa por más).
    Cada línea agregada cobra renta solo a partir de su propia fecha de salida
    (con la misma regla de las 5pm que el contrato original), no desde el
    inicio del contrato. Genera automáticamente la nota de salida de ese
    material extra."""
    c = db.query(Contrato).filter(Contrato.id == contrato_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")
    if c.estado != "activo":
        raise HTTPException(status_code=400, detail="Solo se puede agregar material a un contrato activo")
    if not data.lineas:
        raise HTTPException(status_code=400, detail="Agrega al menos un material")

    fecha_salida_ef = fecha_inicio_efectiva(data.fecha, data.hora_salida)

    nuevas_lineas = []
    for l in data.lineas:
        if l.cantidad <= 0:
            raise HTTPException(status_code=400, detail="La cantidad debe ser mayor a cero")
        material = db.query(Material).filter(Material.id == l.material_id).first()
        if not material:
            raise HTTPException(status_code=404, detail=f"Material {l.material_id} no encontrado")
        linea = LineaContrato(
            contrato_id=contrato_id,
            material_id=l.material_id,
            cantidad=l.cantidad,
            precio_unitario=l.precio_unitario,
            total_linea=round(l.cantidad * l.precio_unitario, 2),
            fecha_salida=fecha_salida_ef,
        )
        db.add(linea)
        nuevas_lineas.append(linea)
    db.flush()

    # Recalcular los totales "de catálogo" del contrato (solo para mostrarlos;
    # el cobro real día a día lo calcula calcular_saldo()). Es una
    # aproximación cuando se agrega material a mitad de contrato: usa los
    # días totales del contrato aunque el material nuevo no estuvo todo ese
    # periodo, igual que el total mostrado al crear el contrato.
    lineas_totales = [
        {"material_id": l.material_id, "cantidad": l.cantidad, "precio_unitario": l.precio_unitario}
        for l in c.lineas
    ]
    total_diario, total_con_descuento, iva, total_con_iva = _calcular_totales(
        lineas_totales, c.descuento_pct, c.dias
    )
    c.total_diario = total_diario
    c.total_diario_con_descuento = total_con_descuento
    c.iva = iva
    c.total_con_iva = total_con_iva

    folio = _siguiente_folio_remision(db)
    nota = NotaRemision(
        folio=folio,
        contrato_id=contrato_id,
        tipo="entrega",
        fecha=data.fecha,
        hora=data.hora_salida,
        lugar_obra=c.lugar_obra,
        entregado_por=data.entregado_por,
        recibido_por=data.recibido_por,
        observaciones="Material adicional agregado al contrato",
    )
    db.add(nota)
    db.flush()
    for linea in nuevas_lineas:
        db.add(LineaNotaRemision(
            nota_id=nota.id,
            material_id=linea.material_id,
            cantidad=linea.cantidad,
            estado_material="bueno",
        ))

    log_audit(db, request, "agregar_material_contrato", "contrato", contrato_id,
              f"Material extra agregado a {c.folio}: {len(nuevas_lineas)} línea(s), nota {folio}")
    db.commit()

    return {
        "ok": True,
        "nota_id": nota.id,
        "nota_folio": nota.folio,
        "lineas_agregadas": len(nuevas_lineas),
        "fecha_salida": str(fecha_salida_ef),
    }
