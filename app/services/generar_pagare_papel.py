"""Genera SOLO el texto variable para imprimir directo sobre el pagaré
preimpreso (serie 'Estrella'), media carta apaisada (8.5 x 3.5 in aprox).

PRIMER BORRADOR de calibración: las coordenadas se estimaron visualmente a
partir de una foto del formato físico, no de una medición exacta como la
nota de salida/entrada. Imprime la prueba y ajusta las fracciones de abajo
según lo que haga falta correr.
"""
from pathlib import Path
from datetime import date
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm
from app.services.numero_a_letra import numero_a_letra

OUTPUT_DIR = Path(__file__).parent.parent.parent / "data" / "contratos"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

PAGE_W = 21.5 * cm
PAGE_H = 9.0 * cm

EMPRESA = "ANDAMIOS Y DERIVADOS DEL NORTE, S.A. DE C.V."
DOMICILIO_EMPRESA = "Lat. Perif. Fco. R. Almada #1604, Col. Zootecnia, Chihuahua, Chih."
TASA_MORATORIA = "6"

CAMPOS = {
    "no": (0.455, 0.145),
    "bueno_por": (0.886, 0.145),
    "lugar_expedicion": (0.51, 0.246),
    "dia_expedicion": (0.648, 0.246),
    "mes_expedicion": (0.769, 0.246),
    "ano_expedicion": (0.914, 0.246),
    "beneficiario": (0.745, 0.335),
    "lugar_pago": (0.344, 0.445),
    "tasa_moratoria": (0.51, 0.690),
}

MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
            "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _fx(frac):
    return frac * PAGE_W


def _fy(frac):
    return PAGE_H - frac * PAGE_H


def generar_pagare_papel(data: dict) -> Path:
    """
    data keys:
      folio, fecha_inicio (date), lugar_celebracion, total_conv (valor de
      reposición garantizado), cliente_nombre, cliente_domicilio,
      cliente_poblacion, cliente_telefono
    """
    folio = data["folio"]
    output_path = OUTPUT_DIR / f"pagare_{folio}_papel.pdf"

    fecha = data.get("fecha_inicio") or date.today()
    if isinstance(fecha, str):
        fecha = date.fromisoformat(fecha)

    total_conv = float(data.get("total_conv", 0))
    letra = numero_a_letra(total_conv)
    lugar_cel = data.get("lugar_celebracion", "Chihuahua, Chihuahua")

    c = canvas.Canvas(str(output_path), pagesize=(PAGE_W, PAGE_H))

    def texto(campo, valor, size=10, bold=True, align="center"):
        x_frac, y_frac = CAMPOS[campo]
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        y = _fy(y_frac)
        if align == "center":
            c.drawCentredString(_fx(x_frac), y, valor)
        else:
            c.drawString(_fx(x_frac), y, valor)

    texto("no", folio)
    texto("bueno_por", f"{total_conv:,.2f}")
    texto("lugar_expedicion", lugar_cel)
    texto("dia_expedicion", f"{fecha.day:02d}")
    texto("mes_expedicion", MESES_ES[fecha.month - 1], size=9)
    texto("ano_expedicion", str(fecha.year))
    texto("beneficiario", EMPRESA, size=9)
    texto("lugar_pago", DOMICILIO_EMPRESA, size=7)
    texto("tasa_moratoria", TASA_MORATORIA, size=9)

    # Cantidad en letra (caja grande) — alineado a la izquierda
    c.setFont("Helvetica", 9)
    c.drawString(_fx(0.06), _fy(0.513), f"$ {total_conv:,.2f} ({letra})"[:95])

    # Datos del deudor (cliente)
    c.setFont("Helvetica", 9)
    c.drawString(_fx(0.12), _fy(0.775), str(data.get("cliente_nombre", ""))[:60])
    c.drawString(_fx(0.13), _fy(0.825), str(data.get("cliente_domicilio", ""))[:70])
    c.drawString(_fx(0.18), _fy(0.878), str(data.get("cliente_poblacion", "Chihuahua, Chih."))[:30])
    c.drawString(_fx(0.44), _fy(0.878), str(data.get("cliente_telefono", ""))[:20])

    c.save()
    return output_path
