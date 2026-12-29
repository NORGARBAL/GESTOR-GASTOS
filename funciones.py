import os
import json
import pandas as pd
import streamlit as st
import gspread
from google.genai import Client, types
from pydantic import BaseModel
import matplotlib.pyplot as plt
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

ARCHIVO_DB = "movimientos_hogar.csv"
ARCHIVO_FIJOS = "gastos_fijos.csv"

COLUMNAS_DB = [
    "Fecha", "Vencimiento", "Estado", "Mes", "Persona", "Pagado_Por",
    "Tipo", "Categoria", "Comercio", "Desglose", "Importe_Total", "Dividido_Entre", "Mi_Parte"
]
COLUMNAS_FIJOS = [
    "Concepto", "Persona", "Pagado_Por", "Tipo", "Categoria",
    "Importe_Total", "Dividido_Entre", "Dia_Mes"
]

class FacturaExtraida(BaseModel):
    fecha: str
    vencimiento: str
    estado: str
    tipo: str
    categoria: str
    comercio: str
    desglose: str
    importe_total: float

def conectar_sheets():
    try:
        if "gcp_service_account" in st.secrets:
            gc = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
            return gc.open("Finanzas_Hogar_DB")
    except Exception:
        pass
    return None

def leer_tabla(nombre_hoja, archivo_local, columnas):
    sh = conectar_sheets()
    if sh:
        try:
            ws = sh.worksheet(nombre_hoja)
            datos = ws.get_all_records()
            if datos:
                df = pd.DataFrame(datos)
                for c in columnas:
                    if c not in df.columns:
                        df[c] = ""
                return df[columnas]
            return pd.DataFrame(columns=columnas)
        except Exception:
            pass
    if os.path.exists(archivo_local):
        df = pd.read_csv(archivo_local)
        for c in columnas:
            if c not in df.columns:
                df[c] = ""
        return df[columnas]
    return pd.DataFrame(columns=columnas)

def guardar_tabla(df, nombre_hoja, archivo_local):
    df = df.fillna("")
    df.to_csv(archivo_local, index=False)
    sh = conectar_sheets()
    if sh:
        try:
            ws = sh.worksheet(nombre_hoja)
            ws.clear()
            ws.update([df.columns.values.tolist()] + df.values.tolist())
        except Exception:
            pass

def inicializar_db():
    df_m = leer_tabla("Movimientos", ARCHIVO_DB, COLUMNAS_DB)
    guardar_tabla(df_m, "Movimientos", ARCHIVO_DB)
    df_f = leer_tabla("Fijos", ARCHIVO_FIJOS, COLUMNAS_FIJOS)
    guardar_tabla(df_f, "Fijos", ARCHIVO_FIJOS)

def aplicar_fijos_del_mes(mes_objetivo):
    df_fijos = leer_tabla("Fijos", ARCHIVO_FIJOS, COLUMNAS_FIJOS)
    if df_fijos.empty:
        return
    df_db = leer_tabla("Movimientos", ARCHIVO_DB, COLUMNAS_DB)
    df_mes_actual = df_db[df_db["Mes"].astype(str) == mes_objetivo]

    for _, fijo in df_fijos.iterrows():
        ya_existe = not df_mes_actual[
            (df_mes_actual["Comercio"] == fijo["Concepto"]) &
            (df_mes_actual["Desglose"] == "Fijo Automático")
        ].empty
        if not ya_existe:
            dia = str(int(fijo["Dia_Mes"])).zfill(2)
            fecha_fijo = f"{mes_objetivo}-{dia}"
            guardar_movimiento(
                fecha_fijo, fecha_fijo, "Pendiente", fijo["Persona"], fijo["Pagado_Por"],
                fijo["Tipo"], fijo["Categoria"], fijo["Concepto"], "Fijo Automático",
                fijo["Importe_Total"], fijo["Dividido_Entre"]
            )

def analizar_documento(archivo_bytes, mime_type, api_key):
    client = Client(api_key=api_key)
    prompt = """
    Analiza esta factura, ticket o nómina. Extrae los datos:
    - 'tipo': 'Gasto' si es compra/recibo, 'Entrada' si es nómina/abono.
    - 'fecha': fecha de emisión en YYYY-MM-DD (si no hay, usa hoy).
    - 'vencimiento': fecha límite de pago en YYYY-MM-DD (si no indica vencimiento futuro, pon la misma que 'fecha').
    - 'estado': pon 'Pagada' si es un ticket de compra ya cobrado en tienda/tarjeta, o 'Pendiente' si es una factura con fecha de cargo futura.
    - 'comercio': nombre limpio de la tienda o empresa.
    - 'desglose': artículos o conceptos separados por comas (máx 150 caracteres).
    - 'importe_total': total final con impuestos (punto decimal).
    """
    contenido = [types.Part.from_bytes(data=archivo_bytes, mime_type=mime_type), prompt]
    res = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=contenido,
        config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=FacturaExtraida, temperature=0.1),
    )
    return json.loads(res.text)

