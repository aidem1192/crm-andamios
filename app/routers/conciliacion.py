from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
from datetime import date

from app.database import get_db, CuentaFinanciera, Conciliacion
from app.services.conciliacion import calcular_saldo_cuenta
from app.auth import require_conciliacion_access, log_audit, get_session_user

router = APIRouter(prefix="/api/conciliacion", tags=["conciliacion"])

CUENTAS_VALIDAS = ("banco", "caja")


def _validar_cuenta(cuenta: str):
    if cuenta not in CUENTAS_VALIDAS:
        raise HTTPException(status_code=400, detail="Cuenta inválida: debe ser 'banco' o 'caja'")


@router.get("/cuentas")
def listar_cuentas(db: Session = Depends(get_db)):
    """Config de cada cuenta (saldo inicial) + su saldo registrado a hoy, de un vistazo."""
    hoy = date.today()
    out = []
    for tipo in CUENTAS_VALIDAS:
        c = db.query(CuentaFinanciera).filter(CuentaFinanciera.tipo == tipo).first()
        saldo = calcular_saldo_cuenta(db, tipo, hoy)
        out.append({
            "tipo": tipo,
            "nombre": c.nombre if c else tipo.capitalize(),
            "saldo_inicial": (c.saldo_inicial or 0.0) if c else 0.0,
            "fecha_saldo_inicial": str(c.fecha_saldo_inicial) if c and c.fecha_saldo_inicial else None,
            "saldo_registrado_hoy": saldo["saldo_registrado"],
        })
    return out


class CuentaUpdate(BaseModel):
    saldo_inicial: float
    fecha_saldo_inicial: date


@router.put("/cuentas/{tipo}")
def actualizar_cuenta(tipo: str, data: CuentaUpdate, request: Request, db: Session = Depends(get_db)):
    _validar_cuenta(tipo)
    require_conciliacion_access(request)
    c = db.query(CuentaFinanciera).filter(CuentaFinanciera.tipo == tipo).first()
    if not c:
        c = CuentaFinanciera(tipo=tipo, nombre=tipo.capitalize())
        db.add(c)
    c.saldo_inicial = data.saldo_inicial
    c.fecha_saldo_inicial = data.fecha_saldo_inicial
    log_audit(db, request, "editar_saldo_inicial", "cuenta_financiera", None,
              f"Saldo inicial de {tipo}: ${data.saldo_inicial:.2f} desde {data.fecha_saldo_inicial}")
    db.commit()
    return {"ok": True}


@router.get("/saldo")
def obtener_saldo(cuenta: str, hasta: Optional[str] = None, db: Session = Depends(get_db)):
    _validar_cuenta(cuenta)
    fecha_hasta = date.fromisoformat(hasta) if hasta else date.today()
    return calcular_saldo_cuenta(db, cuenta, fecha_hasta)


class ConciliacionIn(BaseModel):
    cuenta: str
    fecha_corte: date
    saldo_real: float
    notas: Optional[str] = None


@router.post("", status_code=201)
def crear_conciliacion(data: ConciliacionIn, request: Request, db: Session = Depends(get_db)):
    _validar_cuenta(data.cuenta)
    require_conciliacion_access(request)
    saldo = calcular_saldo_cuenta(db, data.cuenta, data.fecha_corte)
    user = get_session_user(request)
    conc = Conciliacion(
        cuenta=data.cuenta,
        fecha_corte=data.fecha_corte,
        saldo_registrado=saldo["saldo_registrado"],
        saldo_real=data.saldo_real,
        diferencia=round(data.saldo_real - saldo["saldo_registrado"], 2),
        notas=data.notas,
        hecho_por=user["nombre"] if user else None,
    )
    db.add(conc)
    log_audit(db, request, "conciliar_cuenta", "conciliacion", None,
              f"Conciliación {data.cuenta} al {data.fecha_corte}: registrado ${saldo['saldo_registrado']:.2f}, "
              f"real ${data.saldo_real:.2f}, diferencia ${conc.diferencia:.2f}")
    db.commit()
    db.refresh(conc)
    return _dict_conciliacion(conc)


@router.get("")
def listar_conciliaciones(cuenta: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(Conciliacion)
    if cuenta:
        _validar_cuenta(cuenta)
        q = q.filter(Conciliacion.cuenta == cuenta)
    rows = q.order_by(Conciliacion.fecha_corte.desc(), Conciliacion.id.desc()).limit(100).all()
    return [_dict_conciliacion(c) for c in rows]


@router.delete("/{conciliacion_id}")
def eliminar_conciliacion(conciliacion_id: int, request: Request,
                           db: Session = Depends(get_db), _=Depends(require_conciliacion_access)):
    c = db.query(Conciliacion).filter(Conciliacion.id == conciliacion_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Conciliación no encontrada")
    log_audit(db, request, "eliminar_conciliacion", "conciliacion", conciliacion_id,
              f"Eliminada conciliación de {c.cuenta} al {c.fecha_corte}")
    db.delete(c)
    db.commit()
    return {"ok": True}


def _dict_conciliacion(c: Conciliacion) -> dict:
    return {
        "id": c.id,
        "cuenta": c.cuenta,
        "fecha_corte": str(c.fecha_corte),
        "saldo_registrado": c.saldo_registrado,
        "saldo_real": c.saldo_real,
        "diferencia": c.diferencia,
        "notas": c.notas or "",
        "hecho_por": c.hecho_por or "",
        "created_at": str(c.created_at),
    }
