import pandas as pd, streamlit as st
import fdss_engine as e

st.set_page_config("SPK KIP Kuliah Unived", "🎓", layout="wide")
st.title("SPK KIP Kuliah — Universitas Lembah Dempo")
if e.baca("hasil_evaluasi_fdss").empty: e.batch()
portal = st.sidebar.radio("Portal", ["Publik", "Calon Pendaftar", "Operator", "Admin"])
cfg = e.load_cfg()

def masuk(peran):
    sandi = st.secrets.get(peran, None)
    if not sandi: st.error(f"Atur sandi '{peran}' di Secrets."); st.stop()
    if st.sidebar.text_input("Kata sandi", type="password") != sandi: st.stop()

hasil = e.baca("hasil_evaluasi_fdss")
if portal == "Publik":
    st.metric("Jumlah pendaftar", len(hasil))
    st.bar_chart(hasil.Keputusan.value_counts())
    no = st.text_input("Cari No_Pendaftaran").strip().upper()
    if no:
        r = hasil[hasil.No_Pendaftaran == no]
        if r.empty: st.warning("Tidak ditemukan")
        else: st.table(r[["No_Pendaftaran", "Keputusan"]])

elif portal == "Calon Pendaftar":
    st.caption("Nomor yang sudah ada akan diperbarui.")
    with st.form("f"):
        data = {"No_Pendaftaran": st.text_input("No_Pendaftaran").strip().upper()}
        for k, a in cfg["kriteria"].items():
            data[k] = st.selectbox(k, list(a["map"])) if "map" in a else st.number_input(k, 0, step=1)
        kirim = st.form_submit_button("Kirim")
    if kirim and data["No_Pendaftaran"]:
        p = e.baca("pendaftar")
        p = p[p.No_Pendaftaran != data["No_Pendaftaran"]]
        e.tulis(pd.concat([p, pd.DataFrame([data])]), "pendaftar", "daftar " + data["No_Pendaftaran"])
        e.batch()
        h = e.baca("hasil_evaluasi_fdss")
        st.success("Tersimpan: " + h.loc[h.No_Pendaftaran == data["No_Pendaftaran"], "Keputusan"].iloc[0])

elif portal == "Operator":
    masuk("operator")
    st.subheader("What-If Analysis")
    sim = e.load_cfg()
    sim["cutoff"]["layak"] = st.slider("Ambang LAYAK", 0, 100, cfg["cutoff"]["layak"])
    mulai = st.slider("Awal kurva 'tinggi'", 0.3, 0.7, float(cfg["fuzzy"]["tinggi"][0]))
    sim["fuzzy"]["tinggi"] = [mulai, max(mulai, cfg["fuzzy"]["tinggi"][1]), 1, 1]
    w = e.evaluate(e.baca("pendaftar").drop(columns="Diperbarui"), sim)
    n = int((w.Keputusan == "LAYAK").sum())
    st.metric("Lolos ambang", n, f"kuota {cfg['kuota']}", delta_color="off")
    st.dataframe(w, hide_index=True)
    st.subheader("Verifikasi berkas lapangan")
    cek = st.multiselect("Berkas sudah diverifikasi", list(w[~w.Flag_Gugur].No_Pendaftaran))
    if st.button("Ekspor ke calon_penerima") and cek:
        h = hasil[hasil.No_Pendaftaran.isin(cek)].sort_values("Peringkat").head(cfg["kuota"])
        e.tulis(h, "calon_penerima", "ekspor nominasi"); st.success(f"{len(h)} nominasi disimpan")

else:
    masuk("admin")
    tabel = pd.DataFrame([{"kriteria": k, "bobot": float(a["bobot"])} for k, a in cfg["kriteria"].items()])
    baru = st.data_editor(tabel, disabled=["kriteria"], hide_index=True)
    if st.button("Simpan bobot (auto-backup)"):
        if (baru.bobot > 0).all():
            for r in baru.itertuples(): cfg["kriteria"][r.kriteria]["bobot"] = r.bobot
            e.save_cfg(cfg); e.batch(); st.success("Disimpan dan dievaluasi ulang")
        else: st.error("Bobot harus lebih dari 0")
    if st.button("Batch Re-Evaluation"): e.batch(); st.success("Selesai")
    if st.button("Terbitkan SK"):
        cp = e.baca("calon_penerima")
        if cp.empty: st.warning("Belum ada calon penerima")
        else: e.tulis(cp, "penetapan_final", "terbit SK"); st.success("Masuk penetapan_final")
    st.dataframe(e.baca("log_audit").tail(20))
