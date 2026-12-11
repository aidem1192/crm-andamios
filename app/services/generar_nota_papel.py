"""Genera SOLO el texto variable (sin fondo ni letras preimpresas) para imprimir
directamente sobre el formato de papel preimpreso 'SALIDA DE MATERIAL POR ALQUILER' /
'ENTRADA DE MATERIAL' de la empresa (media carta vertical, 5.5 x 8.5 in).

Las fracciones de abajo se midieron con análisis de píxeles sobre una prueba de
impresión real y SÍ caen bien calibradas contra el papel físico (5.5x8.5in).
El problema real era otro: un PDF de media carta, al imprimirse en un visor que
ajusta "a la página" (p. ej. el visor de PDF de Chrome, que trae esa opción
activada por default), se estira para llenar el tamaño de papel que detecta el
driver de impresión — normalmente Carta completa (8.5x11in) — y entonces todo
cae más abajo de lo debido, cada vez más mientras más abajo esté en la hoja
(justo el patrón que se vio en la prueba: cliente/dirección/ciudad/obra y la
primera línea de material cada vez más desfasados).

La solución: declarar el PDF directamente como Carta completa (el tamaño que
casi cualquier impresor/driver usa de default, así que YA NO hay nada que
"ajustar a la página" — la escala queda en 1:1) y dibujar el contenido en las
mismas posiciones absolutas (en cm) de siempre, medidas desde la esquina
superior izquierda. El papel chico real, alimentado a mano, se coloca a partir
de esa misma esquina, así que el contenido cae igual de bien — el resto de la
hoja Carta "virtual" simplemente no tiene papel debajo y no se imprime nada ahí.
"""
from pathlib import Path
from datetime import date
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm

