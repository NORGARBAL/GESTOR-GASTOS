import streamlit as st
import pandas as pd
import os
import json
from datetime import datetime
from PIL import Image
from google import genai
from google.genai import types
from pydantic import BaseModel
import matplotlib.pyplot as plt
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

# --- CONFIGURACIÓN INICIAL ---
ARCHIVO_DB = "movimientos_hogar.csv"
st.set_page_config(page_title="Control de Gastos IA", layout="wide")

class FacturaExtraida(BaseModel):
    fecha: str          # Formato YYYY-MM-DD
    tipo: str           # "Gasto" o "Entrada"
    categoria: str      # Ej: Alimentación, Suministros, Vivienda, Nómina, Ocio, Otros
    concepto: str       # Nombre del comercio o descripción breve
    importe_total: float

if not os.path.exists(ARCHIVO_DB):
    df_init = pd.DataFrame(columns=[
        "Fecha", "Mes", "Tipo", "Categoria", "Concepto", 
        "Importe_Total", "Dividido_Entre", "Mi_Parte"
    ])
    df_init.to_csv(ARCHIVO_DB, index=False)

# --- FUNCIONES PRINCIPALES ---
def analizar_documento(archivo_subido, api_key):
    client = genai.Client(api_key=api_key)
    
    prompt = """
    Analiza esta factura, recibo o nómina. Extrae los datos solicitados.
    - Si es una factura de compra o recibo a pagar, el tipo es 'Gasto'.
    - Si es una nómina, abono a favor o factura emitida por el usuario, el tipo es 'Entrada'.
    - La fecha debe estar en formato YYYY-MM-DD (si no aparece, usa la fecha de hoy).
    - El importe_total debe ser el total final con impuestos incluidos (usa punto decimal).
    """
    
    if archivo_subido.type == "application/pdf":
        contenido = [
            types.Part.from_bytes(data=archivo_subido.getvalue(), mime_type="application/pdf"),
            prompt
        ]
    else:
        imagen = Image.open(archivo_subido)
        contenido = [imagen, prompt]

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

def generar_pdf_mensual(df_mes, mes_seleccionado):
    ruta_pdf = f"Balance_{mes_seleccionado}.pdf"
    ruta_grafico = "temp_grafico.png"
    
    gastos = df_mes[df_mes["Tipo"] == "Gasto"]
    if not gastos.empty:
        resumen_cat = gastos.groupby("Categoria")["Mi_Parte"].sum()
        fig, ax = plt.subplots(figsize=(6, 4))
        resumen_cat.plot(kind="pie", autopct="%1.1f%%", ax=ax, startangle=90)
        ax.set_ylabel("")
        ax.set_title(f"Distribución de Gastos ({mes_seleccionado})")
        plt.tight_layout()
        plt.savefig(ruta_grafico)
        plt.close()

    c = canvas.Canvas(ruta_pdf, pagesize=letter)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, 750, f"Balance Mensual del Hogar - {mes_seleccionado}")
    
    total_entradas = df_mes[df_mes["Tipo"] == "Entrada"]["Mi_Parte"].sum()
    total_gastos = gastos["Mi_Parte"].sum()
    balance = total_entradas - total_gastos

    c.setFont("Helvetica", 12)
    c.drawString(50, 720, f"Total Entradas: {total_entradas:.2f} €")
    c.drawString(50, 700, f"Total Gastos (tu parte): {total_gastos:.2f} €")
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, 680, f"Balance Neto: {balance:.2f} €")

    if os.path.exists(ruta_grafico):
        c.drawImage(ruta_grafico, 50, 400, width=350, height=250)
        os.remove(ruta_grafico)

    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, 370, "Detalle de Movimientos:")
    c.setFont("Helvetica", 9)
    y = 350
    for _, row in df_mes.iterrows():
        if y < 50:
            c.showPage()
            y = 750
        linea = f"{row['Fecha']} | {row['Tipo']} | {row['Categoria']} | {row['Concepto']} | Total: {row['Importe_Total']}€ (Div/{row['Dividido_Entre']} -> {row['Mi_Parte']}€)"
        c.drawString(50, y, linea)
        y -= 15

    c.save()
    return ruta_pdf

