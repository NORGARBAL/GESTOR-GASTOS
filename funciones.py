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
ARCHIVO_FIJOS = "gastos_fijos.csv"

COLUMNAS_DB = [
    "Fecha", "Mes", "Persona", "Pagado_Por", "Tipo", "Categoria",
    "Comercio", "Desglose", "Importe_Total", "Dividido_Entre", "Mi_Parte"
]
COLUMNAS_FIJOS = [
    "Concepto", "Persona", "Pagado_Por", "Tipo", "Categoria",
    "Importe_Total", "Dividido_Entre", "Dia_Mes"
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
        if "Persona" not in df.columns:
            df["Persona"] = "Yo"
        if "Pagado_Por" not in df.columns:
            df["Pagado_Por"] = "Yo"
        for col in COLUMNAS_DB:
            if col not in df.columns:
                df[col] = ""
        df[COLUMNAS_DB].to_csv(ARCHIVO_DB, index=False)

    if not os.path.exists(ARCHIVO_FIJOS):
        pd.DataFrame(columns=COLUMNAS_FIJOS).to_csv(ARCHIVO_FIJOS, index=False)

def aplicar_fijos_del_mes(mes_objetivo):
    if not os.path.exists(ARCHIVO_FIJOS):
        return 0
    df_fijos = pd.read_csv(ARCHIVO_FIJOS)
    if df_fijos.empty:
        return 0

    df_db = pd.read_csv(ARCHIVO_DB)
    df_mes_actual = df_db[df_db["Mes"].astype(str) == mes_objetivo]
    añadidos = 0

    for _, fijo in df_fijos.iterrows():
        ya_existe = not df_mes_actual[
            (df_mes_actual["Comercio"] == fijo["Concepto"]) &
            (df_mes_actual["Desglose"] == "Gasto Fijo Automático")
        ].empty
        if not ya_existe:
            dia = str(int(fijo["Dia_Mes"])).zfill(2)
            fecha_fijo = f"{mes_objetivo}-{dia}"
            guardar_movimiento(
                fecha_fijo, fijo["Persona"], fijo["Pagado_Por"], fijo["Tipo"],
                fijo["Categoria"], fijo["Concepto"], "Gasto Fijo Automático",
                fijo["Importe_Total"], fijo["Dividido_Entre"]
            )
            añadidos += 1
    return añadidos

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

def guardar_movimiento(fecha, persona, pagado_por, tipo, categoria, comercio, desglose, importe_total, division):
    mi_parte = round(float(importe_total) / int(division), 2)
    mes = str(fecha).strip()[:7]
    tipo_limpio = str(tipo).strip().capitalize()
    if "entra" in tipo_limpio.lower() or "nomina" in tipo_limpio.lower() or "ingreso" in tipo_limpio.lower():
        tipo_limpio = "Entrada"
    else:
        tipo_limpio = "Gasto"

    nuevo = pd.DataFrame([{
        "Fecha": str(fecha).strip(),
        "Mes": mes,
        "Persona": str(persona).strip(),
        "Pagado_Por": str(pagado_por).strip(),
        "Tipo": tipo_limpio,
        "Categoria": str(categoria).strip(),
        "Comercio": str(comercio).strip(),
        "Desglose": str(desglose).strip(),
        "Importe_Total": round(float(importe_total), 2),
        "Dividido_Entre": int(division),
        "Mi_Parte": mi_parte
    }])
    df_actual = pd.read_csv(ARCHIVO_DB)
    pd.concat([df_actual, nuevo], ignore_index=True).to_csv(ARCHIVO_DB, index=False)
    return mi_parte


def calcular_deudas_mes(df_mes):
    compartidos = df_mes[(df_mes["Persona"] == "Compartido Hogar") & (df_mes["Tipo"] == "Gasto")]
    if compartidos.empty:
        return 0.0, 0.0
    pago_yo = compartidos[compartidos["Pagado_Por"] == "Yo"]["Importe_Total"].sum()
    corresponde_yo = compartidos["Mi_Parte"].sum()
    saldo_yo = round(pago_yo - corresponde_yo, 2)
    return saldo_yo, round(compartidos["Importe_Total"].sum(), 2)

def asesor_ahorro_ia(df_mes, persona_filtro, api_key):
    client = genai.Client(api_key=api_key)
    resumen = df_mes[["Fecha", "Persona", "Tipo", "Categoria", "Comercio", "Desglose", "Mi_Parte"]].to_string(index=False)
    prompt = f"""
    Actúa como un asesor financiero doméstico en España. Analiza estos movimientos de '{persona_filtro}':
    {resumen}
    Dame 3 puntos breves y directos:
    1. Dónde se va el mayor porcentaje del dinero.
    2. Qué gastos evitables o hormiga detectas.
    3. Tres consejos prácticos para ahorrar el próximo mes.
    """
    return client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt).text

def generar_pdf_mensual(df_mes, mes_seleccionado, persona_filtro):
    ruta_pdf = f"Balance_{persona_filtro}_{mes_seleccionado}.pdf"
    ruta_grafico = "temp_grafico.png"
    gastos = df_mes[df_mes["Tipo"] == "Gasto"]
    if not gastos.empty:
        resumen_cat = gastos.groupby("Categoria")["Mi_Parte"].sum()
        fig, ax = plt.subplots(figsize=(6, 4))
        resumen_cat.plot(kind="pie", autopct="%1.1f%%", ax=ax, startangle=90, cmap="Set3")
        ax.set_ylabel("")
        ax.set_title(f"Gastos {persona_filtro} ({mes_seleccionado})")
        plt.tight_layout()
        plt.savefig(ruta_grafico, dpi=150)
        plt.close()

    c = canvas.Canvas(ruta_pdf, pagesize=letter)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(45, 750, f"Informe Financiero ({persona_filtro}) - {mes_seleccionado}")
    entradas = df_mes[df_mes["Tipo"] == "Entrada"]["Mi_Parte"].sum()
    total_gastos = gastos["Mi_Parte"].sum()
    c.setFont("Helvetica", 12)
    c.drawString(45, 720, f"Total Entradas: +{entradas:.2f} €")
    c.drawString(45, 702, f"Total Gastos: -{total_gastos:.2f} €")
    c.setFont("Helvetica-Bold", 12)
    c.drawString(45, 682, f"Lo que sobra (Balance): {entradas - total_gastos:.2f} €")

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
        linea = f"{row['Fecha']} | {row['Persona']} | {row['Categoria']} | {row['Comercio']} | {row['Mi_Parte']}€"
        c.drawString(45, y, linea[:105])
        y -= 14
    c.save()
    return ruta_pdf
