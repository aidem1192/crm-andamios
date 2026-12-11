from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional, List
from datetime import date, datetime
from app.database import get_db, NotaRemision, LineaNotaRemision, Contrato, LineaContrato, Material
from app.auth import log_audit

router = APIRouter(prefix="/api/notas-remision", tags=["notas-remision"])


class LineaNotaSchema(BaseModel):
    material_id: int
    cantidad: int
    estado_material: str = "bueno"


class NotaRemisionCreate(BaseModel):
    contrato_id: int
    tipo: str  # entrega | devolucion
    fecha: date
    hora: Optional[str] = None  # "HH:MM" — para la gracia de las 10am en devoluciones
    entregado_por: Optional[str] = None
    recibido_por: Optional[str] = None
    observaciones: Optional[str] = None
    lineas: List[LineaNotaSchema]


def _siguiente_folio(db: Session) -> str:
    count = db.query(NotaRemision).count() + 1
    return f"NR-{count:05d}"


@router.get("")
def listar_notas(contrato_id: Optional[int] = None, db: Session = Depends(get_db)):
    query = db.query(NotaRemision).order_by(NotaRemision.created_at.desc())
    if contrato_id:
        query = query.filter(NotaRemision.contrato_id == contrato_id)
    notas = query.all()
    return [{
        "id": n.id,
        "folio": n.folio,
        "contrato_id": n.contrato_id,
        "contrato_folio": n.contrato.folio if n.contrato else "",
        "tipo": n.tipo,
        "fecha": str(n.fecha),
        "hora": n.hora,
        "entregado_por": n.entregado_por,
        "recibido_por": n.recibido_por,
        "lineas": [{
            "material_id": l.material_id,
            "material_nombre": l.material.nombre if l.material else "",
            "cantidad": l.cantidad,
            "estado_material": l.estado_material,
        } for l in n.lineas],
    } for n in notas]


