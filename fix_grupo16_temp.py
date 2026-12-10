from datetime import date
from app.database import SessionLocal, Contrato, LineaContrato, Cliente, Material
from app.routers.contratos import _calcular_totales, _siguiente_folio

db = SessionLocal()

cliente = db.query(Cliente).filter(Cliente.nombre.ilike("Jesús Alfredo Rascón Rodríguez")).first()
material = db.query(Material).filter(Material.id == 11).first()  # PUNTAL METALICO (canonico)
print(f"cliente={cliente.nombre if cliente else None} material={material.nombre if material else None}")

fecha_ini = date.fromisoformat("2026-11-25")
fecha_fin = date.fromisoformat("2026-12-09")
dias = (fecha_fin - fecha_ini).days + 1
cantidad = 5
precio_unitario = 11.0

ya_existe = db.query(Contrato).filter(
    Contrato.cliente_id == cliente.id,
    Contrato.fecha_inicio == fecha_ini,
    Contrato.fecha_fin == fecha_fin,
).first()
if ya_existe:
    print(f"ya existe un contrato igual ({ya_existe.folio}), no se crea de nuevo")
else:
    lineas_data = [{"material_id": material.id, "cantidad": cantidad, "precio_unitario": precio_unitario}]
    total_diario, total_con_descuento, iva, total_con_iva = _calcular_totales(lineas_data, 0)
    contrato = Contrato(
        folio=_siguiente_folio(db),
        cliente_id=cliente.id,
        fecha_inicio=fecha_ini,
        fecha_fin=fecha_fin,
        dias=dias,
        lugar_obra="Calle Llanura Durazno #2154, Fraccionamiento Monteverde",
        total_diario=total_diario,
        descuento_pct=0,
        descuento_autorizado=False,
        total_diario_con_descuento=total_con_descuento,
        iva=iva,
        total_con_iva=total_con_iva,
        incluye_iva=True,
        con_factura=False,
        estado="activo",
        notas="Contrato migrado del sistema interior",
    )
    db.add(contrato)
    db.flush()
    db.add(LineaContrato(
        contrato_id=contrato.id, material_id=material.id, cantidad=cantidad,
        precio_unitario=precio_unitario, total_linea=cantidad * precio_unitario,
        fecha_salida=fecha_ini,
    ))
    db.commit()
    print(f"OK: contrato {contrato.folio} creado para grupo 16")

db.close()
# trigger rebuild con startCommand temporal