OUTPUT_DIR = Path(__file__).parent.parent.parent / "data" / "notas_remision"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Medidas reales del papel preimpreso chico (orientación natural, título
# arriba): todas las fracciones de este archivo se miden contra ESTAS medidas.
DESIGN_W = 13.97 * cm   # 5.5 in
DESIGN_H = 21.59 * cm   # 8.5 in

# Tamaño que de verdad declara el PDF: Carta completa, para que ningún visor
# tenga que reescalar nada al imprimir (ver nota arriba).
PAGE_W = 21.59 * cm   # 8.5 in
PAGE_H = 27.94 * cm   # 11 in

CIUDAD_DEFAULT = "CHIHUAHUA, CHIH."

CONTRATO_NO_POS = {"x": (0.692 + 0.914) / 2, "y": 0.137}
FECHA_Y = 0.205
FECHA_DIA_X = 0.735
FECHA_MES_X = 0.800
FECHA_ANO_X = 0.868

CLIENTE_Y = 0.265
DIRECCION_Y = 0.308
CIUDAD_Y = 0.337
OBRA_Y = 0.367
CAMPO_X0 = 0.215  # inicio del área de llenado (después de la etiqueta)
TELEFONO_X1 = 0.95  # teléfono del cliente, alineado a la derecha en el renglón de CLIENTE

TABLA_X0 = 0.0795
TABLA_X_MID = 0.4934
TABLA_X1 = 0.9015
CANT_IZQ_CENTRO = (0.0795 + 0.1637) / 2
DESC_IZQ_X = 0.1637
CANT_DER_CENTRO = (0.4934 + 0.5784) / 2
DESC_DER_X = 0.5784

TABLA_Y0 = 0.4055
TABLA_Y1 = 0.7567
N_FILAS = 9
FILA_H = (TABLA_Y1 - TABLA_Y0) / N_FILAS


def _fx(frac):
    return frac * DESIGN_W


def _fy(frac):
    # Mismo origen (esquina superior izquierda) que el papel chico real, pero
    # restado contra el alto de la página Carta completa que de verdad
    # declaramos — así el contenido cae en la posición absoluta correcta.
    return PAGE_H - frac * DESIGN_H


def _nueva_pagina(c):
    """Abre una página tamaño Carta completa; el papel chico real se alimenta
    alineado a la esquina superior izquierda, así que el contenido (medido en
    cm absolutos desde esa esquina) cae igual sin importar que el resto de la
    hoja Carta "virtual" quede sin usar."""
    c.setPageSize((PAGE_W, PAGE_H))
    c.saveState()


def _dibujar_pagina(c, contrato_folio, fecha, cliente, direccion, ciudad, obra, lineas_pagina, telefono=""):
    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(_fx(CONTRATO_NO_POS["x"]), _fy(CONTRATO_NO_POS["y"]), contrato_folio or "")

    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(_fx(FECHA_DIA_X), _fy(FECHA_Y), f"{fecha.day:02d}")
    c.drawCentredString(_fx(FECHA_MES_X), _fy(FECHA_Y), f"{fecha.month:02d}")
    c.drawCentredString(_fx(FECHA_ANO_X), _fy(FECHA_Y), f"{fecha.year % 100:02d}")

    c.setFont("Helvetica", 10)
    for y_frac, texto in [
        (DIRECCION_Y, direccion),
        (CIUDAD_Y, ciudad or CIUDAD_DEFAULT), (OBRA_Y, obra),
    ]:
        c.drawString(_fx(CAMPO_X0) + 6, _fy(y_frac) - 4, (texto or "")[:55])

    # Cliente: el papel real no trae un renglón propio para el teléfono, así
    # que se pone alineado a la derecha del renglón de CLIENTE (el dato más
    # importante para quien entrega/recoge el material en la obra), recortando
    # el nombre lo necesario para que nunca se encimen.
    cliente_x0 = _fx(CAMPO_X0) + 6
    cliente_y = _fy(CLIENTE_Y) - 4
    if telefono:
        tel_texto = f"Tel: {telefono}"
        c.setFont("Helvetica-Bold", 10)
        tel_ancho = c.stringWidth(tel_texto, "Helvetica-Bold", 10)
        tel_x = _fx(TELEFONO_X1) - tel_ancho
        c.drawString(tel_x, cliente_y, tel_texto)

        c.setFont("Helvetica", 10)
        max_ancho = tel_x - 10 - cliente_x0
        nombre = cliente or ""
        while nombre and c.stringWidth(nombre, "Helvetica", 10) > max_ancho:
            nombre = nombre[:-1]
        c.drawString(cliente_x0, cliente_y, nombre)
    else:
        c.setFont("Helvetica", 10)
        c.drawString(cliente_x0, cliente_y, (cliente or "")[:55])

    c.setFont("Helvetica", 9)
    izq = lineas_pagina[:N_FILAS]
    der = lineas_pagina[N_FILAS:2 * N_FILAS]
    for i, (cant, desc) in enumerate(izq):
        y_centro = TABLA_Y0 + FILA_H * (i + 0.5)
        c.drawCentredString(_fx(CANT_IZQ_CENTRO), _fy(y_centro) - 4, str(cant))
        c.drawString(_fx(DESC_IZQ_X) + 5, _fy(y_centro) - 4, desc[:42])
    for i, (cant, desc) in enumerate(der):
        y_centro = TABLA_Y0 + FILA_H * (i + 0.5)
        c.drawCentredString(_fx(CANT_DER_CENTRO), _fy(y_centro) - 4, str(cant))
        c.drawString(_fx(DESC_DER_X) + 5, _fy(y_centro) - 4, desc[:42])


def generar_nota_papel(data: dict) -> Path:
    """
    data keys:
      folio, fecha (date), contrato_folio, cliente_nombre, direccion (opcional),
      ciudad (opcional), lugar_obra, telefono (opcional),
      lineas: [{material, cantidad}]
    Devuelve un PDF (una página por cada 18 renglones de material) listo para
    imprimir directo sobre el papel preimpreso, en bandeja manual, hoja por hoja.
    """
    folio = data["folio"]
    output_path = OUTPUT_DIR / f"nota_{folio}_papel.pdf"

    fecha = data["fecha"]
    if isinstance(fecha, str):
        fecha = date.fromisoformat(fecha)

    lineas = [(l["cantidad"], str(l["material"]).upper()) for l in data.get("lineas", [])]
    if not lineas:
        lineas = [("", "")]

    c = canvas.Canvas(str(output_path), pagesize=(PAGE_W, PAGE_H))
    por_pagina = 2 * N_FILAS
    for i in range(0, len(lineas), por_pagina):
        _nueva_pagina(c)
        _dibujar_pagina(
            c,
            contrato_folio=data.get("contrato_folio", ""),
            fecha=fecha,
            cliente=data.get("cliente_nombre", ""),
            direccion=data.get("direccion", ""),
            ciudad=data.get("ciudad", ""),
            obra=data.get("lugar_obra", ""),
            telefono=data.get("telefono", ""),
            lineas_pagina=lineas[i:i + por_pagina],
        )
        c.restoreState()
        c.showPage()
    c.save()
    return output_path
