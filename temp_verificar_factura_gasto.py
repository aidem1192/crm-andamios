"""Script temporal: verifica, llamando directamente a las funciones de los
routers ya desplegados (mismo codigo que atiende las peticiones reales),
que 'solicitar factura' en contratos y 'editar gasto' siguen funcionando
correctamente. Crea sus propios datos de prueba temporales y los borra al
final, sin tocar datos reales."""
from datetime import date  # run
from fastapi import HTTPException
from app.database import SessionLocal, Usuario, Cliente, Contrato, LineaContrato, Material, Gasto
from app.routers.contratos import marcar_con_factura, obtener_contrato
from app.routers.gastos import actualizar as actualizar_gasto, GastoIn
from app.auth import require_admin


class FakeClient:
    host = "127.0.0.1"


class FakeRequest:
    def __init__(self, user=None):
        self.session = {"user": user} if user else {}
        self.client = FakeClient()


ok = True
db = SessionLocal()
try:
    cliente = Cliente(nombre="QA Verif Cliente Temporal", telefono="0000000000")
    db.add(cliente)
    db.flush()
    material = db.query(Material).first()
    contrato = Contrato(
        folio="QA-VERIF-001", cliente_id=cliente.id,
        fecha_inicio=date(2026, 12, 1), fecha_fin=date(2026, 12, 3), dias=3,
        total_diario=10.0, total_diario_con_descuento=10.0, iva=4.14, total_con_iva=30.0,
        con_factura=False, estado="activo",
    )
    db.add(contrato)
    db.flush()
    db.add(LineaContrato(contrato_id=contrato.id, material_id=material.id,
                          cantidad=1, precio_unitario=10.0, total_linea=10.0))
    gasto = Gasto(fecha=date(2026, 12, 17), concepto="prueba qa verif", monto=99.0,
                  categoria="otros", metodo_pago="efectivo",
                  a_quien_se_le_pago="QA Verif", quien_recibe="QA Verif", hecho_por="QA Verif")
    db.add(gasto)
    db.commit()
    contrato_id, gasto_id, cliente_id = contrato.id, gasto.id, cliente.id
    print(f"setup OK: contrato_id={contrato_id} gasto_id={gasto_id}")
finally:
    db.close()

admin_req = FakeRequest(user={"id": 1, "nombre": "QA Verif", "rol": "admin"})
user_req = FakeRequest(user={"id": 2, "nombre": "QA No Admin", "rol": "operador"})
anon_req = FakeRequest()

db = SessionLocal()
try:
    # --- test 1: marcar con factura ---
    res = marcar_con_factura(contrato_id, anon_req, db)
    print("marcar_con_factura ->", res)
    if res.get("con_factura") is not True:
        ok = False
        print("FALLO: marcar_con_factura no devolvio con_factura=True")

    c_dict = obtener_contrato(contrato_id, db)
    print("obtener_contrato.con_factura ->", c_dict.get("con_factura"))
    if c_dict.get("con_factura") is not True:
        ok = False
        print("FALLO: con_factura no quedo guardado en el contrato")

    # --- test 2: editar gasto rechazado sin admin ---
    try:
        require_admin(user_req)
        ok = False
        print("FALLO: require_admin no rechazo a un usuario no-admin")
    except HTTPException as e:
        print("require_admin rechazo correctamente a no-admin:", e.status_code)

    # --- test 3: editar gasto como admin ---
    body = GastoIn(
        fecha=date(2026, 12, 17), concepto="prueba qa verif EDITADO", monto=150.0,
        categoria="otros", metodo_pago="efectivo", a_quien_se_le_pago="QA Verif Editado",
    )
    res2 = actualizar_gasto(gasto_id, body, admin_req, db, _=require_admin(admin_req))
    print("actualizar_gasto ->", res2)
    if res2.get("concepto") != "prueba qa verif EDITADO" or res2.get("monto") != 150.0:
        ok = False
        print("FALLO: editar gasto no guardo los cambios correctamente")

    # --- test 4: editar gasto con monto invalido debe rechazar ---
    try:
        body_malo = GastoIn(
            fecha=date(2026, 12, 17), concepto="x", monto=0, a_quien_se_le_pago="y",
        )
        actualizar_gasto(gasto_id, body_malo, admin_req, db, _=require_admin(admin_req))
        ok = False
        print("FALLO: no rechazo un monto invalido")
    except HTTPException as e:
        print("Rechazo correctamente monto invalido:", e.status_code, e.detail)

    print("=== RESULTADO FINAL:", "OK - TODO FUNCIONA" if ok else "FALLO - REVISAR", "===")
finally:
    db.query(Gasto).filter(Gasto.id == gasto_id).delete()
    db.query(LineaContrato).filter(LineaContrato.contrato_id == contrato_id).delete()
    db.query(Contrato).filter(Contrato.id == contrato_id).delete()
    db.query(Cliente).filter(Cliente.id == cliente_id).delete()
    db.commit()
    db.close()
    print("cleanup OK: datos de prueba borrados")
