"""Script temporal: genera el contrato/pagare de un contrato REAL en
produccion y extrae el texto de las celdas clave para confirmar que el
total (ya corregido para multiplicar por dias) se ve bien, sin necesidad
de red saliente (se ejecuta dentro del propio contenedor)."""
from app.database import SessionLocal, Contrato  # run
from app.services.generar_contrato import generar_contrato
from docx import Document

FOLIO_OBJETIVO = "ADN-00023"

db = SessionLocal()
try:
    c = db.query(Contrato).filter(Contrato.folio == FOLIO_OBJETIVO).first()
    if not c:
        print(f"No se encontro el contrato {FOLIO_OBJETIVO}")
    else:
        print(f"=== Contrato {c.folio} (id={c.id}) ===")
        print(f"cliente={c.cliente.nombre if c.cliente else '?'} dias={c.dias} "
              f"total_diario={c.total_diario} total_diario_con_descuento={c.total_diario_con_descuento} "
              f"iva={c.iva} total_con_iva={c.total_con_iva}")

        lineas_data = []
        for l in c.lineas:
            lineas_data.append({
                "material": l.material.nombre if l.material else "",
                "cantidad": l.cantidad,
                "precio_unitario": l.precio_unitario,
                "total_diario": l.cantidad * l.precio_unitario,
                "valor_convencional": (l.material.precio_venta or 0) if l.material else 0,
            })
        contrato_data = {
            "folio": c.folio,
            "cliente_nombre": c.cliente.nombre if c.cliente else "",
            "cliente_telefono": c.cliente.telefono or "",
            "cliente_domicilio": c.cliente.domicilio or "",
            "cliente_rfc": c.cliente.rfc or "",
            "referencias": [],
            "lineas": lineas_data,
            "total_diario": c.total_diario,
            "total_con_iva": c.total_con_iva,
            "fecha_inicio": c.fecha_inicio,
            "fecha_fin": c.fecha_fin,
            "dias": c.dias,
            "lugar_obra": c.lugar_obra or "",
            "personas_autorizadas": c.personas_autorizadas or "",
            "lugar_celebracion": c.lugar_celebracion or "ANDAMIOS Y DERIVADOS",
        }
        output_path = generar_contrato(contrato_data)
        print(f"Generado: {output_path}")

        doc = Document(str(output_path))
        t = doc.tables
        print("--- Materiales (fila 1) ---")
        print(" | ".join(cell.text for cell in t[5].rows[1].cells))
        print("--- TOTALFINAL (fila 10) ---")
        print(" | ".join(cell.text for cell in t[5].rows[10].cells))
        print("--- Importe total con IVA + letra (tabla 6) ---")
        print(t[6].rows[0].cells[0].text)
        print("--- Fechas / periodo (tabla 7) ---")
        print(" | ".join(cell.text for cell in t[7].rows[0].cells))
        print("--- Pagare importe (tabla 14) ---")
        print(t[14].rows[0].cells[2].text)
        print("--- Pagare importe (tabla 17) ---")
        print(t[17].rows[0].cells[0].text)
        print("--- Pagare letra (tabla 18) ---")
        print(t[18].rows[0].cells[0].text)
finally:
    db.close()
