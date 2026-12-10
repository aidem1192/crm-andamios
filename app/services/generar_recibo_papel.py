"""Genera SOLO el texto variable para imprimir directo sobre el RECIBO
preimpreso y foliado (ej. N° 11834), apaisado 21.6 x 9.1 cm (medida real
proporcionada por el usuario).

PRIMER BORRADOR de calibración: las coordenadas se estimaron visualmente a
partir de una foto del formato físico. Imprime la prueba sobre una hoja real
(o superpuesta a una foto del papel) y ajusta las fracciones de abajo según
lo que haga falta correr.
"""
from pathlib import Path
from datetime import date
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm
from app.services.numero_a_letra import numero_a_letra

OUTPUT_DIR = Path(__file__).parent.parent.parent / "data" / "contratos"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

PAGE_W = 21.6 * cm
PAGE_H = 9.1 * cm

MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
            "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

# Posiciones como fracción del ancho/alto real de la hoja (0,0 = esquina
# inferior izquierda en coordenadas reportlab; _fy ya convierte desde arriba).
# Medidas con análisis de píxeles sobre la foto del papel real (8.jpg):
# hoja fotografiada ~1163x490px útiles, que coincide con la proporción real
# 21.6 x 9.1 cm (2.374 vs 2.373 medido) -> foto tomada casi perfectamente
# de frente, así que estas fracciones deberían calzar bien.
CAMPOS = {
    "dia": (0.275, 0.390),
    "mes": (0.521, 0.390),
    "ano": (0.830, 0.390),
    "recibi_de": (0.145, 0.472),
    "cantidad_num": (0.20, 0.555),
    "cantidad_letra": (0.325, 0.555),
    "concepto": (0.21, 0.637),
    "concepto_cont": (0.045, 0.720),
}


def _fx(frac):
    return frac * PAGE_W


def _fy(frac):
    return PAGE_H - frac * PAGE_H


def generar_recibo_papel(data: dict) -> Path:
    """
    data keys:
      folio, fecha (date|str), monto (float), concepto (str),
      cliente_nombre (str)
    """
    folio = data["folio"]
    output_path = OUTPUT_DIR / f"recibo_{folio}_papel.pdf"

    fecha = data.get("fecha") or date.today()
    if isinstance(fecha, str):
        fecha = date.fromisoformat(fecha)

    monto = float(data.get("monto", 0))
    letra = numero_a_letra(monto)
    concepto = str(data.get("concepto", ""))

    c = canvas.Canvas(str(output_path), pagesize=(PAGE_W, PAGE_H))

    def texto(campo, valor, size=10, bold=False, align="left"):
        x_frac, y_frac = CAMPOS[campo]
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        y = _fy(y_frac)
        if align == "center":
            c.drawCentredString(_fx(x_frac), y, valor)
        else:
            c.drawString(_fx(x_frac), y, valor)

    texto("dia", f"{fecha.day:02d}", size=10, bold=True, align="center")
    texto("mes", MESES_ES[fecha.month - 1], size=10, bold=True, align="center")
    texto("ano", str(fecha.year), size=10, bold=True, align="center")
    texto("recibi_de", str(data.get("cliente_nombre", ""))[:55], size=11, bold=True)
    texto("cantidad_num", f"{monto:,.2f}", size=10, bold=True)
    texto("cantidad_letra", letra[:75], size=8)

    # Concepto: si no cabe en una línea, continúa en la siguiente (en blanco
    # en el papel real debajo de "POR CONCEPTO DE:").
    if len(concepto) <= 60:
        texto("concepto", concepto, size=9)
    else:
        texto("concepto", concepto[:60], size=9)
        texto("concepto_cont", concepto[60:120], size=9)

    c.save()
    return output_path
