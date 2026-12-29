import streamlit as st
import pandas as pd
from datetime import datetime
import plotly.express as px
from funciones import (
    ARCHIVO_DB, inicializar_db, analizar_documento,
    guardar_movimiento, generar_pdf_mensual
)

st.set_page_config(page_title="Finanzas Hogar Pro", page_icon="💳", layout="wide")
inicializar_db()
if "autenticado" not in st.session_state:
    st.session_state["autenticado"] = False

if "autenticado" not in st.session_state:
    st.session_state["autenticado"] = False

if not st.session_state["autenticado"]:
    st.title("🔒 Acceso Privado")
    pin = st.text_input("Introduce tu PIN", type="password")
    if st.button("Entrar", type="primary"):
        if pin == "7889":
            st.session_state["autenticado"] = True
            st.rerun()
        else:
            st.error("PIN incorrecto")
    st.stop()


st.markdown("""
<style>
    .metric-card {
        background-color: #ffffff; border-radius: 12px; padding: 18px 22px;
        box-shadow: 0 4px 12px rgba(0,0,0,0.06); border-left: 6px solid #4F46E5;
    }
    .card-in { border-left-color: #10B981; }
    .card-out { border-left-color: #EF4444; }
    .card-bal { border-left-color: #3B82F6; }
    .metric-title { font-size: 13px; color: #6B7280; font-weight: 600; text-transform: uppercase; }
    .metric-value { font-size: 26px; font-weight: 800; color: #111827; margin-top: 4px; }
</style>
""", unsafe_allow_html=True)

api_key = ""
try:
    api_key = st.secrets["GEMINI_API_KEY"]
except Exception:
    api_key = ""

with st.sidebar:
    st.title("⚙️ Estado del Sistema")
    if api_key:
        st.success("🔒 Conectado con IA de forma segura")
    else:
        st.error("Falta configurar GEMINI_API_KEY en Secrets")
        
st.title("💳 Control Inteligente de Gastos del Hogar")

tab_subir, tab_camara, tab_manual = st.tabs([
    "📁 Subir Facturas (Múltiple)", "📸 Hacer Foto (Móvil)", "✍️ Apunte Manual"
])

with tab_subir:
    c1, c2 = st.columns([3, 1])
    archivos = c1.file_uploader("Sube una o varias facturas (PDF, JPG, PNG)", type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True)
    div_subir = c2.number_input("Dividir entre", min_value=1, max_value=20, value=1, key="div_s")
    if c2.button("🚀 Procesar Todo", type="primary", use_container_width=True):
        if not api_key or not archivos:
            st.warning("Revisa tu API Key y sube al menos un archivo.")
        else:
            for arch in archivos:
                with st.spinner(f"Leyendo {arch.name}..."):
                    try:
                        d = analizar_documento(arch.getvalue(), arch.type, api_key)
                        parte = guardar_movimiento(d["fecha"], d["tipo"], d["categoria"], d["comercio"], d["desglose"], d["importe_total"], div_subir)
                        st.toast(f"✅ {d['comercio']}: {parte} €")
                    except Exception as e:
                        st.error(f"Error en {arch.name}: {e}")
            st.rerun()

with tab_camara:
    col_cam, col_opt = st.columns([2, 1])
    foto = col_cam.camera_input("Haz una foto al ticket o factura")
    div_cam = col_opt.number_input("Dividir entre", min_value=1, max_value=20, value=1, key="div_c")
    if foto and col_opt.button("💾 Guardar Foto", type="primary", use_container_width=True):
        if not api_key:
            st.error("Falta la API Key en el menú izquierdo.")
        else:
            with st.spinner("Analizando foto..."):
                try:
                    d = analizar_documento(foto.getvalue(), foto.type, api_key)
                    guardar_movimiento(d["fecha"], d["tipo"], d["categoria"], d["comercio"], d["desglose"], d["importe_total"], div_cam)
                    st.rerun()
                except Exception as e:
                    st.error(f"Error al leer la foto: {e}")

