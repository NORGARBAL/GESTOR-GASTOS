import streamlit as st
import pandas as pd
import os
import json
from datetime import datetime
from PIL import Image
from google import genai
from google.genai import types
from pydantic import BaseModel
import plotly.express as px
import plotly.graph_objects as go
import matplotlib.pyplot as plt
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

# --- CONFIGURACIÓN DE PÁGINA Y ESTILO ---
st.set_page_config(page_title="Finanzas Hogar Pro", page_icon="💳", layout="wide")

st.markdown("""
<style>
    .metric-card {
        background-color: #ffffff;
        border-radius: 12px;
        padding: 18px 22px;
        box-shadow: 0 4px 12px rgba(0,0,0,0.06);
        border-left: 6px solid #4F46E5;
        margin-bottom: 10px;
    }
    .card-in { border-left-color: #10B981; }
    .card-out { border-left-color: #EF4444; }
    .card-bal { border-left-color: #3B82F6; }
    .metric-title { font-size: 14px; color: #6B7280; font-weight: 600; text-transform: uppercase; margin-bottom: 4px; }
    .metric-value { font-size: 28px; font-weight: 800; color: #111827; }
    .metric-sub { font-size: 12px; color: #9CA3AF; margin-top: 2px; }
</style>
""", unsafe_allow_html=True)

ARCHIVO_DB = "movimientos_hogar.csv"
COLUMNAS_DB = [
    "Fecha", "Mes", "Tipo", "Categoria", "Comercio",
    "Desglose", "Importe_Total", "Dividido_Entre", "Mi_Parte"
]

# --- ESTRUCTURA DE DATOS IA ---
class FacturaExtraida(BaseModel):
    fecha: str          # Formato YYYY-MM-DD
    tipo: str           # "Gasto" o "Entrada"
    categoria: str      # Ej: Alimentación, Electricidad, Agua/Gas, Vivienda, Transporte, Nómina, Ocio, Salud, Otros
    comercio: str       # Nombre exacto de la empresa o tienda
    desglose: str       # Lista breve de artículos o conceptos separados por comas
    importe_total: float

# Inicializar o migrar base de datos CSV si faltan columnas nuevas
if not os.path.exists(ARCHIVO_DB):
    pd.DataFrame(columns=COLUMNAS_DB).to_csv(ARCHIVO_DB, index=False)
else:
    df_check = pd.read_csv(ARCHIVO_DB)
    if "Comercio" not in df_check.columns:
        df_check.rename(columns={"Concepto": "Comercio"}, inplace=True)
    if "Desglose" not in df_check.columns:
        df_check["Desglose"] = "Sin desglose detallado"
    df_check = df_check[COLUMNAS_DB]
    df_check.to_csv(ARCHIVO_DB, index=False)

# --- FUNCIONES PRINCIPALES ---
def analizar_documento(archivo_bytes, mime_type, api_key):
    client = genai.Client(api_key=api_key)
    prompt = """
    Analiza esta factura, ticket o nómina. Extrae los datos solicitados con precisión:
    - Si es una compra, recibo o factura a pagar, 'tipo' es 'Gasto'.
    - Si es una nómina, transferencia recibida, abono a favor o factura emitida por el usuario, 'tipo' es 'Entrada'.
    - 'fecha' en formato YYYY-MM-DD (si no es visible, usa la fecha actual).
    - 'comercio': nombre comercial limpio de la tienda, compañía o pagador.
    - 'desglose': resume los productos o conceptos facturados separados por comas (máximo 150 caracteres).
    - 'importe_total': importe final total con impuestos incluidos (usa punto decimal).
    """
    if mime_type == "application/pdf":
        contenido = [types.Part.from_bytes(data=archivo_bytes, mime_type="application/pdf"), prompt]
    else:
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
        "Fecha": fecha,
        "Mes": mes,
        "Tipo": tipo,
        "Categoria": categoria,
        "Comercio": comercio,
        "Desglose": desglose,
        "Importe_Total": round(float(importe_total), 2),
        "Dividido_Entre": int(division),
        "Mi_Parte": mi_parte
    }])
    df_actual = pd.read_csv(ARCHIVO_DB)
    df_actual = pd.concat([df_actual, nuevo], ignore_index=True)
    df_actual.to_csv(ARCHIVO_DB, index=False)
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

    total_entradas = df_mes[df_mes["Tipo"] == "Entrada"]["Mi_Parte"].sum()
    total_gastos = gastos["Mi_Parte"].sum()
    balance = total_entradas - total_gastos

    c.setFont("Helvetica", 12)
    c.drawString(45, 720, f"Total Entradas: +{total_entradas:.2f} €")
    c.drawString(45, 702, f"Total Gastos (tu parte): -{total_gastos:.2f} €")
    c.setFont("Helvetica-Bold", 12)
    c.drawString(45, 682, f"Balance Neto del Mes: {balance:.2f} €")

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

