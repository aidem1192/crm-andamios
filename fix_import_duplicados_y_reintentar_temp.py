from datetime import date, datetime
from pathlib import Path

from app.database import SessionLocal, Contrato, LineaContrato, Cliente, Material, EventoAgenda
from app.services import excel_io
from app.routers.contratos import _calcular_totales, _siguiente_folio

ARCHIVO = Path(__file__).parent / "contratos_import_temp.xlsx"

db = SessionLocal()

# 1) Quitar los duplicados creados por la corrida doble (grupos 23 y 26 ya quedaron
#    bien como ADN-00001 y ADN-00002; ADN-00003/ADN-00004 son copias exactas de esos).
for folio in ["ADN-00003", "ADN-00004"]:
    c = db.query(Contrato).filter(Contrato.folio == folio).first()
    if c:
        for e in db.query(EventoAgenda).filter(EventoAgenda.contrato_id == c.id).all():
            db.delete(e)
        print(f"borrando duplicado {folio} (id={c.id})")
        db.delete(c)
    else:
        print(f"{folio}: no encontrado (ok si ya no existia)")
db.commit()

# 2) Crear los clientes que faltan (solo nombre; el usuario completa telefono/domicilio despues)
nombres_faltantes = [
    "Mayra Valderrama Durán", "Walter Castillo Duarte", "Luis Ángel Leal Muñoz",
    "Eduardo Lucero Hernández", "Jennifer Medina Hidalgo", "Alexandro Humberto Moure Mesa",
    "Fernando Maldonado Prieto", "Muebles y Manufacturas", "Gustavo Antonio Nájera Iribarren",
    "Miguel Ramírez Fernández", "Pedro Robles Márquez", "Jesús Alfredo Rascón Rodríguez",
    "Mario Ramírez Cervantes", "Humaro Ernesto Sandoval Corral", "Jesús Carlos Sáenz Saldaña",
    "Luis Fernando Torres Torres", "Alejandro Vega Rodríguez", "Alberto Arujo Gámez",
    "Carlos Iván Martínez Romero", "Ángel Iván Robledo Pérez", "Jesús José Morales Rosales",
    "Gilberto Loyola Castillo", "José Manuel Legarda Zavala",
]
creados_clientes = 0
for nombre in nombres_faltantes:
    existente = db.query(Cliente).filter(Cliente.nombre.ilike(nombre)).first()
    if existente:
        print(f"cliente ya existe, se omite: {nombre}")
        continue
    db.add(Cliente(nombre=nombre))
    creados_clientes += 1
    print(f"cliente creado: {nombre}")
db.commit()
print(f"=== {creados_clientes} clientes nuevos creados ===")

# 3) Reintentar la importacion de contratos, SOLO para los grupos que fallaron antes
#    (se excluyen 23 y 26, que ya quedaron bien como ADN-00001/ADN-00002)
GRUPOS_YA_IMPORTADOS = {"23", "26"}

contenido = ARCHIVO.read_bytes()
filas = excel_io.leer_filas(contenido)

grupos = {}
orden_grupos = []
for idx, fila in enumerate(filas, start=2):
    grupo = excel_io.limpiar_texto(fila.get("grupo"))
    if not grupo or grupo in GRUPOS_YA_IMPORTADOS:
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

        lugar_obra_val = excel_io.limpiar_texto(primera.get("lugar_obra"))
        ya_existe = db.query(Contrato).filter(
            Contrato.cliente_id == cliente.id,
            Contrato.fecha_inicio == fecha_ini,
            Contrato.fecha_fin == fecha_fin,
            Contrato.lugar_obra == lugar_obra_val,
        ).first()
        if ya_existe:
            print(f"grupo {grupo}: ya existe un contrato igual ({ya_existe.folio}), se omite para evitar duplicar")
            continue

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
            lineas_data, descuento_pct)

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
        print(f"OK grupo {grupo}: contrato {contrato.folio} creado ({nombre_cliente})")
    except (ValueError, TypeError) as e:
        errores.append(f"Grupo '{grupo}' (fila {primer_idx}): {e}")
        print(f"ERROR grupo {grupo}: {e}")

db.commit()
print(f"=== RESUMEN REINTENTO: {creados} contratos creados de {len(orden_grupos)} grupos, {len(errores)} errores ===")
db.close()
# trigger rebuild con startCommand temporal
