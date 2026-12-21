"""Generación de plantillas Excel y lectura de archivos importados."""
import io
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill(start_color="F97316", end_color="F97316", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True)


def _build_workbook(headers: list[str], ejemplo: list, notas: list[str], anchos: list[int] = None):
    wb = Workbook()
    ws = wb.active
    ws.title = "Datos"

    for col, titulo in enumerate(headers, start=1):
        c = ws.cell(row=1, column=col, value=titulo)
        c.font = HEADER_FONT
        c.fill = HEADER_FILL
        c.alignment = Alignment(vertical="center")

    filas_ejemplo = ejemplo if (ejemplo and isinstance(ejemplo[0], (list, tuple))) else ([ejemplo] if ejemplo else [])
    for row_offset, fila in enumerate(filas_ejemplo):
        for col, val in enumerate(fila, start=1):
            ws.cell(row=2 + row_offset, column=col, value=val)

    for col, ancho in enumerate(anchos or [20] * len(headers), start=1):
        ws.column_dimensions[get_column_letter(col)].width = ancho

    ws.freeze_panes = "A2"

    if notas:
        ws2 = wb.create_sheet("Instrucciones")
        ws2.column_dimensions["A"].width = 90
        for i, nota in enumerate(notas, start=1):
            ws2.cell(row=i, column=1, value=nota)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def plantilla_clientes() -> io.BytesIO:
    headers = ["nombre", "telefono", "domicilio", "rfc", "email",
               "ref1_nombre", "ref1_telefono", "ref1_direccion",
               "ref2_nombre", "ref2_telefono", "ref2_direccion"]
    ejemplo = ["Gilberto Loya Castillo", "614-192-96-47", "C. 62 #2000, Col. Cerro de la Cruz", "LOCG800101ABC",
               "gilberto@correo.com", "Joel González", "614-486-25-04", "C. Mina de San Carlos #17548",
               "", "", ""]
    notas = [
        "Instrucciones para importar clientes",
        "",
        "1. No modifiques ni borres los encabezados de la fila 1 (hoja 'Datos').",
        "2. La fila 2 es un ejemplo; puedes borrarla o sobreescribirla.",
        "3. 'nombre' es el único campo obligatorio.",
        "4. Las referencias (ref1_*, ref2_*) son opcionales; se admiten hasta 2 por cliente.",
        "5. Guarda el archivo en formato .xlsx y súbelo en la sección Clientes.",
    ]
    anchos = [26, 16, 32, 16, 24, 20, 16, 28, 20, 16, 28]
    return _build_workbook(headers, ejemplo, notas, anchos)


def plantilla_materiales() -> io.BytesIO:
    headers = ["nombre", "tipo", "numero_serie", "estado", "ubicacion",
               "precio_renta_dia", "precio_venta", "descripcion", "stock"]
    ejemplo = ["Marco de andamio 90x190", "pieza", "", "bueno", "bodega", 8.0, 1200.0,
               "Marco galvanizado", 20]
    notas = [
        "Instrucciones para importar materiales",
        "",
        "1. No modifiques ni borres los encabezados de la fila 1 (hoja 'Datos').",
        "2. La fila 2 es un ejemplo; puedes borrarla o sobreescribirla.",
        "3. Campos obligatorios: 'nombre' y 'precio_renta_dia'.",
        "4. 'tipo' debe ser: pieza, kit_fijo o kit_personalizable (usa 'pieza' si no estás seguro).",
        "5. 'estado' debe ser: bueno, danado o en_reparacion.",
        "6. 'ubicacion' debe ser: bodega, en_obra o en_transito.",
        "7. 'stock' solo aplica a materiales tipo 'pieza' (déjalo en 0 para kits).",
        "8. Los kits necesitan configurar sus componentes manualmente desde la app despues de importar.",
        "9. Guarda el archivo en formato .xlsx y súbelo en la sección Materiales.",
    ]
    anchos = [28, 20, 16, 16, 14, 16, 14, 30, 10]
    return _build_workbook(headers, ejemplo, notas, anchos)


