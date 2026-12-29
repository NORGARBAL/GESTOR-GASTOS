import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import plotly.express as px
from funciones import (
    ARCHIVO_DB, ARCHIVO_FIJOS, COLUMNAS_DB, COLUMNAS_FIJOS,
    inicializar_db, leer_tabla, guardar_tabla, analizar_documento,
    guardar_movimiento, generar_pdf_mensual, asesor_ahorro_ia,
    aplicar_fijos_del_mes, calcular_deudas_mes, conectar_sheets
)

st.set_page_config(page_title="Finanzas Familiares Pro", page_icon="💳", layout="wide")

if "autenticado" not in st.session_state:
    st.session_state["autenticado"] = False

if not st.session_state["autenticado"]:
    st.title("🔒 Acceso Privado")
    pin = st.text_input("Introduce tu PIN de acceso", type="password")
    if st.button("Entrar", type="primary"):
        if pin == "7889":  # <-- Cambia 2026 por tu PIN
            st.session_state["autenticado"] = True
            st.rerun()
        else:
            st.error("PIN incorrecto")
    st.stop()

inicializar_db()
PERFILES = ["Yo", "Pareja", "Hijo", "Compartido Hogar"]
PAGADORES = ["Yo", "Pareja", "Cuenta Común"]

st.markdown("""
<style>
    .metric-card {
        background-color: #ffffff; border-radius: 12px; padding: 16px 20px;
        box-shadow: 0 4px 12px rgba(0,0,0,0.06); border-left: 6px solid #4F46E5;
    }
    .card-in { border-left-color: #10B981; }
    .card-out { border-left-color: #EF4444; }
    .card-bal { border-left-color: #3B82F6; }
    .metric-title { font-size: 13px; color: #6B7280; font-weight: 600; text-transform: uppercase; }
    .metric-value { font-size: 25px; font-weight: 800; color: #111827; margin-top: 4px; }
</style>
""", unsafe_allow_html=True)

api_key = st.secrets.get("GEMINI_API_KEY", "") if hasattr(st, "secrets") else ""

with st.sidebar:
    st.title("⚙️ Estado y Presupuestos")
    st.success("🔒 IA Conectada") if api_key else st.error("Falta GEMINI_API_KEY")
    st.success("☁️ Google Sheets Activo") if conectar_sheets() else st.warning("💾 Modo Local (Revisa Secrets o nombres en Google Sheets)")
    st.divider()
    st.subheader("🎯 Límite Mensual (€)")
    pres_alim = st.number_input("Alimentación (€)", min_value=50, value=400, step=25)
    pres_ocio = st.number_input("Ocio (€)", min_value=20, value=150, step=15)

st.title("💳 Control Familiar e Individual de Gastos")

# --- ALERTAS DE FACTURAS PRÓXIMAS A VENCER ---
df_all = leer_tabla("Movimientos", ARCHIVO_DB, COLUMNAS_DB)
if not df_all.empty:
    hoy = datetime.today().date()
    limite_aviso = hoy + timedelta(days=7)
    pendientes = df_all[(df_all["Tipo"] == "Gasto") & (df_all["Estado"].astype(str) == "Pendiente")]
    for _, row in pendientes.iterrows():
        try:
            f_venc = datetime.strptime(str(row["Vencimiento"])[:10], "%Y-%m-%d").date()
            if f_venc <= limite_aviso:
                dias = (f_venc - hoy).days
                txt_dias = "VENCE HOY" if dias == 0 else (f"Venció hace {abs(dias)} días" if dias < 0 else f"Vence en {dias} días ({f_venc})")
                st.warning(f"⏰ **Aviso de Factura Pendiente:** **{row['Comercio']}** ({row['Importe_Total']} €) — **{txt_dias}**")
        except Exception:
            pass

tab_subir, tab_camara, tab_manual, tab_fijos = st.tabs([
    "📁 Subir Facturas", "📸 Hacer Foto (Móvil)", "✍️ Apunte Manual", "🔁 Fijos (Hipoteca/Nómina/Préstamos)"
])