def guardar_movimiento(fecha, vencimiento, estado, persona, pagado_por, tipo, categoria, comercio, desglose, importe_total, division):
    mi_parte = round(float(importe_total) / int(division), 2)
    mes = str(fecha).strip()[:7]
    tipo_limpio = "Entrada" if "entra" in str(tipo).lower() or "nomina" in str(tipo).lower() else "Gasto"
    nuevo = pd.DataFrame([{
        "Fecha": str(fecha).strip(), "Vencimiento": str(vencimiento or fecha).strip(),
        "Estado": str(estado or "Pagada").strip(), "Mes": mes,
        "Persona": str(persona).strip(), "Pagado_Por": str(pagado_por).strip(),
        "Tipo": tipo_limpio, "Categoria": str(categoria).strip(),
        "Comercio": str(comercio).strip(), "Desglose": str(desglose).strip(),
        "Importe_Total": round(float(importe_total), 2), "Dividido_Entre": int(division), "Mi_Parte": mi_parte
    }])
    df_actual = leer_tabla("Movimientos", ARCHIVO_DB, COLUMNAS_DB)
    guardar_tabla(pd.concat([df_actual, nuevo], ignore_index=True), "Movimientos", ARCHIVO_DB)
    return mi_parte

def calcular_deudas_mes(df_mes):
    compartidos = df_mes[(df_mes["Persona"] == "Compartido Hogar") & (df_mes["Tipo"] == "Gasto")]
    if compartidos.empty:
        return 0.0, 0.0
    pago_yo = compartidos[compartidos["Pagado_Por"] == "Yo"]["Importe_Total"].astype(float).sum()
    corresponde_yo = compartidos["Mi_Parte"].astype(float).sum()
    return round(pago_yo - corresponde_yo, 2), round(compartidos["Importe_Total"].astype(float).sum(), 2)

def asesor_ahorro_ia(df_mes, persona_filtro, api_key):
    client = Client(api_key=api_key)
    resumen = df_mes[["Fecha", "Persona", "Tipo", "Categoria", "Comercio", "Desglose", "Mi_Parte"]].to_string(index=False)
    prompt = f"Eres asesor financiero doméstico en España. Analiza estos movimientos de '{persona_filtro}':\n{resumen}\nDame 3 consejos breves y prácticos para ahorrar."
    return client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt).text

def generar_pdf_mensual(df_mes, mes_seleccionado, persona_filtro):
    ruta_pdf = f"Balance_{persona_filtro}_{mes_seleccionado}.pdf"
    ruta_grafico = "temp_grafico.png"
    gastos = df_mes[df_mes["Tipo"] == "Gasto"]
    if not gastos.empty:
        resumen_cat = gastos.groupby("Categoria")["Mi_Parte"].astype(float).sum()
        fig, ax = plt.subplots(figsize=(6, 4))
        resumen_cat.plot(kind="pie", autopct="%1.1f%%", ax=ax, startangle=90, cmap="Set3")
        ax.set_ylabel("")
        plt.tight_layout()
        plt.savefig(ruta_grafico, dpi=150)
        plt.close()

    c = canvas.Canvas(ruta_pdf, pagesize=letter)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(45, 750, f"Informe Financiero ({persona_filtro}) - {mes_seleccionado}")
    entradas = df_mes[df_mes["Tipo"] == "Entrada"]["Mi_Parte"].astype(float).sum()
    total_gastos = gastos["Mi_Parte"].astype(float).sum()
    c.setFont("Helvetica", 12)
    c.drawString(45, 720, f"Entradas: +{entradas:.2f} € | Gastos: -{total_gastos:.2f} € | Sobra: {entradas - total_gastos:.2f} €")
    if os.path.exists(ruta_grafico):
        c.drawImage(ruta_grafico, 45, 410, width=340, height=240)
        os.remove(ruta_grafico)
    c.save()
    return ruta_pdf
