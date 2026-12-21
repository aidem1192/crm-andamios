"""Helpers de autenticación, sesión y auditoría."""
from fastapi import Request, HTTPException
from sqlalchemy.orm import Session
from app.database import AuditLog
import bcrypt


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode(), hashed.encode())
    except Exception:
        return False


def get_session_user(request: Request) -> dict | None:
    """Retorna el dict del usuario en sesión, o None si no hay sesión activa."""
    return request.session.get("user")


def require_auth(request: Request):
    """Lanza redirect a /login si no hay sesión. Usar en page handlers."""
    user = get_session_user(request)
    if not user:
        raise _AuthRedirect()
    return user


class _AuthRedirect(Exception):
    pass


def require_admin(request: Request):
    """Lanza 403 si el usuario en sesión no es admin. Usar como Depends en
    endpoints que editan o eliminan registros ya existentes."""
    user = get_session_user(request)
    if not user or user.get("rol") != "admin":
        raise HTTPException(status_code=403, detail="Solo el administrador puede realizar esta acción")


# Conciliación de cuentas: acceso restringido a estos usuarios específicos
# (no por rol — Diana es operador pero tiene permiso aquí; Claudia, también
# operador, no lo tiene). Usernames tal como están en la base de datos.
CONCILIACION_USERNAMES_PERMITIDOS = {"ADMIN", "MARTHAG", "DIANA"}


def require_conciliacion_access(request: Request):
    """Lanza 403 si el usuario en sesión no está autorizado a modificar o
    capturar información de Conciliación de cuentas (ver
    CONCILIACION_USERNAMES_PERMITIDOS)."""
    user = get_session_user(request)
    if not user or (user.get("username") or "").upper() not in CONCILIACION_USERNAMES_PERMITIDOS:
        raise HTTPException(status_code=403,
                            detail="No tienes permiso para modificar Conciliación de cuentas")


def log_audit(db: Session, request: Request, accion: str,
              entidad: str = None, entidad_id: int = None, descripcion: str = None):
    """Registra una entrada en el audit log. No lanza excepciones."""
    try:
        user = get_session_user(request)
        ip = request.client.host if request.client else "—"
        entry = AuditLog(
            usuario_id=user["id"] if user else None,
            usuario_nombre=user["nombre"] if user else "Sistema",
            accion=accion,
            entidad=entidad,
            entidad_id=entidad_id,
            descripcion=descripcion,
            ip=ip,
        )
        db.add(entry)
        db.flush()   # no hace commit — el caller decide
    except Exception:
        pass   # el log nunca debe romper una operación