with tab_manual:
    with st.form("form_manual", clear_on_submit=True):
        m1, m2, m3, m4 = st.columns(4)
        f_fecha = m1.date_input("Fecha", datetime.today())
        f_tipo = m2.selectbox("Tipo", ["Gasto", "Entrada"])
        f_cat = m3.selectbox("Categoría", ["Alimentación", "Electricidad", "Agua/Gas", "Vivienda", "Transporte", "Ocio", "Salud", "Nómina", "Otros"])
        f_div = m4.number_input("Dividir entre", min_value=1, max_value=20, value=1)
        m5, m6, m7 = st.columns([2, 2, 1])
        f_com = m5.text_input("Comercio o Concepto")
        f_des = m6.text_input("Artículos / Detalle")
        f_imp = m7.number_input("Importe Total (€)", min_value=0.01, step=0.50)
        if st.form_submit_button("➕ Añadir Movimiento", use_container_width=True) and f_com:
            guardar_movimiento(str(f_fecha), f_tipo, f_cat, f_com, f_des or "Apunte manual", f_imp, f_div)
            st.rerun()

st.divider()
df = pd.read_csv(ARCHIVO_DB)

if df.empty:
    st.info("👋 Sube tu primera factura, haz una foto o añade un apunte manual para ver tus gráficos.")
else:
    meses = sorted(df["Mes"].astype(str).unique(), reverse=True)
    mes_sel = st.selectbox("📅 Mes a consultar", meses)
    df_mes = df[df["Mes"].astype(str) == mes_sel].copy()

    entradas = df_mes[df_mes["Tipo"] == "Entrada"]["Mi_Parte"].sum()
    gastos = df_mes[df_mes["Tipo"] == "Gasto"]["Mi_Parte"].sum()
    balance = entradas - gastos

    k1, k2, k3 = st.columns(3)
    k1.markdown(f'<div class="metric-card card-in"><div class="metric-title">Entradas</div><div class="metric-value">+{entradas:,.2f} €</div></div>', unsafe_allow_html=True)
    k2.markdown(f'<div class="metric-card card-out"><div class="metric-title">Gastos (Tu Parte)</div><div class="metric-value">-{gastos:,.2f} €</div></div>', unsafe_allow_html=True)
    k3.markdown(f'<div class="metric-card card-bal"><div class="metric-title">Balance Neto</div><div class="metric-value">{balance:,.2f} €</div></div>', unsafe_allow_html=True)

    g1, g2 = st.columns(2)
    df_g = df_mes[df_mes["Tipo"] == "Gasto"]
    if not df_g.empty:
        fig_pie = px.pie(df_g, values="Mi_Parte", names="Categoria", hole=0.45, title=f"Gastos por Categoría ({mes_sel})")
        fig_pie.update_traces(textposition="inside", textinfo="percent+label")
        g1.plotly_chart(fig_pie, use_container_width=True)

    res_m = df.groupby(["Mes", "Tipo"])["Mi_Parte"].sum().reset_index()
    fig_bar = px.bar(res_m, x="Mes", y="Mi_Parte", color="Tipo", barmode="group", title="Entradas vs Gastos por Mes", color_discrete_map={"Entrada": "#10B981", "Gasto": "#EF4444"})
    g2.plotly_chart(fig_bar, use_container_width=True)

    st.subheader(f"🧾 Facturas y Tickets ({mes_sel})")
    df_edit = st.data_editor(df_mes, num_rows="dynamic", use_container_width=True, key="edit_tabla")

    b1, b2 = st.columns(2)
    if b1.button("💾 Guardar Cambios de la Tabla", use_container_width=True):
        df_edit["Mes"] = df_edit["Fecha"].astype(str).str[:7]
        df_edit["Mi_Parte"] = (df_edit["Importe_Total"] / df_edit["Dividido_Entre"]).round(2)
        pd.concat([df[df["Mes"].astype(str) != mes_sel], df_edit], ignore_index=True).to_csv(ARCHIVO_DB, index=False)
        st.rerun()

    ruta_pdf = generar_pdf_mensual(df_mes, mes_sel)
    with open(ruta_pdf, "rb") as f:
        b2.download_button("📥 Descargar Balance PDF", data=f, file_name=ruta_pdf, mime="application/pdf", use_container_width=True)
