import streamlit as st
import pandas as pd
from datetime import datetime
import plotly.express as px
from funciones import (
    ARCHIVO_DB, ARCHIVO_FIJOS, inicializar_db, analizar_documento,
    guardar_movimiento, generar_pdf_mensual, asesor_ahorro_ia,
    aplicar_fijos_del_mes, calcular_deudas_mes
)

st.set_page_config(page_title="Finanzas Familiares Pro", page_icon="💳", layout="wide")

if "autenticado" not in st.session_state:
    st.session_state["autenticado"] = False

if not st.session_state["autenticado"]:
    st.title("🔒 Acceso Privado")
    pin = st.text_input("Introduce tu PIN de acceso", type="password")
    if st.button("Entrar", type="primary"):
        if pin == "7889":  # <-- Cambia 2026 por tu PIN secreto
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

st.title("💳 Control Familiar e Individual de Gastos")

tab_subir, tab_camara, tab_manual, tab_fijos = st.tabs([
    "📁 Subir Facturas", "📸 Hacer Foto (Móvil)", "✍️ Apunte Manual", "🔁 Gastos Fijos (Hipoteca/Préstamos)"
])

with tab_subir:
    c1, c2 = st.columns([3, 1])
    archivos = c1.file_uploader("Sube facturas (PDF, JPG, PNG)", type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True)
    pers_sub = c2.selectbox("¿De quién es?", PERFILES, key="p_sub")
    pag_sub = c2.selectbox("¿Quién lo pagó?", PAGADORES, key="pg_sub")
    div_sub = c2.number_input("Dividir entre", min_value=1, max_value=20, value=1, key="div_s")
    if c2.button("🚀 Procesar Todo", type="primary", use_container_width=True):
        if api_key and archivos:
            for arch in archivos:
                with st.spinner(f"Leyendo {arch.name}..."):
                    try:
                        d = analizar_documento(arch.getvalue(), arch.type, api_key)
                        guardar_movimiento(d["fecha"], pers_sub, pag_sub, d["tipo"], d["categoria"], d["comercio"], d["desglose"], d["importe_total"], div_sub)
                    except Exception as e:
                        st.error(f"Error en {arch.name}: {e}")
            st.rerun()

with tab_camara:
    col_cam, col_opt = st.columns([2, 1])
    foto = col_cam.camera_input("Haz una foto al ticket o factura")
    pers_cam = col_opt.selectbox("¿De quién es?", PERFILES, key="p_cam")
    pag_cam = col_opt.selectbox("¿Quién lo pagó?", PAGADORES, key="pg_cam")
    div_cam = col_opt.number_input("Dividir entre", min_value=1, max_value=20, value=1, key="div_c")
    if foto and col_opt.button("💾 Guardar Foto", type="primary", use_container_width=True):
        with st.spinner("Analizando foto..."):
            try:
                d = analizar_documento(foto.getvalue(), foto.type, api_key)
                guardar_movimiento(d["fecha"], pers_cam, pag_cam, d["tipo"], d["categoria"], d["comercio"], d["desglose"], d["importe_total"], div_cam)
                st.rerun()
            except Exception as e:
                st.error(f"Error al leer la foto: {e}")

with tab_manual:
    with st.form("form_manual", clear_on_submit=True):
        m1, m2, m3, m4 = st.columns(4)
        f_fecha = m1.date_input("Fecha", datetime.today())
        f_pers = m2.selectbox("¿De quién es?", PERFILES)
        f_pag = m3.selectbox("¿Quién pagó?", PAGADORES)
        f_tipo = m4.selectbox("Tipo", ["Gasto", "Entrada"])
        m5, m6, m7, m8 = st.columns([2, 2, 1, 1])
        f_cat = m5.selectbox("Categoría", ["Alimentación", "Hipoteca/Alquiler", "Préstamos", "Electricidad", "Agua/Gas", "Transporte", "Ocio", "Salud", "Nómina", "Otros"])
        f_com = m6.text_input("Comercio o Concepto")
        f_imp = m7.number_input("Importe (€)", min_value=0.01, step=1.0)
        f_div = m8.number_input("Dividir /", min_value=1, max_value=20, value=1)
        if st.form_submit_button("➕ Añadir Movimiento", use_container_width=True) and f_com:
            guardar_movimiento(str(f_fecha), f_pers, f_pag, f_tipo, f_cat, f_com, "Apunte manual", f_imp, f_div)
            st.rerun()

