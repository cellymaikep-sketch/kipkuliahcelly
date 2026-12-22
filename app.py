import io, json
import pandas as pd, streamlit as st
import fdss_engine as e

st.set_page_config("SPK KIP Kuliah Unived", "🎓", layout="wide")
st.title("SPK KIP Kuliah — Universitas Lembah Dempo")
if e.baca("hasil_evaluasi_fdss").empty: e.batch()
portal = st.sidebar.radio("Portal", ["Publik", "Calon Pendaftar", "Operator", "Admin"])
cfg = e.load_cfg()
hasil = e.baca("hasil_evaluasi_fdss")

def pendaftar():
    return e.baca("pendaftar").drop(columns="Diperbarui", errors="ignore")

def masuk(peran):
    sandi = st.secrets.get(peran, None)
    if not sandi: st.error(f"Atur sandi '{peran}' di Settings → Secrets."); st.stop()
    if st.sidebar.text_input("Kata sandi", type="password", key=peran) != sandi:
        st.info("Masukkan kata sandi di sidebar."); st.stop()

def excel(df, nama):
    b = io.BytesIO(); df.to_excel(b, index=False)
    st.download_button(f"Unduh {nama}.xlsx", b.getvalue(), f"{nama}.xlsx")

def simpan(data):
    p = pendaftar()
    p = p[~p.No_Pendaftaran.isin(data.No_Pendaftaran)]
    e.tulis(pd.concat([p, data]), "pendaftar", f"simpan {len(data)} pendaftar")
    e.batch()

if portal == "Publik":
    jml = hasil.Keputusan.value_counts()
    for kol, (nama, n) in zip(st.columns(5), [("Pendaftar", len(hasil))] + [(k, int(jml.get(k, 0))) for k in ["LAYAK", "DIPERTIMBANGKAN", "TIDAK LAYAK", "GUGUR ADMINISTRATIF"]]):
        kol.metric(nama, n)
    st.subheader("Distribusi keputusan")
    st.bar_chart(jml)
    st.subheader("Cek status")
    no = st.text_input("No_Pendaftaran (contoh: KIP0001)").strip().upper()
    if no:
        r = hasil[hasil.No_Pendaftaran == no]
        if r.empty: st.warning("Tidak ditemukan")
        else:
            st.success(r.Keputusan.iloc[0])
            akhir = r.get("NIK_akhir", pd.Series(dtype=str)).dropna()
            if len(akhir) and str(akhir.iloc[0]).isdigit(): st.caption(f"NIK: ************{akhir.iloc[0]}")

elif portal == "Calon Pendaftar":
    st.caption("Isi nomor yang sama untuk memperbarui profil.")
    with st.form("f"):
        data = {"No_Pendaftaran": st.text_input("No_Pendaftaran").strip().upper()}
        nik = st.text_input("NIK (hanya 4 digit terakhir yang disimpan)", max_chars=16)
        for k, a in cfg["kriteria"].items():
            data[k] = st.selectbox(k, list(a["map"])) if "map" in a else st.number_input(k, 0, step=1)
        kirim = st.form_submit_button("Kirim")
    if kirim:
        if not data["No_Pendaftaran"] or not (nik.isdigit() and len(nik) == 16):
            st.error("Isi No_Pendaftaran dan NIK 16 digit.")
        else:
            data["NIK_akhir"] = nik[-4:]
            simpan(pd.DataFrame([data]))
            h = e.baca("hasil_evaluasi_fdss")
            r = h[h.No_Pendaftaran == data["No_Pendaftaran"]].iloc[0]
            st.success(f"{r.Keputusan} — indeks {r.Indeks_Fuzzy:.4f}")

