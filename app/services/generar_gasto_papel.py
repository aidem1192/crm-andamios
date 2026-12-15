"""Genera SOLO el texto variable para imprimir directo sobre el Cheque Póliza
preimpreso (PRINTAFORM, modelo 1011), vertical 20.7 x 16.2 cm (medida real
proporcionada por el usuario).

El papel real no trae impresos los campos "a quién se le pagó", "factura
N°", "importe con letra", "concepto" ni "quien recibe/firma" — el usuario
marcó a mano, sobre una hoja física, en qué parte del espacio en blanco
quiere cada dato (ver foto 9.jpg). Por eso aquí SÍ imprimimos una etiqueta
corta además del valor (el papel original no trae ninguna), calibrado con
análisis de píxeles sobre esa foto.

Se deja en blanco a propósito (para llenarse a mano o quedar en blanco):
USO CFDI, MÉTODO DE PAGO, la tabla CUENTA/SUB-CUENTA/NOMBRE/PARCIAL/DEBE/
HABER, REVISADO, AUTORIZADO, AUXILIARES, DIARIO y PÓLIZA No. — y por
supuesto la FIRMA física.

PRIMER BORRADOR de calibración: ajusta las fracciones de abajo según lo
que haga falta correr en una impresión de prueba.

Igual que con la nota de salida/entrada y el recibo de pago: esta hoja es
más angosta que una Carta y el visor de PDF, al imprimir, la reacomoda/
escala para "ajustarla a la página" detectada por el driver (normalmente
Carta vertical). Se corrige igual: declarar el PDF directamente como Carta
completa vertical y dibujar el contenido en las mismas posiciones absolutas
de siempre, medidas desde la esquina superior izquierda (ahí se alinea el
papel real, que es más chico que el resto de la hoja Carta "virtual").
"""
from pathlib import Path
from datetime import date
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm
from app.services.numero_a_letra import numero_a_letra

OUTPUT_DIR = Path(__file__).parent.parent.parent / "data" / "contratos"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Medidas reales del papel preimpreso (todas las fracciones de abajo se
# miden contra ESTAS medidas).
DESIGN_W = 20.7 * cm
DESIGN_H = 16.2 * cm

# Tamaño que de verdad declara el PDF: Carta completa vertical, para que
# ningún visor tenga que reescalar/rotar nada al imprimir (ver nota arriba).
PAGE_W = 21.59 * cm   # 8.5 in
PAGE_H = 27.94 * cm   # 11 in

MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
            "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

# (x_frac, y_frac) como fracción del ancho/alto real de la hoja.
CAMPOS = {
    "a_quien_se_le_pago": (0.03, 0.133),
    "factura_no": (0.03, 0.185),
    "importe_letra": (0.03, 0.271),
    "fecha": (0.658, 0.104),
    "importe_num": (0.658, 0.190),
    "concepto": (0.03, 0.473),
    "quien_recibe": (0.668, 0.473),
    "hecho_por": (0.135, 0.903),
}


def _fx(frac):
    return frac * DESIGN_W


def _fy(frac):
    # Mismo origen (esquina superior izquierda) que el papel real, pero
    # restado contra el alto de la página Carta completa que de verdad
    # declaramos — así el contenido cae en la posición absoluta correcta.
    return PAGE_H - frac * DESIGN_H


def generar_gasto_papel(data: dict) -> Path:
    """
    data keys:
      gasto_id, fecha (date|str), monto (float), concepto (str),
      a_quien_se_le_pago (str), quien_recibe (str), factura_no (str|None),
      hecho_por (str)
    """
    gasto_id = data["gasto_id"]
    output_path = OUTPUT_DIR / f"gasto_{gasto_id}_papel.pdf"

    fecha = data.get("fecha") or date.today()
    if isinstance(fecha, str):
        fecha = date.fromisoformat(fecha)

    monto = float(data.get("monto", 0))
    letra = numero_a_letra(monto)

    c = canvas.Canvas(str(output_path), pagesize=(PAGE_W, PAGE_H))

    def texto(campo, label, valor, size=9):
        x_frac, y_frac = CAMPOS[campo]
        c.setFont("Helvetica-Bold", size)
        x = _fx(x_frac)
        y = _fy(y_frac)
        c.drawString(x, y, f"{label}:")
        c.setFont("Helvetica", size)
        ancho_label = c.stringWidth(f"{label}: ", "Helvetica-Bold", size)
        c.drawString(x + ancho_label, y, str(valor)[:60])

    def _envolver(texto_largo, font, size, ancho_max):
        """Parte texto_largo en renglones que quepan en ancho_max (puntos),
        cortando por palabras completas."""
        palabras = str(texto_largo).split()
        lineas, actual = [], ""
        for palabra in palabras:
            prueba = (actual + " " + palabra).strip()
            if c.stringWidth(prueba, font, size) <= ancho_max or not actual:
                actual = prueba
            else:
                lineas.append(actual)
                actual = palabra
        if actual:
            lineas.append(actual)
        return lineas

    def texto_concepto(label, valor, size=9):
        """El concepto puede ser largo (ej. una póliza que junta varios
        gastos) y no tiene límite fijo de renglones — se reparte en tantas
        líneas como haga falta, angostas en el primer renglón (comparte fila
        con 'Recibe' a la derecha) y a todo lo ancho en los siguientes."""
        x_frac, y_frac = CAMPOS["concepto"]
        x = _fx(x_frac)
        y = _fy(y_frac)
        c.setFont("Helvetica-Bold", size)
        c.drawString(x, y, f"{label}:")
        ancho_label = c.stringWidth(f"{label}: ", "Helvetica-Bold", size)

        ancho_primera = _fx(CAMPOS["quien_recibe"][0]) - x - ancho_label - 0.3 * cm
        ancho_resto = _fx(0.95) - x

        c.setFont("Helvetica", size)
        lineas = _envolver(valor, "Helvetica", size, ancho_primera)
        # Si la primera línea angosta dejó muchas palabras sueltas, se
        # recalcula a todo lo ancho a partir del segundo renglón.
        if len(lineas) > 1:
            resto = str(valor)[len(lineas[0]):].strip()
            lineas = [lineas[0]] + _envolver(resto, "Helvetica", size, ancho_resto)

        interlineado = size + 3
        for i, linea in enumerate(lineas):
            xi = x + ancho_label if i == 0 else x
            c.drawString(xi, y - i * interlineado, linea)

    texto("a_quien_se_le_pago", "A quién se le pagó", data.get("a_quien_se_le_pago", ""))
    if data.get("factura_no"):
        texto("factura_no", "Factura N°", data["factura_no"])
    texto("importe_letra", "Importe con letra", letra, size=8)
    texto("fecha", "Fecha", f"{fecha.day:02d}/{MESES_ES[fecha.month-1]}/{fecha.year}")
    texto("importe_num", "Importe", f"$ {monto:,.2f}")
    texto_concepto("Concepto", data.get("concepto", ""))
    texto("quien_recibe", "Recibe", data.get("quien_recibe", ""))
    texto("hecho_por", "Hecho por", data.get("hecho_por", ""))

    c.save()
    return output_path