with tab_fijos:
    st.subheader("🔁 Configura tus pagos fijos mensuales (Hipoteca, Alquiler, Préstamos, Internet)")
    st.caption("Todo lo que guardes aquí se cargará automáticamente cada mes nuevo sin que tengas que volver a escribirlo.")
    with st.form("form_fijos", clear_on_submit=True):
        c_f1, c_f2, c_f3, c_f4 = st.columns(4)
        fix_con = c_f1.text_input("Concepto (ej. Hipoteca, Préstamo Coche)")
        fix_cat = c_f2.selectbox("Categoría", ["Hipoteca/Alquiler", "Préstamos", "Suministros", "Seguros", "Suscripciones", "Otros"])
        fix_pers = c_f3.selectbox("¿De quién es?", PERFILES)
        fix_pag = c_f4.selectbox("¿Quién lo paga?", PAGADORES)

        c_f5, c_f6, c_f7 = st.columns(3)
        fix_imp = c_f5.number_input("Cuota Mensual (€)", min_value=1.0, step=10.0)
        fix_div = c_f6.number_input("Dividir entre (personas)", min_value=1, max_value=20, value=1)
        fix_dia = c_f7.number_input("Día del mes de cobro", min_value=1, max_value=28, value=1)

        if st.form_submit_button("💾 Guardar Gasto Fijo", type="primary", use_container_width=True) and fix_con:
            nuevo_fijo = pd.DataFrame([{
                "Concepto": fix_con, "Persona": fix_pers, "Pagado_Por": fix_pag,
                "Tipo": "Gasto", "Categoria": fix_cat, "Importe_Total": fix_imp,
                "Dividido_Entre": fix_div, "Dia_Mes": fix_dia
            }])
            df_f = pd.read_csv(ARCHIVO_FIJOS)
            pd.concat([df_f, nuevo_fijo], ignore_index=True).to_csv(ARCHIVO_FIJOS, index=False)
            mes_hoy = datetime.today().strftime("%Y-%m")
            aplicar_fijos_del_mes(mes_hoy)
            st.success(f"Gasto fijo '{fix_con}' guardado y aplicado a este mes.")
            st.rerun()

    df_fijos_ver = pd.read_csv(ARCHIVO_FIJOS)
    if not df_fijos_ver.empty:
        st.write("**Tus gastos fijos activos:**")
        df_f_edit = st.data_editor(df_fijos_ver, num_rows="dynamic", use_container_width=True, key="edit_fijos")
        if st.button("Actualizar lista de fijos"):
            df_f_edit.to_csv(ARCHIVO_FIJOS, index=False)
            st.rerun()

st.divider()

# Aplicar automáticamente fijos al mes actual si aún no están
mes_actual_str = datetime.today().strftime("%Y-%m")
aplicar_fijos_del_mes(mes_actual_str)

df = pd.read_csv(ARCHIVO_DB)

if df.empty:
    st.info("👋 Configura tus gastos fijos o sube tu primera factura arriba para ver el resumen mensual.")
else:
    f1, f2 = st.columns(2)
    meses = sorted(list(set(df["Mes"].astype(str).unique()).union({mes_actual_str})), reverse=True)
    mes_sel = f1.selectbox("📅 Mes a consultar", meses)
    vista_persona = f2.selectbox("👤 Ver cuentas de:", ["Todos (Global Hogar)"] + PERFILES)

    df_mes_completo = df[df["Mes"].astype(str) == mes_sel].copy()

    # Si ves un perfil individual (ej. Yo o Pareja), incluye automáticamente su parte de Compartido Hogar
    if vista_persona in ["Yo", "Pareja", "Hijo"]:
        df_mes = df_mes_completo[
            (df_mes_completo["Persona"] == vista_persona) |
            (df_mes_completo["Persona"] == "Compartido Hogar")
        ].copy()
    elif vista_persona == "Compartido Hogar":
        df_mes = df_mes_completo[df_mes_completo["Persona"] == "Compartido Hogar"].copy()
    else:
        df_mes = df_mes_completo.copy()

    entradas = df_mes[df_mes["Tipo"] == "Entrada"]["Mi_Parte"].sum()
    gastos = df_mes[df_mes["Tipo"] == "Gasto"]["Mi_Parte"].sum()
    sobra = entradas - gastos

    k1, k2, k3 = st.columns(3)
    k1.markdown(f'<div class="metric-card card-in"><div class="metric-title">Entradas ({vista_persona})</div><div class="metric-value">+{entradas:,.2f} €</div></div>', unsafe_allow_html=True)
    k2.markdown(f'<div class="metric-card card-out"><div class="metric-title">Gastos Totales + Parte Común</div><div class="metric-value">-{gastos:,.2f} €</div></div>', unsafe_allow_html=True)
    k3.markdown(f'<div class="metric-card card-bal"><div class="metric-title">Lo que te sobra este mes</div><div class="metric-value">{sobra:,.2f} €</div></div>', unsafe_allow_html=True)

    # Aviso automático de liquidación de deudas compartidas
    saldo_deuda, total_compartido = calcular_deudas_mes(df_mes_completo)
    if total_compartido > 0:
        if saldo_deuda > 0:
            st.info(f"🤝 **Cuentas compartidas ({mes_sel}):** Has adelantado más dinero en gastos comunes. Te corresponden recuperar **{saldo_deuda:,.2f} €**.")
        elif saldo_deuda < 0:
            st.warning(f"🤝 **Cuentas compartidas ({mes_sel}):** Has pagado menos de tu parte en gastos comunes. Debes aportar **{abs(saldo_deuda):,.2f} €** para igualar cuentas.")

    g1, g2 = st.columns(2)
    df_g = df_mes[df_mes["Tipo"] == "Gasto"]
    if not df_g.empty:
        fig_pie = px.pie(df_g, values="Mi_Parte", names="Categoria", hole=0.45, title=f"En qué se va el dinero ({vista_persona})")
        fig_pie.update_traces(textposition="inside", textinfo="percent+label")
        g1.plotly_chart(fig_pie, use_container_width=True)