@router.get("/{nota_id}")
def obtener_nota(nota_id: int, db: Session = Depends(get_db)):
    n = db.query(NotaRemision).filter(NotaRemision.id == nota_id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Nota de remisión no encontrada")
    return {
        "id": n.id,
        "folio": n.folio,
        "contrato_id": n.contrato_id,
        "contrato_folio": n.contrato.folio if n.contrato else "",
        "tipo": n.tipo,
        "fecha": str(n.fecha),
        "hora": n.hora,
        "lugar_obra": n.lugar_obra,
        "entregado_por": n.entregado_por,
        "recibido_por": n.recibido_por,
        "observaciones": n.observaciones,
        "lineas": [{
            "material_id": l.material_id,
            "material_nombre": l.material.nombre if l.material else "",
            "cantidad": l.cantidad,
            "estado_material": l.estado_material,
        } for l in n.lineas],
    }


@router.post("", status_code=201)
def crear_nota(data: NotaRemisionCreate, request: Request, db: Session = Depends(get_db)):
    if data.tipo not in ("entrega", "devolucion", "salida"):
        raise HTTPException(status_code=400, detail="Tipo debe ser 'entrega' o 'devolucion'")

    contrato = db.query(Contrato).filter(Contrato.id == data.contrato_id).first()
    if not contrato:
        raise HTTPException(status_code=404, detail="Contrato no encontrado")

    if not data.lineas:
        raise HTTPException(status_code=400, detail="La nota debe tener al menos una línea de material")

    for l in data.lineas:
        if not db.query(Material).filter(Material.id == l.material_id).first():
            raise HTTPException(status_code=404, detail=f"Material {l.material_id} no encontrado")

    folio = _siguiente_folio(db)
    nota = NotaRemision(
        folio=folio,
        contrato_id=data.contrato_id,
        tipo=data.tipo,
        fecha=data.fecha,
        hora=data.hora,
        lugar_obra=contrato.lugar_obra,
        entregado_por=data.entregado_por,
        recibido_por=data.recibido_por,
        observaciones=data.observaciones,
    )
    db.add(nota)
    db.flush()

    for l in data.lineas:
        db.add(LineaNotaRemision(
            nota_id=nota.id,
            material_id=l.material_id,
            cantidad=l.cantidad,
            estado_material=l.estado_material,
        ))

    # Si es devolución, actualizar cantidad_devuelta por línea de contrato.
    # Un mismo material puede tener varias líneas (la original + material
    # agregado después) — se reparte lo devuelto contra la más antigua
    # primero (FIFO), igual que lo factura calcular_saldo().
    if data.tipo == "devolucion":
        for l in data.lineas:
            lineas_material = sorted(
                db.query(LineaContrato).filter(
                    LineaContrato.contrato_id == data.contrato_id,
                    LineaContrato.material_id == l.material_id,
                ).all(),
                key=lambda lc: (lc.fecha_salida or contrato.fecha_inicio, lc.id),
            )
            restante = l.cantidad
            for lc in lineas_material:
                if restante <= 0:
                    break
                disponible = lc.cantidad - (lc.cantidad_devuelta or 0)
                if disponible <= 0:
                    continue
                tomar = min(disponible, restante)
                lc.cantidad_devuelta = (lc.cantidad_devuelta or 0) + tomar
                restante -= tomar

        # Verificar si todo fue devuelto
        lineas_contrato = db.query(LineaContrato).filter(
            LineaContrato.contrato_id == data.contrato_id
        ).all()
        todo_devuelto = all((lc.cantidad_devuelta or 0) >= lc.cantidad for lc in lineas_contrato)

        if todo_devuelto and contrato.estado == "activo":
            contrato.estado = "terminado"
            contrato.fecha_devolucion = datetime.utcnow()

    log_audit(db, request, "crear_nota_remision", "nota_remision", nota.id,
              f"Nota {nota.folio} ({data.tipo}) para contrato {contrato.folio}")
    db.commit()
    db.refresh(nota)
    return {"id": nota.id, "folio": nota.folio}


@router.get("/{nota_id}/pdf")
def descargar_nota_pdf(nota_id: int, db: Session = Depends(get_db)):
    from app.services.generar_nota_remision import generar_nota_remision

    n = db.query(NotaRemision).filter(NotaRemision.id == nota_id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Nota de remisión no encontrada")

    lineas_data = [{
        "material": l.material.nombre if l.material else "",
        "cantidad": l.cantidad,
        "estado_material": l.estado_material,
    } for l in n.lineas]

    data = {
        "folio": n.folio,
        "tipo": n.tipo,
        "fecha": n.fecha,
        "contrato_folio": n.contrato.folio if n.contrato else "",
        "cliente_nombre": n.contrato.cliente.nombre if n.contrato and n.contrato.cliente else "",
        "lugar_obra": n.lugar_obra,
        "entregado_por": n.entregado_por or "",
        "recibido_por": n.recibido_por or "",
        "observaciones": n.observaciones,
        "lineas": lineas_data,
    }

    output_path = generar_nota_remision(data)
    return FileResponse(
        path=str(output_path),
        filename=f"NotaRemision_{n.folio}.pdf",
        media_type="application/pdf",
        content_disposition_type="inline",
    )


@router.get("/{nota_id}/pdf-papel")
def descargar_nota_pdf_papel(nota_id: int, db: Session = Depends(get_db)):
    """PDF con solo el texto variable, calibrado para imprimir directo sobre el
    papel preimpreso foliado (media carta). Mismo layout para entrega y devolución."""
    from app.services.generar_nota_papel import generar_nota_papel

    n = db.query(NotaRemision).filter(NotaRemision.id == nota_id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Nota de remisión no encontrada")

    lineas_data = [{
        "material": l.material.nombre if l.material else "",
        "cantidad": l.cantidad,
    } for l in n.lineas]

    data = {
        "folio": n.folio,
        "fecha": n.fecha,
        "contrato_folio": n.contrato.folio if n.contrato else "",
        "cliente_nombre": n.contrato.cliente.nombre if n.contrato and n.contrato.cliente else "",
        "direccion": n.contrato.cliente.domicilio if n.contrato and n.contrato.cliente else "",
        "telefono": n.contrato.cliente.telefono if n.contrato and n.contrato.cliente else "",
        "lugar_obra": n.lugar_obra,
        "lineas": lineas_data,
    }

    output_path = generar_nota_papel(data)
    return FileResponse(
        path=str(output_path),
        filename=f"NotaPapel_{n.folio}.pdf",
        media_type="application/pdf",
        content_disposition_type="inline",
    )