with tab_subir:
    c1, c2 = st.columns([3, 1])
    archivos = c1.file_uploader("Facturas o tickets (PDF, JPG, PNG)", type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True)
    pers_sub = c2.selectbox("¿De quién es?", PERFILES, key="p_sub")
    pag_sub = c2.selectbox("¿Quién pagó?", PAGADORES, key="pg_sub")
    div_sub = c2.number_input("Dividir entre", min_value=1, max_value=20, value=1, key="div_s")
    if c2.button("🚀 Procesar Todo", type="primary", use_container_width=True) and api_key and archivos:
        for arch in archivos:
            with st.spinner(f"Analizando {arch.name}..."):
                try:
                    d = analizar_documento(arch.getvalue(), arch.type, api_key)
                    guardar_movimiento(d["fecha"], d["vencimiento"], d["estado"], pers_sub, pag_sub, d["tipo"], d["categoria"], d["comercio"], d["desglose"], d["importe_total"], div_sub)
                except Exception as e:
                    st.error(f"Error en {arch.name}: {e}")
        st.rerun()

with tab_camara:
    col_cam, col_opt = st.columns([2, 1])
    foto = col_cam.camera_input("Haz una foto al ticket o factura")
    pers_cam = col_opt.selectbox("¿De quién es?", PERFILES, key="p_cam")
    pag_cam = col_opt.selectbox("¿Quién pagó?", PAGADORES, key="pg_cam")
    div_cam = col_opt.number_input("Dividir entre", min_value=1, max_value=20, value=1, key="div_c")
    if foto and col_opt.button("💾 Guardar Foto", type="primary", use_container_width=True):
        with st.spinner("Leyendo foto..."):
            try:
                d = analizar_documento(foto.getvalue(), foto.type, api_key)
                guardar_movimiento(d["fecha"], d["vencimiento"], d["estado"], pers_cam, pag_cam, d["tipo"], d["categoria"], d["comercio"], d["desglose"], d["importe_total"], div_cam)
                st.rerun()
            except Exception as e:
                st.error(f"Error: {e}")

with tab_manual:
    with st.form("form_manual", clear_on_submit=True):
        m1, m2, m3, m4 = st.columns(4)
        f_fecha = m1.date_input("Fecha", datetime.today())
        f_venc = m2.date_input("Vencimiento", datetime.today())
        f_est = m3.selectbox("Estado", ["Pagada", "Pendiente"])
        f_pers = m4.selectbox("¿De quién es?", PERFILES)
        m5, m6, m7, m8, m9 = st.columns([1, 1, 2, 1, 1])
        f_pag = m5.selectbox("Pagó", PAGADORES)
        f_tipo = m6.selectbox("Tipo", ["Gasto", "Entrada"])
        f_com = m7.text_input("Concepto (ej. Nómina, Pan)")
        f_imp = m8.number_input("Importe (€)", min_value=0.01, step=1.0)
        f_div = m9.number_input("Dividir /", min_value=1, max_value=20, value=1)
        f_cat = st.selectbox("Categoría", ["Alimentación", "Hipoteca/Alquiler", "Préstamos", "Electricidad", "Agua/Gas", "Transporte", "Ocio", "Salud", "Nómina", "Otros"])
        if st.form_submit_button("➕ Añadir Movimiento", use_container_width=True) and f_com:
            guardar_movimiento(str(f_fecha), str(f_venc), f_est, f_pers, f_pag, f_tipo, f_cat, f_com, "Apunte manual", f_imp, f_div)
            st.rerun()

