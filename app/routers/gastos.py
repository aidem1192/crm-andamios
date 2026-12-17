from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
from datetime import date
from app.database import get_db, Gasto, GrupoGasto
from app.auth import require_admin, log_audit, get_session_user

router = APIRouter(prefix="/api/gastos", tags=["gastos"])

CATEGORIAS = ["combustible", "mantenimiento", "nomina", "renta_local", "servicios",
              "materiales", "transporte", "administrativo", "otros"]

METODOS = ["efectivo", "transferencia", "tarjeta", "cheque"]


class GastoIn(BaseModel):
    fecha: date
    concepto: str
    monto: float
    categoria: str = "otros"
    metodo_pago: str = "efectivo"
    referencia: Optional[str] = None
    notas: Optional[str] = None
    a_quien_se_le_pago: str
    quien_recibe: Optional[str] = None
    factura_no: Optional[str] = None


@router.get("")
def listar(db: Session = Depends(get_db)):
    rows = db.query(Gasto).order_by(Gasto.fecha.desc(), Gasto.id.desc()).all()
    return [_dict(g) for g in rows]


@router.post("", status_code=201)
def crear(data: GastoIn, request: Request, db: Session = Depends(get_db)):
    if data.monto <= 0:
        raise HTTPException(400, "El monto debe ser mayor a cero")
    if not data.a_quien_se_le_pago.strip():
        raise HTTPException(400, "Falta indicar a quién se le pagó")
    user = get_session_user(request)
    g = Gasto(
        fecha=data.fecha,
        concepto=data.concepto,
        monto=data.monto,
        categoria=data.categoria,
        metodo_pago=data.metodo_pago,
        referencia=data.referencia,
        notas=data.notas,
        a_quien_se_le_pago=data.a_quien_se_le_pago.strip(),
        quien_recibe=(data.quien_recibe or data.a_quien_se_le_pago).strip(),
        factura_no=data.factura_no,
        hecho_por=user["nombre"] if user else None,
    )
    db.add(g)
    db.flush()
    log_audit(db, request, "crear_gasto", "gasto", g.id, f"Gasto registrado: {g.concepto} ${g.monto:.2f}")
    db.commit()
    db.refresh(g)
    return _dict(g)


@router.put("/{gasto_id}")
def actualizar(gasto_id: int, data: GastoIn, request: Request,
               db: Session = Depends(get_db), _=Depends(require_admin)):
    g = db.query(Gasto).filter(Gasto.id == gasto_id).first()
    if not g:
        raise HTTPException(404, "Gasto no encontrado")
    if data.monto <= 0:
        raise HTTPException(400, "El monto debe ser mayor a cero")
    if not data.a_quien_se_le_pago.strip():
        raise HTTPException(400, "Falta indicar a quién se le pagó")
    g.fecha = data.fecha
    g.concepto = data.concepto
    g.monto = data.monto
    g.categoria = data.categoria
    g.metodo_pago = data.metodo_pago
    g.referencia = data.referencia
    g.notas = data.notas
    g.a_quien_se_le_pago = data.a_quien_se_le_pago.strip()
    g.quien_recibe = (data.quien_recibe or data.a_quien_se_le_pago).strip()
    g.factura_no = data.factura_no
    log_audit(db, request, "editar_gasto", "gasto", gasto_id, f"Gasto editado: {g.concepto} ${g.monto:.2f}")
    db.commit()
    db.refresh(g)
    return _dict(g)


def _siguiente_folio_grupo(db: Session) -> str:
    count = db.query(GrupoGasto).count() + 1
    return f"GRP-{count:05d}"


class AgruparBody(BaseModel):
    gasto_ids: list[int]
    a_quien_se_le_pago: str
    quien_recibe: Optional[str] = None
    factura_no: Optional[str] = None
    fecha: Optional[date] = None


@router.post("/agrupar", status_code=201)
def agrupar_gastos(data: AgruparBody, request: Request, db: Session = Depends(get_db)):
    """Junta varios gastos sueltos ya guardados (ej. cargadas de gasolina del
    mes) bajo una sola factura/Cheque Póliza final."""
    if len(data.gasto_ids) < 2:
        raise HTTPException(400, "Selecciona al menos 2 gastos para agrupar")
    if not data.a_quien_se_le_pago.strip():
        raise HTTPException(400, "Falta indicar a quién se le pagó")

    gastos = db.query(Gasto).filter(Gasto.id.in_(data.gasto_ids)).all()
    if len(gastos) != len(set(data.gasto_ids)):
        raise HTTPException(404, "Uno o más gastos no se encontraron")
    ya_agrupados = [g.id for g in gastos if g.grupo_id is not None]
    if ya_agrupados:
        raise HTTPException(400, f"El/los gasto(s) {ya_agrupados} ya pertenecen a otra póliza")

    user = get_session_user(request)
    grupo = GrupoGasto(
        folio=_siguiente_folio_grupo(db),
        fecha=data.fecha or date.today(),
        a_quien_se_le_pago=data.a_quien_se_le_pago.strip(),
        quien_recibe=(data.quien_recibe or data.a_quien_se_le_pago).strip(),
        factura_no=data.factura_no,
        hecho_por=user["nombre"] if user else None,
    )
    db.add(grupo)
    db.flush()
    for g in gastos:
        g.grupo_id = grupo.id
    log_audit(db, request, "agrupar_gastos", "grupo_gasto", grupo.id,
              f"Agrupó {len(gastos)} gastos (${sum(g.monto for g in gastos):.2f}) en póliza {grupo.folio}")
    db.commit()
    db.refresh(grupo)
    return _dict_grupo(grupo)


