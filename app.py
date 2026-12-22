import os
import io
import json
import time
import sqlite3
import hashlib
from datetime import datetime
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from fdss_engine import load_rules, evaluate_applicant, batch_reevaluasi

# ==============================================================================
# KONFIGURASI HALAMAN & GAYA ANTARMUKA PROFESIONAL
# ==============================================================================
st.set_page_config(
    page_title="SPK KIP Kuliah - Universitas Lembah Dempo",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
    html, body, [class*="css"] { font-family: 'Plus Jakarta Sans', sans-serif; }

    .hero-header {
        background: linear-gradient(135deg, #0B192C 0%, #1E3E62 60%, #2C5364 100%);
        padding: 2rem 2.5rem;
        border-radius: 18px;
        color: #FFFFFF;
        margin-bottom: 1.5rem;
        border-left: 6px solid #F59E0B;
        box-shadow: 0 12px 28px rgba(11, 25, 44, 0.18);
    }
    .hero-header h1 { font-size: 1.8rem; font-weight: 800; margin: 0 0 0.4rem 0; color: #FFFFFF; }
    .hero-header p { font-size: 0.96rem; color: #E2E8F0; margin: 0; }

    .realtime-pill {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        background: rgba(16, 185, 129, 0.18);
        border: 1px solid #10B981;
        color: #A7F3D0;
        padding: 4px 12px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-bottom: 0.75rem;
    }

    .kpi-card {
        background: #FFFFFF;
        padding: 1.2rem;
        border-radius: 14px;
        border: 1px solid #E2E8F0;
        box-shadow: 0 4px 10px rgba(0,0,0,0.03);
        text-align: center;
    }
    .kpi-card span { font-size: 0.8rem; font-weight: 600; color: #64748B; text-transform: uppercase; letter-spacing: 0.05em; }
    .kpi-card h2 { font-size: 1.85rem; font-weight: 800; margin: 0.25rem 0 0 0; color: #0F172A; }

    .role-badge {
        display: inline-block;
        padding: 0.25rem 0.75rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 700;
        text-transform: uppercase;
    }
</style>
""", unsafe_allow_html=True)

# ==============================================================================
# DATABASE RELASIONAL REAL-TIME (5 TABEL + WAL MODE)
# ==============================================================================
DB_FILE = "data_kip_persisten.db"

def hash_pwd(pwd):
    return hashlib.sha256(pwd.encode("utf-8")).hexdigest()

def get_db_connection():
    conn = sqlite3.connect(DB_FILE, timeout=30, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn

def init_database():
    conn = get_db_connection()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            nama_lengkap TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin', 'operator', 'pendaftar')),
            no_pendaftaran TEXT,
            created_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS calon_pendaftar (
            no_pendaftaran TEXT PRIMARY KEY,
            nik TEXT,
            nama_siswa TEXT NOT NULL,
            asal_sekolah TEXT,
            prodi TEXT,
            aktif_dtsen TEXT,
            desil_dtsen TEXT,
            no_kip TEXT,
            no_kks TEXT,
            pekerjaan_ayah TEXT,
            pekerjaan_ibu TEXT,
            penghasilan_ayah TEXT,
            penghasilan_ibu TEXT,
            kepemilikan_rumah TEXT,
            sumber_listrik TEXT,
            luas_tanah TEXT,
            luas_bangunan TEXT,
            sumber_air TEXT,
            mck TEXT,
            prestasi_siswa TEXT,
            jumlah_tanggungan TEXT,
            status_verifikasi TEXT DEFAULT 'Menunggu Verifikasi',
            catatan_operator TEXT DEFAULT '',
            updated_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS hasil_evaluasi_fdss (
            eval_id INTEGER PRIMARY KEY AUTOINCREMENT,
            no_pendaftaran TEXT UNIQUE,
            skor_pakar REAL,
            indeks_fuzzy REAL,
            kategori_keputusan TEXT,
            flag_gugur INTEGER,
            keterangan TEXT,
            rincian_json TEXT,
            evaluated_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS calon_penerima (
            nominasi_id INTEGER PRIMARY KEY AUTOINCREMENT,
            no_pendaftaran TEXT UNIQUE,
            nama_siswa TEXT,
            prodi TEXT,
            indeks_fuzzy REAL,
            peringkat_prodi INTEGER,
            diverifikasi_oleh TEXT,
            tanggal_nominasi TEXT,
            status_rekomendasi TEXT DEFAULT 'Direkomendasikan'
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS penetapan_final (
            sk_id INTEGER PRIMARY KEY AUTOINCREMENT,
            nomor_sk TEXT,
            no_pendaftaran TEXT UNIQUE,
            nama_siswa TEXT,
            asal_sekolah TEXT,
            prodi TEXT,
            indeks_fuzzy REAL,
            status_penetapan TEXT DEFAULT 'DITETAPKAN SEBAGAI PENERIMA KIP KULIAH',
            ditetapkan_oleh TEXT,
            tanggal_penetapan TEXT
        )
    """)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("INSERT OR IGNORE INTO users (username, password_hash, nama_lengkap, role, no_pendaftaran, created_at) VALUES (?, ?, ?, 'admin', NULL, ?)",
              ("admin", hash_pwd("adminunived2026"), "Administrator Utama SPK Unived", now_str))
    c.execute("INSERT OR IGNORE INTO users (username, password_hash, nama_lengkap, role, no_pendaftaran, created_at) VALUES (?, ?, ?, 'operator', NULL, ?)",
              ("operator", hash_pwd("unived2026"), "Operator Seleksi Kemahasiswaan", now_str))

    conn.commit()
    conn.close()

init_database()
cfg = load_rules("rules_config.json")
with get_db_connection() as _c:
    if "jarak_km" not in [r[1] for r in _c.execute("PRAGMA table_info(calon_pendaftar)")]:
        _c.execute("ALTER TABLE calon_pendaftar ADD COLUMN jarak_km REAL")

# Session State Login & Real-Time Sync
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.user_role = "publik"
    st.session_state.username = ""
    st.session_state.nama_lengkap = "Pengunjung Publik"
    st.session_state.no_pendaftaran = None
if "last_sync" not in st.session_state:
    st.session_state.last_sync = datetime.now().strftime("%H:%M:%S")

# ==============================================================================
# BANNER UTAMA DENGAN INDIKATOR REAL-TIME
# ==============================================================================
st.markdown(f"""
<div class="hero-header">
    <div class="realtime-pill">🟢 REAL-TIME DATABASE SYNC • Terakhir Sinkron: {datetime.now().strftime('%d %b %Y %H:%M:%S')} WIB</div>
    <h1>🎓 Sistem Pendukung Keputusan Seleksi KIP Kuliah</h1>
    <p><b>Universitas Lembah Dempo</b> • Metode <i>Fuzzy Decision Support System (FDSS)</i> & Sistem Pakar Terstruktur</p>
</div>
""", unsafe_allow_html=True)

# ==============================================================================
# SIDEBAR: NAVIGASI & KONTROL REAL-TIME
# ==============================================================================
with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/3135/3135715.png", width=68)
    if st.session_state.logged_in:
        role_color = {"admin": "#DC2626", "operator": "#2563EB", "pendaftar": "#059669"}.get(st.session_state.user_role, "#475569")
        st.markdown(f"<span class='role-badge' style='background:{role_color}; color:white;'>AKSES: {st.session_state.user_role.upper()}</span>", unsafe_allow_html=True)
        st.markdown(f"**{st.session_state.nama_lengkap}**")
        if st.button("🚪 Keluar (Logout)", use_container_width=True):
            st.session_state.logged_in = False
            st.session_state.user_role = "publik"
            st.session_state.username = ""
            st.session_state.nama_lengkap = "Pengunjung Publik"
            st.session_state.no_pendaftaran = None
            st.rerun()
    else:
        st.markdown("<span class='role-badge' style='background:#475569; color:white;'>AKSES: PUBLIKASI UMUM</span>", unsafe_allow_html=True)
        st.caption("Silakan login untuk mengakses portal Calon Pendaftar, Operator, atau Admin.")

    st.divider()
    nav_options = ["🌐 Publikasi Umum & Analitik Data"]
    if not st.session_state.logged_in:
        nav_options.append("🔐 Login / Registrasi Akun")
    elif st.session_state.user_role == "pendaftar":
        nav_options.append("🎓 Portal Calon Pendaftar KIP")
    elif st.session_state.user_role == "operator":
        nav_options.append("📋 Portal Operator Seleksi")
    elif st.session_state.user_role == "admin":
        nav_options.extend(["🛡️ Portal Administrator", "📋 Portal Operator Seleksi"])

    selected_portal = st.radio("Navigasi Antarmuka:", nav_options)

    st.divider()
    st.markdown("**⚡ Kontrol Sinkronisasi Real-Time**")
    live_auto_refresh = st.toggle("Aktifkan Auto-Refresh (Setiap 10 Detik)", value=False)
    if st.button("🔄 Sinkronkan Data Sekarang", use_container_width=True):
        st.session_state.last_sync = datetime.now().strftime("%H:%M:%S")
        st.rerun()
    st.caption(f"Engine: FDSS `v{cfg['version']}` | SQLite WAL Active")


# ==============================================================================
# PORTAL 1: PUBLIKASI UMUM & ANALITIK VISUAL MENDALAM
# ==============================================================================
if selected_portal == "🌐 Publikasi Umum & Analitik Data":
    conn = get_db_connection()
    df_pendaftar_pub = pd.read_sql_query("SELECT * FROM calon_pendaftar", conn)
    df_final_pub = pd.read_sql_query("SELECT * FROM penetapan_final ORDER BY indeks_fuzzy DESC", conn)
    conn.close()

    st.subheader("📢 Portal Informasi & Transparansi Seleksi KIP Kuliah")
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.markdown(f"<div class='kpi-card'><span>Total Pendaftar Masuk</span><h2>{len(df_pendaftar_pub)}</h2></div>", unsafe_allow_html=True)
    with k2:
        terverif = len(df_pendaftar_pub[df_pendaftar_pub["status_verifikasi"] == "Terverifikasi"]) if not df_pendaftar_pub.empty else 0
        st.markdown(f"<div class='kpi-card'><span>Berkas Terverifikasi</span><h2 style='color:#2563EB;'>{terverif}</h2></div>", unsafe_allow_html=True)
    with k3:
        ditetapkan = len(df_final_pub)
        st.markdown(f"<div class='kpi-card'><span>Penerima Ditetapkan SK</span><h2 style='color:#059669;'>{ditetapkan}</h2></div>", unsafe_allow_html=True)
    with k4:
        prodi_count = df_pendaftar_pub["prodi"].nunique() if not df_pendaftar_pub.empty else 0
        st.markdown(f"<div class='kpi-card'><span>Program Studi Terlibat</span><h2 style='color:#D97706;'>{prodi_count}</h2></div>", unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)
    tab_sk, tab_grafik, tab_cek = st.tabs([
        "🏆 Pengumuman Hasil Penetapan Final (SK)",
        "📊 Visualisasi & Penjelasan Detail Analisis Data",
        "🔎 Cek Status Kelulusan Cepat"
    ])

    with tab_sk:
        st.markdown("#### Daftar Resmi Penerima Bantuan Pendidikan KIP Kuliah Universitas Lembah Dempo")
        if df_final_pub.empty:
            st.info("Pengumuman penetapan final SK Rektor belum dipublikasikan oleh Administrator.")
        else:
            df_tampil_sk = df_final_pub[["nomor_sk", "no_pendaftaran", "nama_siswa", "asal_sekolah", "prodi", "indeks_fuzzy", "status_penetapan", "tanggal_penetapan"]].copy()
            df_tampil_sk.insert(0, "No", range(1, len(df_tampil_sk) + 1))
            st.dataframe(df_tampil_sk, use_container_width=True, hide_index=True)

    with tab_grafik:
        if not df_pendaftar_pub.empty:
            conn_viz = get_db_connection()
            df_viz_full = pd.read_sql_query("""
                SELECT p.no_pendaftaran, p.nama_siswa, p.prodi, p.desil_dtsen, p.aktif_dtsen,
                       p.pekerjaan_ayah, p.penghasilan_ayah, p.kepemilikan_rumah, p.jumlah_tanggungan,
                       e.skor_pakar, e.indeks_fuzzy, e.kategori_keputusan, e.keterangan
                FROM calon_pendaftar p
                LEFT JOIN hasil_evaluasi_fdss e ON p.no_pendaftaran = e.no_pendaftaran
            """, conn_viz)
            conn_viz.close()

            st.markdown("#### 📈 Analitik Visual & Penjelasan Akademik Mendalam Metode FDSS")
            st.info("Setiap grafik dilengkapi **Interpretasi Statistik & Akademik Otomatis** yang diperbarui secara real-time mengikuti data terbaru yang masuk ke database.")

            total_n = len(df_viz_full)
            prodi_counts = df_viz_full["prodi"].value_counts()
            top_prodi = prodi_counts.index[0] if not prodi_counts.empty else "-"
            top_prodi_pct = round((prodi_counts.iloc[0] / total_n) * 100, 1) if not prodi_counts.empty else 0

            desil_counts = df_viz_full["desil_dtsen"].value_counts()
            top_desil = desil_counts.index[0] if not desil_counts.empty else "-"
            gugur_desil_n = len(df_viz_full[df_viz_full["kategori_keputusan"] == "GUGUR ADMINISTRATIF"])

            mean_fuzzy = round(df_viz_full["indeks_fuzzy"].mean(), 4)
            median_fuzzy = round(df_viz_full["indeks_fuzzy"].median(), 4)
            std_fuzzy = round(df_viz_full["indeks_fuzzy"].std(), 4) if total_n > 1 else 0.0
            layak_total = len(df_viz_full[df_viz_full["kategori_keputusan"].isin(["SANGAT LAYAK", "LAYAK"])])
            layak_pct = round((layak_total / total_n) * 100, 1)

            c_g1, c_g2 = st.columns(2)
            with c_g1:
                fig_prodi = px.pie(
                    df_viz_full, names="prodi", hole=0.48,
                    title="1. Proporsi Pendaftar Berdasarkan Program Studi",
                    color_discrete_sequence=px.colors.qualitative.Bold
                )
                fig_prodi.update_traces(textposition="inside", textinfo="percent+label")
                st.plotly_chart(fig_prodi, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 1 (Sebaran Program Studi)", expanded=True):
                    st.markdown(f"""
                    * **Temuan Utama:** Dari total **{total_n} pendaftar**, Program Studi **{top_prodi}** memiliki konsentrasi peminat tertinggi sebesar **{prodi_counts.iloc[0]} mahasiswa ({top_prodi_pct}%)**.
                    * **Implikasi Alokasi Kuota:** Distribusi ini menjadi dasar pertimbangan bagi Wakil Rektor Bidang Kemahasiswaan dan Admin Seleksi dalam memproporsikan kuota penetapan final agar merata di seluruh program studi Universitas Lembah Dempo.
                    """)

            with c_g2:
                fig_desil = px.bar(
                    df_viz_full["desil_dtsen"].value_counts().reset_index(),
                    x="desil_dtsen", y="count", color="desil_dtsen", text_auto=True,
                    title="2. Sebaran Pendaftar Berdasarkan Kategori Desil DTSEN",
                    labels={"desil_dtsen": "Kategori Desil", "count": "Jumlah Mahasiswa"},
                    color_discrete_sequence=px.colors.sequential.Viridis
                )
                fig_desil.update_layout(showlegend=False)
                st.plotly_chart(fig_desil, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 2 (Stratifikasi Desil DTSEN)", expanded=True):
                    st.markdown(f"""
                    * **Dominasi Stratifikasi:** Kelompok terbanyak berada pada kategori **{top_desil}** ({desil_counts.iloc[0]} pendaftar).
                    * **Filter Ketat Sistem Pakar:** Terdeteksi sebanyak **{gugur_desil_n} pendaftar** berada pada **Desil 5–10** yang secara otomatis diberikan status *Tidak Memenuhi Syarat (Gugur Mutlak)* sesuai regulasi prioritas kemiskinan ekstrem/rentan miskin.
                    """)

            c_g3, c_g4 = st.columns(2)
            with c_g3:
                fig_hist = px.histogram(
                    df_viz_full, x="indeks_fuzzy", color="kategori_keputusan", nbins=20,
                    title="3. Distribusi Indeks Kelayakan Fuzzy & Ambang Keputusan",
                    labels={"indeks_fuzzy": "Indeks Kelayakan Fuzzy (0.00 - 1.00)", "count": "Frekuensi"},
                    color_discrete_sequence=px.colors.qualitative.Prism
                )
                fig_hist.add_vline(x=cfg["fuzzy_membership"]["layak_min"], line_dash="dash", line_color="#DC2626", annotation_text="Batas Layak")
                fig_hist.add_vline(x=cfg["fuzzy_membership"]["sangat_layak_min"], line_dash="dot", line_color="#059669", annotation_text="Sangat Layak")
                st.plotly_chart(fig_hist, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 3 (Statistik Defuzzifikasi)", expanded=True):
                    st.markdown(f"""
                    * **Ukuran Pemusatan & Sebaran:** Nilai rata-rata (*Mean*) Indeks Kelayakan Fuzzy seluruh pendaftar adalah **{mean_fuzzy}** dengan nilai tengah (*Median*) **{median_fuzzy}** dan simpangan baku (*Std. Dev*) **{std_fuzzy}**.
                    * **Tingkat Kelayakan:** Sebanyak **{layak_total} mahasiswa ({layak_pct}%)** melampaui garis ambang batas minimal kelayakan (`μ ≥ {cfg['fuzzy_membership']['layak_min']}`), sedangkan pendaftar dengan indeks `0.00` merupakan kelompok yang tereliminasi pada tahap *crisp filtering* (Desil 5–10).
                    """)

            with c_g4:
                fig_sun = px.sunburst(
                    df_viz_full.fillna("Tidak Diketahui"),
                    path=["prodi", "kategori_keputusan", "desil_dtsen"],
                    title="4. Hirarki Pemetaan Prodi → Keputusan FDSS → Desil DTSEN",
                    color="indeks_fuzzy",
                    color_continuous_scale="RdYlGn"
                )
                st.plotly_chart(fig_sun, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 4 (Audit Multi-Level Hierarki)", expanded=True):
                    st.markdown("""
                    * **Cara Membaca Diagram Sunburst:** Lingkaran terdalam merepresentasikan **Program Studi**, cincin tengah menunjukkan **Hasil Keputusan FDSS**, dan cincin terluar memvalidasi **Komposisi Desil DTSEN**.
                    * **Transparansi Keputusan:** Warna **hijau tua** menandakan konsentrasi kandidat dengan indeks kelayakan mendekati `1.00` (Desil 1–2 dengan kepemilikan KIP/KKS aktif), memastikan tidak ada anomali kelulusan pada desil tinggi.
                    """)

            c_g5, c_g6 = st.columns(2)
            with c_g5:
                fig_box = px.box(
                    df_viz_full, x="desil_dtsen", y="skor_pakar", color="desil_dtsen", points="all",
                    title="5. Analisis Sebaran & Outlier Skor Pakar per Kelompok Desil",
                    labels={"desil_dtsen": "Kelompok Desil DTSEN", "skor_pakar": "Total Skor Pakar (Poin)"}
                )
                fig_box.update_layout(showlegend=False)
                st.plotly_chart(fig_box, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 5 (Analisis Box-Plot & Variansi)", expanded=True):
                    st.markdown("""
                    * **Daya Pembeda (*Discriminatory Power*):** Diagram *Box-Plot* membuktikan adanya pemisahan klaster skor yang tegas antar-Desil berkat suntikan bobot khusus (`Desil 1 = +150`, `Desil 2 = +100`, `Desil 3 = +70`, `Desil 4 = +30`).
                    * **Peran Variabel Pendukung:** Titik-titik *outlier* atas di dalam satu kelompok Desil yang sama menunjukkan pendaftar yang memiliki akumulasi skor tinggi dari variabel sekunder (kepemilikan KIP/KKS, penghasilan orang tua nol, serta kondisi rumah menumpang/sanitasi berbagi).
                    """)

            with c_g6:
                fig_mf = go.Figure()
                fig_mf.add_trace(go.Scatter(x=[0, 0.25, 0.40, 0.45], y=[1, 1, 0, 0], mode="lines", name="Kurang Layak", fill="tozeroy"))
                fig_mf.add_trace(go.Scatter(x=[0.35, 0.45, 0.55, 0.60], y=[0, 1, 1, 0], mode="lines", name="Dipertimbangkan", fill="tozeroy"))
                fig_mf.add_trace(go.Scatter(x=[0.50, 0.60, 0.75, 0.80], y=[0, 1, 1, 0], mode="lines", name="Layak", fill="tozeroy"))
                fig_mf.add_trace(go.Scatter(x=[0.70, 0.80, 1.0, 1.0], y=[0, 1, 1, 1], mode="lines", name="Sangat Layak", fill="tozeroy"))
                fig_mf.update_layout(
                    title="6. Kurva Derajat Keanggotaan Himpunan Fuzzy (Membership Function)",
                    xaxis_title="Domain Indeks Kelayakan (μ)",
                    yaxis_title="Derajat Keanggotaan [0, 1]",
                    legend=dict(orientation="h", y=-0.25)
                )
                st.plotly_chart(fig_mf, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 6 (Model Matematis Fuzzy)", expanded=True):
                    st.markdown("""
                    * **Representasi Kurva Trapesium & Bahu:** Grafik ini memodelkan fungsi keanggotaan $\mu(x)$ yang mentransformasikan skor pakar (*crisp*) menjadi derajat keanggotaan linguistik pada rentang $[0, 1]$.
                    * **Zona Transisi (*Overlapping Region*):** Area perpotongan antar-kurva menangani ketidakpastian (*ambiguity*) pada batas nilai antar-kriteria sosial ekonomi, sehingga keputusan sistem lebih fleksibel dan adil dibandingkan sistem *cut-off* biner konvensional.
                    """)

            c_g7, c_g8 = st.columns(2)
            with c_g7:
                df_cross = df_viz_full.groupby(["penghasilan_ayah", "kategori_keputusan"]).size().reset_index(name="jumlah")
                fig_stack = px.bar(
                    df_cross, x="penghasilan_ayah", y="jumlah", color="kategori_keputusan", barmode="stack",
                    title="7. Analisis Komposisi Tingkat Penghasilan Ayah vs Keputusan FDSS",
                    labels={"penghasilan_ayah": "Kategori Penghasilan Ayah", "jumlah": "Jumlah Pendaftar"}
                )
                st.plotly_chart(fig_stack, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 7 (Validasi Sensitivitas Ekonomi)", expanded=True):
                    st.markdown("""
                    * **Korelasi Tingkat Pendapatan:** Pendaftar dengan kategori orang tua *Tidak Berpenghasilan* atau *< Rp 1.000.000/bulan* mendominasi proporsi kategori **Sangat Layak** dan **Layak**.
                    * **Konsistensi Keadilan:** Sebaliknya, kelompok dengan penghasilan di atas Rp 2.500.000/bulan cenderung tergeser ke kategori *Dipertimbangkan* atau *Kurang Layak* kecuali memiliki faktor pemberat ekstrem (jumlah tanggungan > 6 jiwa atau tercatat aktif pada Desil 1 DTSEN).
                    """)

            with c_g8:
                fig_scatter = px.scatter(
                    df_viz_full, x="skor_pakar", y="indeks_fuzzy", color="kategori_keputusan",
                    size="skor_pakar", hover_data=["nama_siswa", "prodi", "desil_dtsen"],
                    title="8. Pemetaan Korelasi Skor Pakar (Crisp) vs Indeks Defuzzifikasi",
                    labels={"skor_pakar": "Total Skor Pakar (Poin)", "indeks_fuzzy": "Indeks Kelayakan Fuzzy"}
                )
                st.plotly_chart(fig_scatter, use_container_width=True)
                with st.expander("📖 Penjelasan Detail Grafik 8 (Verifikasi Linieritas & Veto Rule)", expanded=True):
                    st.markdown("""
                    * **Hubungan Monotonik Positif:** Untuk seluruh kandidat yang lolos validasi Desil (Desil 1–4), kenaikan total *Skor Pakar* berbanding lurus secara linier terhadap peningkatan *Indeks Kelayakan Fuzzy*.
                    * **Deteksi Anomali Veto Rule:** Titik-titik yang berada pada sumbu dasar (`Indeks Fuzzy = 0.00`) meskipun memiliki *Skor Pakar* di atas 200 poin merupakan bukti bekerjanya **Aturan Veto Mutlak** terhadap pendaftar Desil 5–10.
                    """)
        else:
            st.warning("Data pendaftar masih kosong.")

    with tab_cek:
        cari_no = st.text_input("Masukkan Nomor Pendaftaran KIP Anda:", placeholder="Contoh: KIP2026-0001")
        if st.button("🔍 Periksa Status Seleksi"):
            conn = get_db_connection()
            df_cek = pd.read_sql_query("""
                SELECT p.no_pendaftaran, p.nama_siswa, p.prodi, p.status_verifikasi,
                       e.skor_pakar, e.indeks_fuzzy, e.kategori_keputusan,
                       f.status_penetapan, f.nomor_sk
                FROM calon_pendaftar p
                LEFT JOIN hasil_evaluasi_fdss e ON p.no_pendaftaran = e.no_pendaftaran
                LEFT JOIN penetapan_final f ON p.no_pendaftaran = f.no_pendaftaran
                WHERE p.no_pendaftaran = ?
            """, conn, params=(cari_no.strip(),))
            conn.close()

            if df_cek.empty:
                st.error("Nomor pendaftaran tidak ditemukan dalam database.")
            else:
                r = df_cek.iloc[0]
                st.success(f"Ditemukan: **{r['nama_siswa']}** ({r['prodi']})")
                c_s1, c_s2, c_s3 = st.columns(3)
                c_s1.metric("Status Verifikasi Berkas", r["status_verifikasi"])
                c_s2.metric("Indeks Kelayakan FDSS", f"{r['indeks_fuzzy']} ({r['kategori_keputusan']})")
                c_s3.metric("Status Penetapan Final", r["status_penetapan"] if pd.notna(r["status_penetapan"]) else "Dalam Proses Seleksi")


# ==============================================================================
# PORTAL 2: LOGIN & REGISTRASI AKUN
# ==============================================================================
elif selected_portal == "🔐 Login / Registrasi Akun":
    col_l1, col_l2 = st.columns(2)
    with col_l1:
        st.subheader("🔑 Masuk ke Sistem")
        with st.form("form_login_sistem"):
            in_user = st.text_input("Username / Nomor Pendaftaran")
            in_pass = st.text_input("Password", type="password")
            btn_login = st.form_submit_button("Masuk Sekarang", use_container_width=True)

        if btn_login:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("SELECT username, nama_lengkap, role, no_pendaftaran FROM users WHERE username = ? AND password_hash = ?",
                        (in_user.strip(), hash_pwd(in_pass)))
            user_row = cur.fetchone()
            conn.close()

            if user_row:
                st.session_state.logged_in = True
                st.session_state.username = user_row[0]
                st.session_state.nama_lengkap = user_row[1]
                st.session_state.user_role = user_row[2]
                st.session_state.no_pendaftaran = user_row[3]
                st.rerun()
            else:
                st.error("Username atau password salah.")

    with col_l2:
        st.subheader("📝 Buat Akun Calon Pendaftar Baru")
        with st.form("form_registrasi_pendaftar"):
            reg_nama = st.text_input("Nama Lengkap Sesuai Ijazah/KTP")
            reg_nik = st.text_input("NIK (16 Digit)")
            reg_pass = st.text_input("Buat Password Akun", type="password")
            btn_reg = st.form_submit_button("Daftar & Dapatkan Nomor Pendaftaran", use_container_width=True)

        if btn_reg:
            if not reg_nama.strip() or not reg_pass.strip():
                st.error("Nama lengkap dan password wajib diisi.")
            else:
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM calon_pendaftar")
                urut = cur.fetchone()[0] + 1
                no_pend_baru = f"KIP2026-{str(urut).zfill(4)}"
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                cur.execute("""
                    INSERT INTO users (username, password_hash, nama_lengkap, role, no_pendaftaran, created_at)
                    VALUES (?, ?, ?, 'pendaftar', ?, ?)
                """, (no_pend_baru, hash_pwd(reg_pass), reg_nama.strip(), no_pend_baru, now_str))

                cur.execute("""
                    INSERT INTO calon_pendaftar (no_pendaftaran, nik, nama_siswa, status_verifikasi, updated_at)
                    VALUES (?, ?, ?, 'Belum Melengkapi Biodata', ?)
                """, (no_pend_baru, reg_nik.strip(), reg_nama.strip(), now_str))

                conn.commit()
                conn.close()
                st.success(f"Registrasi berhasil! Nomor Pendaftaran (Username) Anda: **{no_pend_baru}**. Silakan login di panel sebelah kiri.")


# ==============================================================================
# PORTAL 3: KHUSUS CALON PENDAFTAR KIP KULIAH
# ==============================================================================
elif selected_portal == "🎓 Portal Calon Pendaftar KIP":
    no_pend = st.session_state.no_pendaftaran
    st.subheader(f"🎓 Portal Mahasiswa Calon Penerima KIP Kuliah • ID: `{no_pend}`")

    conn = get_db_connection()
    df_me = pd.read_sql_query("SELECT * FROM calon_pendaftar WHERE no_pendaftaran = ?", conn, params=(no_pend,))
    df_eval_me = pd.read_sql_query("SELECT * FROM hasil_evaluasi_fdss WHERE no_pendaftaran = ?", conn, params=(no_pend,))
    df_sk_me = pd.read_sql_query("SELECT * FROM penetapan_final WHERE no_pendaftaran = ?", conn, params=(no_pend,))
    conn.close()

    me = df_me.iloc[0] if not df_me.empty else {}

    tab_biodata, tab_hasil_saya = st.tabs(["📝 Lengkapi / Perbarui Formulir KIP Kuliah", "📊 Hasil Evaluasi FDSS & Status SK Saya"])

    with tab_biodata:
        with st.form("form_lengkapi_kip"):
            c1, c2, c3 = st.columns(3)
            with c1:
                nama_s = st.text_input("Nama Lengkap", value=me.get("nama_siswa", st.session_state.nama_lengkap))
                nik_s = st.text_input("NIK", value=str(me.get("nik") or ""))
                sekolah_s = st.text_input("Asal Sekolah", value=str(me.get("asal_sekolah") or ""))
                prodi_s = st.selectbox("Pilihan Program Studi", ["Informatika", "Sistem Informasi", "Manajemen", "Akuntansi", "Bisnis Digital"])
                dtsen_s = st.selectbox("Status Aktif DTSEN", ["Aktif", "Tidak Aktif"])
                desil_s = st.selectbox("Desil DTSEN", ["Desil 1", "Desil 2", "Desil 3", "Desil 4", "Desil 5", "Desil 6", "Desil 7", "Desil 8", "Desil 9", "Desil 10", "Tidak Terdaftar"])
                kip_s = st.text_input("No. KIP (Isi '-' jika tidak ada)", value=str(me.get("no_kip") or "-"))
                kks_s = st.text_input("No. KKS (Isi '-' jika tidak ada)", value=str(me.get("no_kks") or "-"))

            with c2:
                pk_list = [
                    "Belum / Tidak Bekerja", "Ibu Rumah Tangga", "Buruh Harian Lepas", "Buruh Tani / Perkebunan",
                    "Buruh Nelayan / Perikanan", "Buruh Peternakan", "Pembantu Rumah Tangga",
                    "Tukang Gigi", "Tabib", "Paraji", "Mekanik", "Sopir", "Tukang Listrik", "Tukang Batu",
                    "Tukang Kayu", "Tukang Las / Pandai Besi", "Tukang Sol Sepatu", "Tukang Jahit",
                    "Tukang Cukur", "Penata Rambut", "Penata Rias", "Penata Busana", "Seniman",
                    "Ustadz / Mubaligh", "Perdagangan", "Pedagang", "Petani / Pekebun", "Peternak",
                    "Nelayan / Perikanan", "Industri", "Konstruksi", "Transportasi", "Guru", "Perawat",
                    "Bidan", "Karyawan Swasta", "Karyawan Honorer", "Tenaga Tata Usaha", "Operator",
                    "Wartawan", "Pensiunan"
                ]
                pk_ayah = st.selectbox("Pekerjaan Ayah", [p for p in pk_list if p != "Ibu Rumah Tangga"])
                pk_ibu = st.selectbox("Pekerjaan Ibu", pk_list)
                ph_opts = [
                    "Tidak Berpenghasilan", "< Rp 1.000.000 / bulan",
                    "Rp 1.000.000 – Rp 2.500.000 / bulan", "Rp 2.500.001 – Rp 4.000.000 / bulan",
                    "> Rp 4.000.000 / bulan"
                ]
                ph_ayah = st.selectbox("Tingkat Penghasilan Ayah", ph_opts)
                ph_ibu = st.selectbox("Tingkat Penghasilan Ibu", ph_opts)
                tanggungan_s = st.selectbox("Jumlah Tanggungan", [">6", "5", "4", "3", "2", "1"])
                prestasi_s = st.selectbox("Prestasi Siswa", ["Tingkat Nasional", "Tingkat Provinsi", "Tingkat Kabupaten/Kota", "Tingkat Sekolah", "Tidak Ada Prestasi"])

            with c3:
                rumah_s = st.selectbox("Kepemilikan Rumah", ["Bebas Sewa / Menumpang", "Kontrak / Sewa", "Milik Sendiri", "Rumah Dinas"])
                listrik_s = st.selectbox("Sumber Listrik", ["Tidak Ada Listrik", "Menumpang (Sambungan dari pihak lain)", "Genset / Mandiri", "PLN"])
                tanah_s = st.selectbox("Luas Tanah", ["Tidak Memiliki Tanah (0 M2)", "Sangat Sempit / Padat (< 50 M2)", "Sederhana / Standar Subsidi (50-100 M2)", "Menengah Luas (101-200 M2)", "Sangat Luas (> 200 M2)"])
                bangunan_s = st.selectbox("Sumber / Luas Bangunan", ["Sangat Sempit / Hunian Darurat (< 21 M2)", "Kecil / Standar MBR (21 - 36 M2)", "Sederhana Menengah (37-60 M2)", "Menengah Luas (61-100 M2)", "Besar (> 100 M2)"])
                air_s = st.selectbox("Sumber Air", ["Mata Air", "Sungai / Danau / Waduk", "Air Hujan", "Sumur Gali Terlindung", "Sumur Gali Tidak Terlindung", "Sumur Bor / Pompa Listrik", "Air Isi Ulang (Depot)", "Air Kemasan Bermerek", "Leding / PDAM"])
                mck_s = st.selectbox("MCK", ["Berbagi Pakai", "Kepemilikan Sendiri Diluar", "Kepemilikan Sendiri Didalam"])

            jarak_s = st.number_input("Jarak Pusat Kota (KM)", 1, 60, 10)
            btn_simpan_mhs = st.form_submit_button("💾 Simpan Data & Hitung Kelayakan FDSS Secara Real-Time", use_container_width=True)

        if btn_simpan_mhs:
            payload = {
                "Aktif DTSEN": dtsen_s, "Desil DTSEN": desil_s, "No. KIP": kip_s, "No. KKS": kks_s,
                "Pekerjaan Ayah": pk_ayah, "Pekerjaan Ibu": pk_ibu,
                "Penghasilan Ayah": ph_ayah, "Penghasilan Ibu": ph_ibu,
                "Kepemilikan Rumah": rumah_s, "Sumber Listrik": listrik_s,
                "Luas Tanah": tanah_s, "Luas Bangunan": bangunan_s,
                "Sumber Air": air_s, "MCK": mck_s,
                "Prestasi Siswa": prestasi_s, "Jumlah Tanggungan": tanggungan_s, "Jarak Pusat Kota (KM)": jarak_s
            }
            res = evaluate_applicant(payload, cfg)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            conn = get_db_connection()
            conn.execute("""
                INSERT OR REPLACE INTO calon_pendaftar (
                    no_pendaftaran, nik, nama_siswa, asal_sekolah, prodi, aktif_dtsen, desil_dtsen,
                    no_kip, no_kks, pekerjaan_ayah, pekerjaan_ibu, penghasilan_ayah, penghasilan_ibu,
                    kepemilikan_rumah, sumber_listrik, luas_tanah, luas_bangunan, sumber_air, mck,
                    prestasi_siswa, jumlah_tanggungan, status_verifikasi, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Menunggu Verifikasi', ?)
            """, (
                no_pend, nik_s, nama_s, sekolah_s, prodi_s, dtsen_s, desil_s, kip_s, kks_s,
                pk_ayah, pk_ibu, ph_ayah, ph_ibu, rumah_s, listrik_s, tanah_s, bangunan_s,
                air_s, mck_s, prestasi_s, tanggungan_s, now_str
            ))
            conn.execute("""
                INSERT OR REPLACE INTO hasil_evaluasi_fdss (
                    no_pendaftaran, skor_pakar, indeks_fuzzy, kategori_keputusan,
                    flag_gugur, keterangan, rincian_json, evaluated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                no_pend, res["Skor_Pakar"], res["Indeks_Fuzzy"], res["Kategori_Keputusan"],
                1 if res["Flag_Gugur"] else 0, res["Keterangan"], json.dumps(res["Detail_Poin"]), now_str
            ))
            conn.execute("UPDATE calon_pendaftar SET jarak_km = ? WHERE no_pendaftaran = ?", (jarak_s, no_pend))
            batch_reevaluasi(conn, cfg)
            conn.commit()
            conn.close()
            st.success("Data pendaftaran Anda telah tersimpan secara real-time di database dan dievaluasi oleh mesin FDSS!")
            st.rerun()

    with tab_hasil_saya:
        if df_eval_me.empty:
            st.info("Anda belum melengkapi biodata pengajuan KIP Kuliah.")
        else:
            ev = df_eval_me.iloc[0]
            col_m1, col_m2 = st.columns([1, 1.3])
            with col_m1:
                fig_gauge = go.Figure(go.Indicator(
                    mode="gauge+number",
                    value=float(ev["indeks_fuzzy"]),
                    domain={"x": [0, 1], "y": [0, 1]},
                    title={"text": f"Indeks Fuzzy ({ev['kategori_keputusan']})"},
                    gauge={
                        "axis": {"range": [0, 1]},
                        "bar": {"color": "#1E3E62"},
                        "steps": [
                            {"range": [0, 0.40], "color": "#FEE2E2"},
                            {"range": [0.40, 0.55], "color": "#FEF3C7"},
                            {"range": [0.55, 0.75], "color": "#DBEAFE"},
                            {"range": [0.75, 1.0], "color": "#D1FAE5"}
                        ]
                    }
                ))
                fig_gauge.update_layout(height=300, margin=dict(t=40, b=10))
                st.plotly_chart(fig_gauge, use_container_width=True)
                st.metric("Skor Pakar Total", f"{ev['skor_pakar']} Poin")
                st.info(f"**Status Verifikasi Operator:** {me.get('status_verifikasi', '-')}")

            with col_m2:
                rincian = json.loads(ev["rincian_json"])
                df_rad = pd.DataFrame({"Kriteria": list(rincian.keys()), "Poin": list(rincian.values())})
                fig_rad = px.line_polar(df_rad, r="Poin", theta="Kriteria", line_close=True, title="Profil Kontribusi Kriteria Anda")
                fig_rad.update_traces(fill="toself", line_color="#059669")
                fig_rad.update_layout(height=320)
                st.plotly_chart(fig_rad, use_container_width=True)

                dim_tertinggi = max(rincian, key=rincian.get) if rincian else "-"
                st.info(f"💡 **Diagnosis Otomatis Profil Anda:** Kontribusi bobot terbesar pada evaluasi Anda berasal dari dimensi **{dim_tertinggi}** ({rincian.get(dim_tertinggi, 0)} poin). Status validasi akhir: *{ev['keterangan']}*.")

            if not df_sk_me.empty:
                st.success(f"🎉 SELAMAT! Anda telah ditetapkan dalam SK Final Nomor **{df_sk_me.iloc[0]['nomor_sk']}** sebagai Penerima KIP Kuliah Universitas Lembah Dempo.")


# ==============================================================================
# PORTAL 4: KHUSUS OPERATOR SELEKSI
# ==============================================================================
elif selected_portal == "📋 Portal Operator Seleksi":
    st.subheader("📋 Portal Operator Verifikasi & Seleksi KIP Kuliah")
    with st.expander("🔮 Simulasi What-If: geser ambang fuzzy_membership"):
        fm = cfg["fuzzy_membership"]
        amb = st.slider("Ambang LAYAK (simulasi)", 0.0, 1.0, float(fm["layak_min"]), 0.01)
        kuota_sim = st.number_input("Kuota", 1, 1000, 25)
        with get_db_connection() as cs:
            ds = pd.read_sql_query("SELECT indeks_fuzzy FROM hasil_evaluasi_fdss WHERE flag_gugur = 0", cs)
        lolos, awal = int((ds.indeks_fuzzy >= amb).sum()), int((ds.indeks_fuzzy >= fm["layak_min"]).sum())
        st.metric("Lolos ambang", lolos, lolos - awal)
        st.caption(f"Sisa/kelebihan kuota: {int(kuota_sim) - lolos}. Simulasi tidak mengubah data.")
    tab_op1, tab_op2, tab_op3 = st.tabs([
        "✅ Verifikasi Berkas & Nominasi Calon Penerima",
        "📂 Import Massal Data Pendaftar (Excel)",
        "🏅 Daftar Calon Penerima Terverifikasi"
    ])

    with tab_op1:
        conn = get_db_connection()
        df_all_op = pd.read_sql_query("""
            SELECT p.no_pendaftaran, p.nama_siswa, p.asal_sekolah, p.prodi, p.desil_dtsen,
                   p.status_verifikasi, e.skor_pakar, e.indeks_fuzzy, e.kategori_keputusan, e.flag_gugur
            FROM calon_pendaftar p
            LEFT JOIN hasil_evaluasi_fdss e ON p.no_pendaftaran = e.no_pendaftaran
            ORDER BY e.flag_gugur ASC, e.indeks_fuzzy DESC
        """, conn)
        conn.close()

        st.dataframe(df_all_op, use_container_width=True, hide_index=True)

        if not df_all_op.empty:
            st.markdown("#### Form Verifikasi & Nominasi Kandidat")
            c_op1, c_op2, c_op3 = st.columns([1.2, 1, 1.5])
            with c_op1:
                pilih_id = st.selectbox("Pilih Nomor Pendaftaran:", df_all_op["no_pendaftaran"].tolist())
            with c_op2:
                status_v = st.selectbox("Keputusan Verifikasi:", ["Terverifikasi", "Berkas Tidak Valid", "Menunggu Verifikasi"])
            with c_op3:
                catatan_v = st.text_input("Catatan Verifikasi Lapangan/Berkas:", value="Dokumen fisik & DTSEN sesuai")

            if st.button("💾 Simpan Verifikasi & Masukkan ke Calon Penerima", use_container_width=True):
                row_sel = df_all_op[df_all_op["no_pendaftaran"] == pilih_id].iloc[0]
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                conn = get_db_connection()
                conn.execute("UPDATE calon_pendaftar SET status_verifikasi = ?, catatan_operator = ?, updated_at = ? WHERE no_pendaftaran = ?",
                             (status_v, catatan_v, now_str, pilih_id))

                if status_v == "Terverifikasi" and row_sel["flag_gugur"] == 0:
                    conn.execute("""
                        INSERT OR REPLACE INTO calon_penerima (
                            no_pendaftaran, nama_siswa, prodi, indeks_fuzzy, peringkat_prodi,
                            diverifikasi_oleh, tanggal_nominasi, status_rekomendasi
                        ) VALUES (?, ?, ?, ?, 1, ?, ?, 'Direkomendasikan')
                    """, (pilih_id, row_sel["nama_siswa"], row_sel["prodi"], float(row_sel["indeks_fuzzy"]), st.session_state.username, now_str))
                else:
                    conn.execute("DELETE FROM calon_penerima WHERE no_pendaftaran = ?", (pilih_id,))

                conn.commit()
                conn.close()
                st.success(f"Status verifikasi untuk {pilih_id} berhasil diperbarui secara real-time!")
                st.rerun()

    with tab_op2:
        up_file = st.file_uploader("Unggah File Excel Pendaftar (.xlsx)", type=["xlsx"])
        if up_file and st.button("🚀 Proses & Simpan Massal ke Database"):
            df_u = pd.read_excel(up_file)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM calon_pendaftar")
            base_idx = cur.fetchone()[0]

            for i, r in df_u.iterrows():
                no_p = str(r.get("No_Pendaftaran", f"KIP2026-{str(base_idx + i + 1).zfill(4)}"))
                res = evaluate_applicant(r, cfg)
                col_b = "Luas Bangunan" if "Luas Bangunan" in r else "Sumber Bangunan"
                cur.execute("""
                    INSERT OR REPLACE INTO calon_pendaftar (
                        no_pendaftaran, nik, nama_siswa, asal_sekolah, prodi, aktif_dtsen, desil_dtsen,
                        no_kip, no_kks, pekerjaan_ayah, pekerjaan_ibu, penghasilan_ayah, penghasilan_ibu,
                        kepemilikan_rumah, sumber_listrik, luas_tanah, luas_bangunan, sumber_air, mck,
                        prestasi_siswa, jumlah_tanggungan, status_verifikasi, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Menunggu Verifikasi', ?)
                """, (
                    no_p, str(r.get("NIK", "-")), str(r.get("Nama Siswa", "-")), str(r.get("Asal Sekolah", "-")),
                    str(r.get("Pilihan Prodi 1", "-")), str(r.get("Aktif DTSEN", "-")), str(r.get("Desil DTSEN", "-")),
                    str(r.get("No. KIP", "-")), str(r.get("No. KKS", "-")), str(r.get("Pekerjaan Ayah", "-")),
                    str(r.get("Pekerjaan Ibu", "-")), str(r.get("Penghasilan Ayah", "-")), str(r.get("Penghasilan Ibu", "-")),
                    str(r.get("Kepemilikan Rumah", "-")), str(r.get("Sumber Listrik", "-")), str(r.get("Luas Tanah", "-")),
                    str(r.get(col_b, "-")), str(r.get("Sumber Air", "-")), str(r.get("MCK", "-")),
                    str(r.get("Prestasi Siswa", "-")), str(r.get("Jumlah Tanggungan", "-")), now_str
                ))
                cur.execute("""
                    INSERT OR REPLACE INTO hasil_evaluasi_fdss (
                        no_pendaftaran, skor_pakar, indeks_fuzzy, kategori_keputusan,
                        flag_gugur, keterangan, rincian_json, evaluated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    no_p, res["Skor_Pakar"], res["Indeks_Fuzzy"], res["Kategori_Keputusan"],
                    1 if res["Flag_Gugur"] else 0, res["Keterangan"], json.dumps(res["Detail_Poin"]), now_str
                ))
            for i, r in df_u.iterrows():
                cur.execute("UPDATE calon_pendaftar SET jarak_km = ? WHERE no_pendaftaran = ?", (r.get("Jarak Pusat Kota (KM)"), str(r.get("No_Pendaftaran", f"KIP2026-{str(base_idx + i + 1).zfill(4)}"))))
            batch_reevaluasi(conn, cfg)
            conn.commit()
            conn.close()
            st.success(f"Berhasil memproses {len(df_u)} pendaftar baru secara real-time!")
            st.rerun()

    with tab_op3:
        conn = get_db_connection()
        df_nom = pd.read_sql_query("SELECT * FROM calon_penerima ORDER BY indeks_fuzzy DESC", conn)
        conn.close()
        st.dataframe(df_nom, use_container_width=True, hide_index=True)

        if not df_nom.empty:
            fig_rank = px.bar(
                df_nom.head(20), x="indeks_fuzzy", y="nama_siswa", color="prodi", orientation="h",
                title="Top 20 Peringkat Kandidat Terverifikasi Berdasarkan Indeks Fuzzy",
                labels={"indeks_fuzzy": "Indeks Kelayakan Fuzzy", "nama_siswa": "Nama Kandidat"}
            )
            fig_rank.update_layout(yaxis=dict(autorange="reversed"), height=480)
            st.plotly_chart(fig_rank, use_container_width=True)


# ==============================================================================
# PORTAL 5: KHUSUS ADMINISTRATOR SISTEM
# ==============================================================================
elif selected_portal == "🛡️ Portal Administrator":
    st.subheader("🛡️ Portal Administrator Utama & Penetapan Final SK")
    tab_adm1, tab_adm2, tab_adm3, tab_adm4 = st.tabs([
        "📜 Penetapan Final Seleksi (SK Penerima)",
        "👥 Manajemen Akun (Admin/Operator/Mahasiswa)",
        "⚙️ Kalibrasi Bobot Pakar & Fuzzy",
        "🛡️ Safe-Update & Backup Database"
    ])

    with tab_adm1:
        st.markdown("#### Penetapan Resmi Penerima KIP Kuliah Berdasarkan Kuota")
        conn = get_db_connection()
        df_kandidat_siap = pd.read_sql_query("""
            SELECT c.no_pendaftaran, c.nama_siswa, p.asal_sekolah, c.prodi, c.indeks_fuzzy
            FROM calon_penerima c
            JOIN calon_pendaftar p ON c.no_pendaftaran = p.no_pendaftaran
            ORDER BY c.indeks_fuzzy DESC
        """, conn)
        conn.close()

        c_sk1, c_sk2 = st.columns(2)
        with c_sk1:
            nomor_sk_input = st.text_input("Nomor Surat Keputusan (SK) Rektor:", value="SK/042/UNIVED-KIP/2026")
        with c_sk2:
            kuota_input = st.number_input("Jumlah Kuota Penerima Ditetapkan:", min_value=1, max_value=500, value=min(10, max(1, len(df_kandidat_siap))))

        if st.button("🏅 Tetapkan & Publikasikan Hasil Final ke Portal Umum", use_container_width=True):
            if df_kandidat_siap.empty:
                st.warning("Belum ada calon penerima yang diverifikasi oleh Operator.")
            else:
                terpilih = df_kandidat_siap.head(int(kuota_input))
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                conn = get_db_connection()
                conn.execute("DELETE FROM penetapan_final")
                for _, r in terpilih.iterrows():
                    conn.execute("""
                        INSERT INTO penetapan_final (
                            nomor_sk, no_pendaftaran, nama_siswa, asal_sekolah, prodi,
                            indeks_fuzzy, status_penetapan, ditetapkan_oleh, tanggal_penetapan
                        ) VALUES (?, ?, ?, ?, ?, ?, 'DITETAPKAN SEBAGAI PENERIMA KIP KULIAH', ?, ?)
                    """, (nomor_sk_input, r["no_pendaftaran"], r["nama_siswa"], r["asal_sekolah"], r["prodi"], float(r["indeks_fuzzy"]), st.session_state.username, now_str))
                conn.commit()
                conn.close()
                st.success(f"Sebanyak {len(terpilih)} mahasiswa resmi ditetapkan dalam {nomor_sk_input} secara real-time!")
                st.rerun()

    with tab_adm2:
        conn = get_db_connection()
        df_users = pd.read_sql_query("SELECT user_id, username, nama_lengkap, role, no_pendaftaran, created_at FROM users", conn)
        conn.close()
        st.dataframe(df_users, use_container_width=True, hide_index=True)

        with st.form("tambah_staf_form"):
            st.markdown("**Tambah Akun Operator / Admin Baru**")
            u_new = st.text_input("Username Baru")
            n_new = st.text_input("Nama Lengkap")
            r_new = st.selectbox("Peran (Role)", ["operator", "admin"])
            p_new = st.text_input("Password", type="password")
            if st.form_submit_button("Tambah Pengguna"):
                if u_new and p_new:
                    conn = get_db_connection()
                    conn.execute("INSERT OR IGNORE INTO users (username, password_hash, nama_lengkap, role, created_at) VALUES (?, ?, ?, ?, ?)",
                                 (u_new.strip(), hash_pwd(p_new), n_new.strip(), r_new, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                    conn.commit()
                    conn.close()
                    st.success("Akun staf berhasil ditambahkan!")
                    st.rerun()

    with tab_adm3:
        st.markdown("#### Parameter Bobot Pakar & Fungsi Keanggotaan Fuzzy")
        c_cfg1, c_cfg2 = st.columns(2)
        with c_cfg1:
            b_dtsen = st.number_input("Bobot Aktif DTSEN", value=int(cfg["bobot_khusus"]["aktif_dtsen"]))
            b_kip = st.number_input("Bobot No. KIP", value=int(cfg["bobot_khusus"]["no_kip"]))
            b_kks = st.number_input("Bobot No. KKS", value=int(cfg["bobot_khusus"]["no_kks"]))
            d1 = st.number_input("Bobot Desil 1", value=int(cfg["bobot_khusus"]["desil"]["1"]))
            d2 = st.number_input("Bobot Desil 2", value=int(cfg["bobot_khusus"]["desil"]["2"]))
            d3 = st.number_input("Bobot Desil 3", value=int(cfg["bobot_khusus"]["desil"]["3"]))
            d4 = st.number_input("Bobot Desil 4", value=int(cfg["bobot_khusus"]["desil"]["4"]))
        with c_cfg2:
            f_sl = st.slider("Batas Minimum Sangat Layak", 0.50, 0.95, float(cfg["fuzzy_membership"]["sangat_layak_min"]))
            f_l = st.slider("Batas Minimum Layak", 0.30, 0.80, float(cfg["fuzzy_membership"]["layak_min"]))
            f_d = st.slider("Batas Minimum Dipertimbangkan", 0.10, 0.60, float(cfg["fuzzy_membership"]["dipertimbangkan_min"]))

        st.caption("Poin prioritas P1-P6 dan pengali bobot tiap kriteria")
        pr = st.data_editor(pd.DataFrame([cfg["bobot_prioritas_umum"]]), hide_index=True)
        pg = st.data_editor(pd.DataFrame([{k: float(cfg.get("pengali", {}).get(k, 1)) for k in ["dtsen","desil","kip","kks","pekerjaan","penghasilan","rumah","listrik","tanah","bangunan","air","mck","prestasi","tanggungan","jarak"]}]), hide_index=True)

        if st.button("🔄 Simpan Aturan & Hitung Ulang Seluruh Data (Tanpa Menghapus Data)", use_container_width=True):
            cfg["bobot_khusus"]["aktif_dtsen"] = b_dtsen
            cfg["bobot_khusus"]["no_kip"] = b_kip
            cfg["bobot_khusus"]["no_kks"] = b_kks
            cfg["bobot_khusus"]["desil"] = {"1": d1, "2": d2, "3": d3, "4": d4}
            cfg["fuzzy_membership"] = {"sangat_layak_min": f_sl, "layak_min": f_l, "dipertimbangkan_min": f_d}
            cfg["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cfg["bobot_prioritas_umum"] = {k: int(v) for k, v in pr.iloc[0].items()}
            cfg["pengali"] = {k: float(v) for k, v in pg.iloc[0].items()}
            os.makedirs("05_SISTEM_UPDATE_AMAN", exist_ok=True)
            with open(f"05_SISTEM_UPDATE_AMAN/rules_{datetime.now():%Y%m%d_%H%M%S}.json", "w") as fb:
                json.dump(load_rules("rules_config.json"), fb, indent=4)
            with open("rules_config.json", "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=4)

            conn = get_db_connection()
            batch_reevaluasi(conn, cfg)
            conn.commit()
            conn.close()
            st.success("Seluruh data pendaftar yang sudah masuk berhasil dievaluasi ulang secara real-time!")
            st.rerun()

    with tab_adm4:
        if os.path.exists(DB_FILE):
            with open(DB_FILE, "rb") as f_db:
                st.download_button("🛡️ Unduh Cadangan Penuh Database (.db)", data=f_db.read(), file_name=f"Backup_KIP_Unived_{datetime.now().strftime('%Y%m%d_%H%M')}.db", use_container_width=True)

        conn = get_db_connection()
        df_exp = pd.read_sql_query("""
            SELECT p.*, e.skor_pakar, e.indeks_fuzzy, e.kategori_keputusan, f.nomor_sk, f.status_penetapan
            FROM calon_pendaftar p
            LEFT JOIN hasil_evaluasi_fdss e ON p.no_pendaftaran = e.no_pendaftaran
            LEFT JOIN penetapan_final f ON p.no_pendaftaran = f.no_pendaftaran
        """, conn)
        conn.close()

        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            df_exp.to_excel(writer, index=False, sheet_name="Database_Lengkap_KIP")
        st.download_button("📥 Ekspor Laporan Lengkap ke Excel (.xlsx)", data=buf.getvalue(), file_name=f"Laporan_Final_KIP_Unived_{datetime.now().strftime('%Y%m%d')}.xlsx", use_container_width=True)

# ==============================================================================
# AUTO-POLLING REAL-TIME LOOP (JIKA DIAKTIFKAN PENGGUNA)
# ==============================================================================
if live_auto_refresh:
    time.sleep(10)
    st.rerun()
