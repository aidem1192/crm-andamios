"""Genera SOLO el texto variable (sin fondo ni letras preimpresas) para imprimir
directamente sobre el formato de papel preimpreso 'SALIDA DE MATERIAL POR ALQUILER' /
'ENTRADA DE MATERIAL' de la empresa (media carta vertical, 5.5 x 8.5 in).

Las coordenadas se calibraron a partir de una foto del formato físico real
(pad foliado). Si al imprimir el texto no cae exactamente en los recuadros,
ajustar las fracciones de abajo (todas son fracción del ancho/alto de página,
medidas desde la esquina superior izquierda) y volver a generar.

Ambos tipos de nota (entrega/salida y devolución/entrada) usan el MISMO layout:
el papel preimpreso solo cambia el título ya impreso en él; esta plantilla no
imprime ningún título.
"""
from pathlib import Path
from datetime import date
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm

OUTPUT_DIR = Path(__file__).parent.parent.parent / "data" / "notas_remision"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Medidas lógicas del formato, leído en su orientación natural (título arriba):
# media carta vertical (recorte de carta 8.5 x 11 in a la mitad).
PAGE_W = 13.97 * cm   # 5.5 in
PAGE_H = 21.59 * cm   # 8.5 in

# La hoja física se alimenta apaisada en la bandeja, con el título quedando del
# lado IZQUIERDO (girada 90° a la izquierda respecto a su lectura natural).
# Por eso la página del PDF es landscape (PAGE_H x PAGE_W) y el contenido se
# dibuja rotado: todas las coordenadas siguen calculándose en el espacio lógico
# (frac * PAGE_W, frac * PAGE_H) de arriba, y la rotación se aplica una sola vez
# al iniciar cada página (ver _nueva_pagina).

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
    return frac * PAGE_W


def _fy(frac):
    return PAGE_H - frac * PAGE_H


def _nueva_pagina(c):
    """Abre una página landscape y rota el sistema de coordenadas 90° de forma
    que dibujar en el espacio lógico (0..PAGE_W, 0..PAGE_H) caiga correctamente
    sobre la hoja física alimentada apaisada con el título a la izquierda."""
    c.setPageSize((PAGE_H, PAGE_W))
    c.saveState()
    c.translate(PAGE_H, 0)
    c.rotate(90)


def _dibujar_pagina(c, contrato_folio, fecha, cliente, direccion, ciudad, obra, lineas_pagina):
    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(_fx(CONTRATO_NO_POS["x"]), _fy(CONTRATO_NO_POS["y"]), contrato_folio or "")

    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(_fx(FECHA_DIA_X), _fy(FECHA_Y), f"{fecha.day:02d}")
    c.drawCentredString(_fx(FECHA_MES_X), _fy(FECHA_Y), f"{fecha.month:02d}")
    c.drawCentredString(_fx(FECHA_ANO_X), _fy(FECHA_Y), f"{fecha.year % 100:02d}")

    c.setFont("Helvetica", 10)
    for y_frac, texto in [
        (CLIENTE_Y, cliente), (DIRECCION_Y, direccion),
        (CIUDAD_Y, ciudad or CIUDAD_DEFAULT), (OBRA_Y, obra),
    ]:
        c.drawString(_fx(CAMPO_X0) + 6, _fy(y_frac) - 4, (texto or "")[:55])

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
      ciudad (opcional), lugar_obra,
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

    c = canvas.Canvas(str(output_path), pagesize=(PAGE_H, PAGE_W))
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
            lineas_pagina=lineas[i:i + por_pagina],
        )
        c.restoreState()
        c.showPage()
    c.save()
    return output_path