elif portal == "Operator":
    masuk("operator")
    t1, t2, t3, t4 = st.tabs(["What-If", "Verifikasi", "Sensitivitas", "FDSS vs SAW"])
    with t1:
        sim = e.load_cfg()
        sim["cutoff"]["layak"] = st.slider("Ambang LAYAK", 0, 100, cfg["cutoff"]["layak"])
        sim["cutoff"]["pertimbang"] = st.slider("Ambang DIPERTIMBANGKAN", 0, 100, cfg["cutoff"]["pertimbang"])
        for nama, titik in cfg["fuzzy"].items():
            geser = st.slider(f"Geser kurva '{nama}'", -0.2, 0.2, 0.0, 0.05)
            sim["fuzzy"][nama] = [x if x in (0, 1) else min(1, max(0, x + geser)) for x in titik]
        w = e.evaluate(pendaftar(), sim)
        lama = int((hasil.Keputusan == "LAYAK").sum()); baru = int((w.Keputusan == "LAYAK").sum())
        st.metric("Lolos ambang", baru, baru - lama)
        st.caption(f"Kuota {cfg['kuota']}. Simulasi ini tidak mengubah data tersimpan.")
        st.dataframe(w, hide_index=True)
    with t2:
        valid = hasil[hasil.Peringkat.notna()].sort_values("Peringkat")
        cek = st.data_editor(valid[["No_Pendaftaran", "Peringkat", "Indeks_Fuzzy", "Keputusan"]].assign(Terverifikasi=False),
            disabled=["No_Pendaftaran", "Peringkat", "Indeks_Fuzzy", "Keputusan"], hide_index=True)
        if st.button("Ekspor ke calon_penerima"):
            h = valid[valid.No_Pendaftaran.isin(cek[cek.Terverifikasi].No_Pendaftaran)].head(cfg["kuota"])
            if h.empty: st.warning("Centang minimal satu berkas.")
            else: e.tulis(h, "calon_penerima", "ekspor nominasi"); st.success(f"{len(h)} nominasi disimpan")
        excel(hasil, "hasil_evaluasi")
    with t3:
        rank, rho = e.skenario(pendaftar())
        st.write("Top-10 (peringkat di tiap skenario)"); st.dataframe(rank.head(10))
        st.write("Korelasi Spearman (ρ)"); st.dataframe(rho.round(4))
        st.line_chart(rank.head(10))
    with t4:
        b = hasil[hasil.Peringkat.notna()].merge(e.saw(pendaftar()), on="No_Pendaftaran")
        b["Geser"] = (b.Rank_SAW - b.Peringkat).abs()
        kol = ["No_Pendaftaran", "Peringkat", "Rank_SAW", "Geser"]
        st.write("Top-10 FDSS"); st.dataframe(b.nsmallest(10, "Peringkat")[kol], hide_index=True)
        st.write("Pergeseran terbesar"); st.dataframe(b.nlargest(10, "Geser")[kol + ["C1", "C2", "C3", "C4"]], hide_index=True)

else:
    masuk("admin")
    t1, t2, t3, t4 = st.tabs(["Bobot & kuota", "Aturan", "Data", "SK & Audit"])
    with t1:
        tabel = pd.DataFrame([{"kriteria": k, "bobot": float(a["bobot"])} for k, a in cfg["kriteria"].items()])
        baru = st.data_editor(tabel, disabled=["kriteria"], hide_index=True)
        kuota = st.number_input("Kuota", 1, 10000, cfg["kuota"])
        if st.button("Simpan (auto-backup)"):
            if (baru.bobot > 0).all():
                for r in baru.itertuples(): cfg["kriteria"][r.kriteria]["bobot"] = r.bobot
                cfg["kuota"] = int(kuota); e.save_cfg(cfg); e.batch(); st.success("Disimpan dan dievaluasi ulang")
            else: st.error("Bobot harus lebih dari 0")
        if st.button("Batch Re-Evaluation"): e.batch(); st.success("Selesai")
    with t2:
        st.caption("Ubah poin atau tambah kriteria. Setiap kriteria perlu dim (C1–C4), bobot, dan map atau batas.")
        teks = st.text_area("rules_config.json", json.dumps(cfg, indent=1), height=400)
        if st.button("Validasi dan simpan aturan"):
            try:
                c = json.loads(teks); e.evaluate(pendaftar(), c)
                assert c["kuota"] > 0 and all(a["dim"] in ("C1", "C2", "C3", "C4") and a["bobot"] > 0 and e.maks(a) > 0 for a in c["kriteria"].values())
            except Exception as x: st.error(f"Aturan tidak valid: {x!r}")
            else: e.save_cfg(c); e.batch(); st.success("Aturan tersimpan")
        st.write("SKOR_MIN, SKOR_MAX:", e.rentang(cfg))
    with t3:
        st.caption("Kolom harus sama dengan template. Nomor yang sama akan diperbarui.")
        excel(pendaftar(), "data_pendaftar")
        f = st.file_uploader("Unggah data (.xlsx / .csv)", ["xlsx", "csv"])
        if f and st.button("Impor"):
            d = pd.read_csv(f, dtype=str) if f.name.endswith("csv") else pd.read_excel(f, dtype=str)
            kurang = {"No_Pendaftaran", *cfg["kriteria"]} - set(d.columns)
            if kurang: st.error(f"Kolom kurang: {sorted(kurang)}")
            else:
                for k, a in cfg["kriteria"].items():
                    if "batas" in a: d[k] = pd.to_numeric(d[k], errors="coerce")
                st.write("Sel kosong:", d.isna().sum()); simpan(d.drop_duplicates("No_Pendaftaran", keep="last")); st.success(f"{len(d)} baris diproses")
    with t4:
        cp = e.baca("calon_penerima")
        st.dataframe(cp, hide_index=True)
        if st.button("Terbitkan SK"):
            if cp.empty: st.warning("Belum ada calon penerima")
            else: e.tulis(cp, "penetapan_final", "terbit SK"); st.success("Masuk penetapan_final")
        sk = e.baca("penetapan_final")
        if not sk.empty: excel(sk, "penetapan_final")
        st.dataframe(e.baca("log_audit").tail(20))