# --- INTERFAZ DE USUARIO ---
st.title("📊 Gestor Inteligente de Facturas del Hogar")

with st.sidebar:
    st.header("Configuración")
    api_key = st.text_input("Tu API Key de Gemini", type="password")
    st.markdown("[Obtener API Key gratuita en Google AI Studio](https://google.com)")

col1, col2 = st.columns([1, 2])

with col1:
    st.subheader("1. Subir Factura o Ticket")
    archivo = st.file_uploader("Sube PDF, JPG o PNG", type=["pdf", "jpg", "jpeg", "png"])
    division = st.number_input("¿Entre cuántas personas se divide?", min_value=1, max_value=20, value=1, step=1)
    
    if st.button("Procesar y Guardar", type="primary"):
        if not api_key:
            st.error("Introduce tu API Key en la barra lateral.")
        elif not archivo:
            st.warning("Sube primero un archivo.")
        else:
            with st.spinner("Leyendo documento con IA..."):
                try:
                    datos = analizar_documento(archivo, api_key)
                    mi_parte = round(datos["importe_total"] / division, 2)
                    mes = datos["fecha"][:7]
                    
                    nuevo_registro = pd.DataFrame([{
                        "Fecha": datos["fecha"],
                        "Mes": mes,
                        "Tipo": datos["tipo"],
                        "Categoria": datos["categoria"],
                        "Concepto": datos["concepto"],
                        "Importe_Total": datos["importe_total"],
                        "Dividido_Entre": division,
                        "Mi_Parte": mi_parte
                    }])
                    
                    df_actual = pd.read_csv(ARCHIVO_DB)
                    df_actual = pd.concat([df_actual, nuevo_registro], ignore_index=True)
                    df_actual.to_csv(ARCHIVO_DB, index=False)
                    
                    st.success(f"Registrado: {datos['concepto']} ({datos['tipo']}) - Tu parte: {mi_parte} €")
                except Exception as e:
                    st.error(f"Error al procesar: {e}")

with col2:
    st.subheader("2. Balance Mensual y Gráficos")
    df = pd.read_csv(ARCHIVO_DB)
    
    if not df.empty:
        meses_disponibles = sorted(df["Mes"].unique(), reverse=True)
        mes_sel = st.selectbox("Selecciona el mes a consultar", meses_disponibles)
        df_mes = df[df["Mes"] == mes_sel]
        
        entradas = df_mes[df_mes["Tipo"] == "Entrada"]["Mi_Parte"].sum()
        gastos = df_mes[df_mes["Tipo"] == "Gasto"]["Mi_Parte"].sum()
        
        m1, m2, m3 = st.columns(3)
        m1.metric("Entradas", f"{entradas:.2f} €")
        m2.metric("Gastos (Tu parte)", f"{gastos:.2f} €")
        m3.metric("Balance", f"{entradas - gastos:.2f} €")
        
        gastos_cat = df_mes[df_mes["Tipo"] == "Gasto"].groupby("Categoria")["Mi_Parte"].sum()
        if not gastos_cat.empty:
            st.bar_chart(gastos_cat)
            
        st.dataframe(df_mes, use_container_width=True)
        
        if st.button("Preparar Informe PDF"):
            ruta_pdf = generar_pdf_mensual(df_mes, mes_sel)
            with open(ruta_pdf, "rb") as f:
                st.download_button(
                    label="📥 Descargar Balance en PDF",
                    data=f,
                    file_name=ruta_pdf,
                    mime="application/pdf"
                )
    else:
        st.info("Aún no hay facturas registradas. Sube la primera en el panel izquierdo.")