# --- BARRA LATERAL ---
with st.sidebar:
    st.title("⚙️ Configuración")
    # Permite leer la clave desde Secrets si está guardada, o pedirla en pantalla
    clave_guardada = st.secrets.get("GEMINI_API_KEY", "") if hasattr(st, "secrets") else ""
    api_key = st.text_input("Tu API Key de Gemini", value=clave_guardada, type="password")
    if not api_key:
        st.info("Introduce tu clave de Google AI Studio para analizar facturas con IA.")
    else:
        st.success("API Key activa")

    st.divider()
    st.caption("📱 **Uso en móvil:** Usa la pestaña 'Hacer Foto' para escanear tickets directamente con la cámara de tu teléfono.")

# --- CABECERA PRINCIPAL ---
st.title("💳 Control Inteligente de Gastos del Hogar")

# --- BLOQUE SUPERIOR: ENTRADA DE DATOS EN PESTAÑAS ---
tab_subir, tab_camara, tab_manual = st.tabs([
    "📁 Subir Facturas (Múltiple)",
    "📸 Hacer Foto con Cámara (Móvil)",
    "✍️ Apunte Rápido Manual"
])

with tab_subir:
    c1, c2 = st.columns([3, 1])
    with c1:
        archivos = st.file_uploader(
            "Arrastra o selecciona una o varias facturas (PDF, JPG, PNG)",
            type=["pdf", "jpg", "jpeg", "png"],
            accept_multiple_files=True
        )
    with c2:
        div_subir = st.number_input("Dividir entre (personas)", min_value=1, max_value=20, value=1, key="div_subir")
        btn_procesar = st.button("🚀 Procesar Todo", type="primary", use_container_width=True)

    if btn_procesar:
        if not api_key:
            st.error("Falta tu API Key de Gemini en el menú izquierdo.")
        elif not archivos:
            st.warning("Selecciona al menos un archivo.")
        else:
            barra = st.progress(0)
            for idx, arch in enumerate(archivos):
                with st.spinner(f"Analizando {arch.name}..."):
                    try:
                        datos = analizar_documento(arch.getvalue(), arch.type, api_key)
                        mi_parte = guardar_movimiento(
                            datos["fecha"], datos["tipo"], datos["categoria"],
                            datos["comercio"], datos["desglose"], datos["importe_total"], div_subir
                        )
                        st.toast(f"✅ {datos['comercio']}: {mi_parte} €", icon="🧾")
                    except Exception as e:
                        st.error(f"Error en {arch.name}: {e}")
                barra.progress((idx + 1) / len(archivos))
            st.success("¡Proceso completado! Actualizando panel...")
            st.rerun()

with tab_camara:
    st.write("Enfoca el ticket o factura y pulsa el botón para capturar:")
    col_cam, col_opt = st.columns([2, 1])
    with col_cam:
        foto_camara = st.camera_input("Cámara del dispositivo")
    with col_opt:
        div_camara = st.number_input("Dividir entre (personas)", min_value=1, max_value=20, value=1, key="div_cam")
        if foto_camara is not None:
            if st.button("💾 Analizar y Guardar Foto", type="primary", use_container_width=True):
                if not api_key:
                    st.error("Falta tu API Key de Gemini en el menú izquierdo.")
                else:
                    with st.spinner("Leyendo ticket fotografiado..."):
                        try:
                            datos = analizar_documento(foto_camara.getvalue(), foto_camara.type, api_key)
                            mi_parte = guardar_movimiento(
                                datos["fecha"], datos["tipo"], datos["categoria"],
                                datos["comercio"], datos["desglose"], datos["importe_total"], div_camara
                            )
                            st.success(f"Registrado: {datos['comercio']} ({datos['categoria']}) -> Tu parte: {mi_parte} €")