def plantilla_contratos() -> io.BytesIO:
    headers = ["grupo", "folio", "cliente_nombre", "fecha_inicio", "fecha_fin", "lugar_obra",
               "material_nombre", "cantidad", "precio_unitario", "descuento_pct", "con_factura", "notas"]
    ejemplo = [1, "", "Gilberto Loya Castillo", "2026-11-20", "2026-12-20", "Edificio Centro",
               "Marco de andamio 90x190", 10, 8.0, 0, "no", "Contrato migrado del sistema anterior"]
    ejemplo2 = [1, "", "Gilberto Loya Castillo", "2026-11-20", "2026-12-20", "Edificio Centro",
                "Base regulable", 10, 3.0, 0, "no", ""]
    notas = [
        "Instrucciones para cargar contratos activos",
        "",
        "1. No modifiques ni borres los encabezados de la fila 1 (hoja 'Datos').",
        "2. Las filas 2 y 3 son un ejemplo de UN solo contrato con dos materiales; bórralas o sobreescríbelas.",
        "3. 'grupo' agrupa los renglones de un mismo contrato: repite el mismo valor de 'grupo' en cada "
        "línea de material que pertenezca al mismo contrato (un contrato con 3 materiales = 3 filas con el mismo 'grupo').",
        "4. 'cliente_nombre' y 'material_nombre' deben coincidir exactamente con un registro ya existente "
        "en Clientes / Materiales (impórtalos primero si hacen falta).",
        "5. 'folio' es opcional: déjalo vacío para que el sistema asigne uno automático, o escribe el folio "
        "de tu contrato anterior para conservarlo.",
        "6. Campos obligatorios por fila: grupo, cliente_nombre, fecha_inicio, fecha_fin, material_nombre, "
        "cantidad, precio_unitario.",
        "7. 'fecha_inicio' y 'fecha_fin' en formato AAAA-MM-DD. Pueden ser fechas pasadas (contratos que ya empezaron).",
        "8. 'descuento_pct' es opcional (0 si no aplica). Todo contrato lleva IVA (16%) automáticamente.",
        "9. 'con_factura': 'si' si el cliente requiere factura, 'no' si es cliente mostrador (si no, usa 'no').",
        "10. El contrato se carga como ACTIVO; usa la app para registrar devoluciones después.",
        "11. Guarda el archivo en formato .xlsx y súbelo en la sección Contratos.",
    ]
    anchos = [8, 12, 26, 14, 14, 24, 26, 10, 14, 14, 12, 30]
    return _build_workbook(headers, [ejemplo, ejemplo2], notas, anchos)


def lista_precios_materiales(materiales: list, empresa_nombre: str = None) -> io.BytesIO:
    """Hoja de precios lista para imprimir: Material, Renta por día, Venta.
    'materiales' es una lista de dicts con nombre, precio_renta_dia, precio_venta."""
    from openpyxl.styles import Border, Side
    from datetime import date

    wb = Workbook()
    ws = wb.active
    ws.title = "Lista de precios"

    borde = Border(*[Side(style="thin", color="D1D5DB")] * 4)
    titulo_font = Font(bold=True, size=14, color="C2410C")
    sub_font = Font(size=9, color="6B7280")
    total_cols = 3

    ws.merge_cells("A1:C1")
    c = ws.cell(row=1, column=1, value=(empresa_nombre or "ANDAMIOS Y DERIVADOS DEL NORTE").upper())
    c.font = titulo_font
    c.alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:C2")
    c = ws.cell(row=2, column=1, value=f"Lista de precios — vigente al {date.today().strftime('%d/%m/%Y')}")
    c.font = sub_font
    c.alignment = Alignment(horizontal="center")

    fila_header = 4
    headers = ["Material", "Renta por día", "Venta"]
    for col, titulo in enumerate(headers, start=1):
        cc = ws.cell(row=fila_header, column=col, value=titulo)
        cc.font = HEADER_FONT
        cc.fill = HEADER_FILL
        cc.alignment = Alignment(horizontal="center" if col > 1 else "left", vertical="center")
        cc.border = borde

    for i, m in enumerate(sorted(materiales, key=lambda x: x["nombre"].upper())):
        row = fila_header + 1 + i
        cc = ws.cell(row=row, column=1, value=m["nombre"])
        cc.border = borde
        cc = ws.cell(row=row, column=2, value=m.get("precio_renta_dia"))
        cc.number_format = '"$"#,##0.00'
        cc.alignment = Alignment(horizontal="right")
        cc.border = borde
        cc = ws.cell(row=row, column=3, value=m.get("precio_venta"))
        cc.number_format = '"$"#,##0.00'
        cc.alignment = Alignment(horizontal="right")
        cc.border = borde
        if i % 2 == 1:
            relleno = PatternFill(start_color="F9FAFB", end_color="F9FAFB", fill_type="solid")
            for col in range(1, total_cols + 1):
                ws.cell(row=row, column=col).fill = relleno

    ws.column_dimensions["A"].width = 40
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 16
    ws.freeze_panes = f"A{fila_header + 1}"

    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{fila_header}:{fila_header}"
    ws.page_margins.left = ws.page_margins.right = 0.5
    ws.page_margins.top = ws.page_margins.bottom = 0.6

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def leer_filas(archivo_bytes: bytes) -> list[dict]:
    """Lee la hoja 'Datos' (o la primera hoja) y regresa una lista de dicts por fila,
    usando los encabezados de la fila 1 tal como aparecen en el archivo."""
    wb = load_workbook(io.BytesIO(archivo_bytes), data_only=True)
    ws = wb["Datos"] if "Datos" in wb.sheetnames else wb.worksheets[0]

    filas = list(ws.iter_rows(values_only=True))
    if not filas:
        return []

    encabezados = [str(h).strip() if h is not None else "" for h in filas[0]]
    registros = []
    for fila in filas[1:]:
        if fila is None or all(v is None or str(v).strip() == "" for v in fila):
            continue
        registro = {}
        for i, h in enumerate(encabezados):
            if not h:
                continue
            registro[h] = fila[i] if i < len(fila) else None
        registros.append(registro)
    return registros


def limpiar_texto(v) -> str | None:
    """Normaliza un valor de celda a string limpio, o None si está vacío."""
    if v is None:
        return None
    s = str(v).strip()
    return s if s else None