with tab_fijos:
    st.caption("Configura aquí pagos o ingresos fijos mensuales (Hipoteca, Préstamos, Nómina fija) para que se carguen solos cada mes.")
    with st.form("form_fijos", clear_on_submit=True):
        cf1, cf2, cf3, cf4 = st.columns(4)
        fix_con = cf1.text_input("Concepto (ej. Hipoteca, Nómina)")
        fix_tipo = cf2.selectbox("Tipo", ["Gasto", "Entrada"])
        fix_cat = cf3.selectbox("Categoría", ["Hipoteca/Alquiler", "Préstamos", "Nómina", "Suministros", "Seguros", "Otros"])
        fix_pers = cf4.selectbox("¿De quién es?", PERFILES)
        cf5, cf6, cf7, cf8 = st.columns(4)
        fix_pag = cf5.selectbox("Pagador", PAGADORES)
        fix_imp = cf6.number_input("Importe (€)", min_value=1.0, step=10.0)
        fix_div = cf7.number_input("Dividir /", min_value=1, max_value=20, value=1)
        fix_dia = cf8.number_input("Día del mes", min_value=1, max_value=28, value=1)
        if st.form_submit_button("💾 Guardar Fijo", type="primary", use_container_width=True) and fix_con:
            nuevo_f = pd.DataFrame([{
                "Concepto": fix_con, "Persona": fix_pers, "Pagado_Por": fix_pag,
                "Tipo": fix_tipo, "Categoria": fix_cat, "Importe_Total": fix_imp,
                "Dividido_Entre": fix_div, "Dia_Mes": fix_dia
            }])
            df_f = leer_tabla("Fijos", ARCHIVO_FIJOS, COLUMNAS_FIJOS)
            guardar_tabla(pd.concat([df_f, nuevo_f], ignore_index=True), "Fijos", ARCHIVO_FIJOS)
            aplicar_fijos_del_mes(datetime.today().strftime("%Y-%m"))
            st.rerun()

st.divider()

mes_actual_str = datetime.today().strftime("%Y-%m")
aplicar_fijos_del_mes(mes_actual_str)
df = leer_tabla("Movimientos", ARCHIVO_DB, COLUMNAS_DB)

if df.empty:
    st.info("👋 Sube tu primera factura o añade un movimiento fijo arriba para comenzar.")
else:
    df["Mi_Parte"] = pd.to_numeric(df["Mi_Parte"], errors="coerce").fillna(0.0)
    df["Importe_Total"] = pd.to_numeric(df["Importe_Total"], errors="coerce").fillna(0.0)

    f1, f2 = st.columns(2)
    meses = sorted(list(set(df["Mes"].astype(str).unique()).union({mes_actual_str})), reverse=True)
    idx_mes = meses.index(mes_actual_str) if mes_actual_str in meses else 0
    mes_sel = f1.selectbox("📅 Mes a consultar", meses, index=idx_mes)
    vista_persona = f2.selectbox("👤 Ver cuentas de:", ["Todos (Global Hogar)"] + PERFILES)

    df_mes_full = df[df["Mes"].astype(str) == mes_sel].copy()
    if vista_persona in ["Yo", "Pareja", "Hijo"]:
        df_mes = df_mes_full[df_mes_full["Persona"].isin([vista_persona, "Compartido Hogar"])].copy()
    elif vista_persona == "Compartido Hogar":
        df_mes = df_mes_full[df_mes_full["Persona"] == "Compartido Hogar"].copy()
    else:
        df_mes = df_mes_full.copy()

    entradas = df_mes[df_mes["Tipo"] == "Entrada"]["Mi_Parte"].sum()
    gastos = df_mes[df_mes["Tipo"] == "Gasto"]["Mi_Parte"].sum()
    sobra = entradas - gastos

    k1, k2, k3 = st.columns(3)
    k1.markdown(f'<div class="metric-card card-in"><div class="metric-title">Entradas ({vista_persona})</div><div class="metric-value">+{entradas:,.2f} €</div></div>', unsafe_allow_html=True)
    k2.markdown(f'<div class="metric-card card-out"><div class="metric-title">Gastos ({vista_persona})</div><div class="metric-value">-{gastos:,.2f} €</div></div>', unsafe_allow_html=True)
    k3.markdown(f'<div class="metric-card card-bal"><div class="metric-title">Lo que sobra este mes</div><div class="metric-value">{sobra:,.2f} €</div></div>', unsafe_allow_html=True)