@router.get("/grupos")
def listar_grupos(db: Session = Depends(get_db)):
    grupos = db.query(GrupoGasto).order_by(GrupoGasto.fecha.desc(), GrupoGasto.id.desc()).all()
    return [_dict_grupo(g) for g in grupos]


@router.get("/grupos/{grupo_id}/gasto-papel")
def descargar_grupo_gasto_papel(grupo_id: int, db: Session = Depends(get_db)):
    from app.services.generar_gasto_papel import generar_gasto_papel

    grupo = db.query(GrupoGasto).filter(GrupoGasto.id == grupo_id).first()
    if not grupo:
        raise HTTPException(404, "Póliza no encontrada")

    monto_total = sum(g.monto for g in grupo.gastos)
    conceptos = ", ".join(g.concepto for g in grupo.gastos)
    data = {
        "gasto_id": grupo.folio,
        "fecha": grupo.fecha,
        "monto": monto_total,
        "concepto": f"Varios ({len(grupo.gastos)}): {conceptos}",
        "a_quien_se_le_pago": grupo.a_quien_se_le_pago or "",
        "quien_recibe": grupo.quien_recibe or grupo.a_quien_se_le_pago or "",
        "factura_no": grupo.factura_no or "",
        "hecho_por": grupo.hecho_por or "",
    }
    output_path = generar_gasto_papel(data)
    return FileResponse(
        path=str(output_path),
        filename=f"ChequePoliza_{grupo.folio}_papel.pdf",
        media_type="application/pdf",
        content_disposition_type="inline",
    )


@router.delete("/grupos/{grupo_id}")
def desagrupar_gastos(grupo_id: int, request: Request,
                       db: Session = Depends(get_db), _=Depends(require_admin)):
    grupo = db.query(GrupoGasto).filter(GrupoGasto.id == grupo_id).first()
    if not grupo:
        raise HTTPException(404, "Póliza no encontrada")
    for g in grupo.gastos:
        g.grupo_id = None
    log_audit(db, request, "desagrupar_gastos", "grupo_gasto", grupo_id,
              f"Deshizo la póliza {grupo.folio}, los gastos vuelven a quedar sueltos")
    db.delete(grupo)
    db.commit()
    return {"ok": True}


@router.get("/{gasto_id}/gasto-papel")
def descargar_gasto_papel(gasto_id: int, db: Session = Depends(get_db)):
    from app.services.generar_gasto_papel import generar_gasto_papel

    g = db.query(Gasto).filter(Gasto.id == gasto_id).first()
    if not g:
        raise HTTPException(404, "Gasto no encontrado")

    data = {
        "gasto_id": g.id,
        "fecha": g.fecha,
        "monto": g.monto,
        "concepto": g.concepto,
        "a_quien_se_le_pago": g.a_quien_se_le_pago or "",
        "quien_recibe": g.quien_recibe or g.a_quien_se_le_pago or "",
        "factura_no": g.factura_no or "",
        "hecho_por": g.hecho_por or "",
    }
    output_path = generar_gasto_papel(data)
    return FileResponse(
        path=str(output_path),
        filename=f"ChequePoliza_Gasto{g.id}_papel.pdf",
        media_type="application/pdf",
        content_disposition_type="inline",
    )


@router.delete("/{gasto_id}")
def eliminar(gasto_id: int, request: Request,
             db: Session = Depends(get_db), _=Depends(require_admin)):
    g = db.query(Gasto).filter(Gasto.id == gasto_id).first()
    if not g:
        raise HTTPException(404, "Gasto no encontrado")
    log_audit(db, request, "eliminar_gasto", "gasto", gasto_id, f"Gasto eliminado: {g.concepto} ${g.monto:.2f}")
    db.delete(g)
    db.commit()
    return {"ok": True}


def _dict(g: Gasto) -> dict:
    return {
        "id": g.id,
        "fecha": str(g.fecha),
        "concepto": g.concepto,
        "monto": g.monto,
        "categoria": g.categoria,
        "metodo_pago": g.metodo_pago,
        "referencia": g.referencia or "",
        "notas": g.notas or "",
        "a_quien_se_le_pago": g.a_quien_se_le_pago or "",
        "quien_recibe": g.quien_recibe or "",
        "factura_no": g.factura_no or "",
        "hecho_por": g.hecho_por or "",
        "grupo_id": g.grupo_id,
        "grupo_folio": g.grupo.folio if g.grupo else None,
        "created_at": str(g.created_at),
    }


def _dict_grupo(grupo: GrupoGasto) -> dict:
    gastos = grupo.gastos
    return {
        "id": grupo.id,
        "folio": grupo.folio,
        "fecha": str(grupo.fecha),
        "a_quien_se_le_pago": grupo.a_quien_se_le_pago or "",
        "quien_recibe": grupo.quien_recibe or "",
        "factura_no": grupo.factura_no or "",
        "hecho_por": grupo.hecho_por or "",
        "monto_total": round(sum(g.monto for g in gastos), 2),
        "cantidad_gastos": len(gastos),
        "gastos": [{"id": g.id, "fecha": str(g.fecha), "concepto": g.concepto, "monto": g.monto} for g in gastos],
        "created_at": str(grupo.created_at),
    }
