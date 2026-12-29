import os
import json
import pandas as pd
from google import genai
from google.genai import types
from pydantic import BaseModel
import matplotlib.pyplot as plt
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

ARCHIVO_DB = "movimientos_hogar.csv"
COLUMNAS_DB = [
    "Fecha", "Mes", "Tipo", "Categoria", "Comercio",
    "Desglose", "Importe_Total", "Dividido_Entre", "Mi_Parte"
]

class FacturaExtraida(BaseModel):
    fecha: str
    tipo: str
    categoria: str
    comercio: str
    desglose: str
    importe_total: float

def inicializar_db():
    if not os.path.exists(ARCHIVO_DB):
        pd.DataFrame(columns=COLUMNAS_DB).to_csv(ARCHIVO_DB, index=False)
    else:
        df = pd.read_csv(ARCHIVO_DB)
        if "Comercio" not in df.columns and "Concepto" in df.columns:
            df.rename(columns={"Concepto": "Comercio"}, inplace=True)
        if "Desglose" not in df.columns:
            df["Desglose"] = "Sin desglose detallado"
        for col in COLUMNAS_DB:
            if col not in df.columns:
                df[col] = ""
        df[COLUMNAS_DB].to_csv(ARCHIVO_DB, index=False)

def analizar_documento(archivo_bytes, mime_type, api_key):
    client = genai.Client(api_key=api_key)
    prompt = """
    Analiza esta factura, ticket o nómina. Extrae los datos solicitados:
    - Si es compra, recibo o factura a pagar, 'tipo' es 'Gasto'.
    - Si es nómina, transferencia recibida, abono o factura emitida, 'tipo' es 'Entrada'.
    - 'fecha' en formato YYYY-MM-DD (si no aparece, usa la fecha de hoy).
    - 'comercio': nombre comercial limpio de la tienda o empresa.
    - 'desglose': resume los artículos o conceptos separados por comas (máx 150 caracteres).
    - 'importe_total': importe final total con impuestos incluidos (usa punto decimal).
    """
    contenido = [types.Part.from_bytes(data=archivo_bytes, mime_type=mime_type), prompt]
    respuesta = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=contenido,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=FacturaExtraida,
            temperature=0.1
        ),
    )
    return json.loads(respuesta.text)

def guardar_movimiento(fecha, tipo, categoria, comercio, desglose, importe_total, division):
    mi_parte = round(float(importe_total) / int(division), 2)
    mes = str(fecha)[:7]
    nuevo = pd.DataFrame([{
        "Fecha": fecha, "Mes": mes, "Tipo": tipo, "Categoria": categoria,
        "Comercio": comercio, "Desglose": desglose,
        "Importe_Total": round(float(importe_total), 2),
        "Dividido_Entre": int(division), "Mi_Parte": mi_parte
    }])
    df_actual = pd.read_csv(ARCHIVO_DB)
    pd.concat([df_actual, nuevo], ignore_index=True).to_csv(ARCHIVO_DB, index=False)
    return mi_parte

def generar_pdf_mensual(df_mes, mes_seleccionado):
    ruta_pdf = f"Balance_Hogar_{mes_seleccionado}.pdf"
    ruta_grafico = "temp_grafico.png"
    gastos = df_mes[df_mes["Tipo"] == "Gasto"]
    if not gastos.empty:
        resumen_cat = gastos.groupby("Categoria")["Mi_Parte"].sum()
        fig, ax = plt.subplots(figsize=(6, 4))
        resumen_cat.plot(kind="pie", autopct="%1.1f%%", ax=ax, startangle=90, cmap="Set3")
        ax.set_ylabel("")
        ax.set_title(f"Distribución de Gastos ({mes_seleccionado})")
        plt.tight_layout()
        plt.savefig(ruta_grafico, dpi=150)
        plt.close()

    c = canvas.Canvas(ruta_pdf, pagesize=letter)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(45, 750, f"Informe Financiero del Hogar - {mes_seleccionado}")
    entradas = df_mes[df_mes["Tipo"] == "Entrada"]["Mi_Parte"].sum()
    total_gastos = gastos["Mi_Parte"].sum()
    c.setFont("Helvetica", 12)
    c.drawString(45, 720, f"Total Entradas: +{entradas:.2f} €")
    c.drawString(45, 702, f"Total Gastos (tu parte): -{total_gastos:.2f} €")
    c.setFont("Helvetica-Bold", 12)
    c.drawString(45, 682, f"Balance Neto: {entradas - total_gastos:.2f} €")

    if os.path.exists(ruta_grafico):
        c.drawImage(ruta_grafico, 45, 410, width=340, height=240)
        os.remove(ruta_grafico)

    c.setFont("Helvetica-Bold", 12)
    c.drawString(45, 385, "Detalle de Movimientos:")
    c.setFont("Helvetica", 8.5)
    y = 365
    for _, row in df_mes.iterrows():
        if y < 50:
            c.showPage()
            y = 750
        linea = f"{row['Fecha']} | {row['Tipo'].upper()} | {row['Categoria']} | {row['Comercio']} | Total: {row['Importe_Total']}€ (/{row['Dividido_Entre']} -> {row['Mi_Parte']}€)"
        c.drawString(45, y, linea[:105])
        y -= 14
    c.save()
    return ruta_pdf
