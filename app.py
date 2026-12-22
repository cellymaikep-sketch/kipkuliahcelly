import copy, json, os, shutil
import pandas as pd
import streamlit as st
import fdss_engine as fe

st.set_page_config("SPK KIP Kuliah", layout="wide")
cfg, con = fe.load_rules(), fe.koneksi()
menu = st.sidebar.radio("Portal", ["Publik","Pendaftar","Operator","Admin"])
if fe.muat(con).empty:
    st.info("Database kosong. Unggah data awal di portal Admin.")

def login(peran):
    kunci = st.text_input(f"Kata sandi {peran}", type="password")
    benar = st.secrets.get(f"{peran}_password")
    if not benar or kunci != benar: st.stop()

df = fe.evaluasi_ulang(con, cfg)

if menu == "Publik":
    st.title("Transparansi Hasil Seleksi")
    if not df.empty:
        st.metric("Jumlah pendaftar", len(df))
        st.bar_chart(df.Kategori_FDSS.value_counts())
        no = st.text_input("Cari No. Pendaftaran").strip()
        if no:
            st.dataframe(df[df.No_Pendaftaran == no][["No_Pendaftaran","Kategori_FDSS"]])

elif menu == "Pendaftar":
    st.title("Pendaftaran / Pembaruan Profil")
    no, nik = st.text_input("No. Pendaftaran"), st.text_input("NIK")
    pilihan = {"Aktif DTSEN":["Aktif","Tidak Aktif"], "Desil DTSEN":[f"Desil {i}" for i in range(1,11)],
     "Pekerjaan Ayah":["Belum / Tidak Bekerja","Buruh Harian Lepas","Sopir","Petani / Pekebun","Guru","Lainnya"],
     "Pekerjaan Ibu":["Ibu Rumah Tangga","Buruh Tani","Penata Rias","Pedagang","Guru","Lainnya"],
     "Penghasilan Ayah":["Tidak Berpenghasilan","< Rp 1.000.000","Rp 1.000.000 - Rp 2.500.000","Rp 2.500.001 - Rp 4.000.000","> Rp 4.000.000"],
     "Kepemilikan Rumah":["Menumpang","Sewa","Milik Sendiri","Rumah Dinas"], "Sumber Listrik":["Tidak Ada","Menumpang","Genset","PLN"],
     "Luas Tanah":["Tidak Memiliki","< 50 M2","50-100 M2","101-200 M2","> 200 M2"],
     "Luas Bangunan":["< 21 M2","21-36 M2","37-60 M2","61-100 M2","> 100 M2"],
     "Sumber Air":["Mata Air","Sumur Gali","Sumur Bor","PDAM"], "MCK":["Berbagi Pakai","Sendiri Diluar","Sendiri Didalam"],
     "Prestasi Siswa":["Nasional","Provinsi","Kabupaten","Sekolah","Tidak Ada"], "Jumlah Tanggungan":["1","2","3","4","5","6"]}
    pilihan["Penghasilan Ibu"] = pilihan["Penghasilan Ayah"]
    with st.form("daftar"):
        row = {"Nama Siswa": st.text_input("Nama"), "No. KIP": st.text_input("No. KIP","-"), "No. KKS": st.text_input("No. KKS","-")}
        row.update({k: st.selectbox(k, v) for k, v in pilihan.items()})
        row[fe.JARAK] = st.number_input(fe.JARAK, 1, 60, 5)
        kirim = st.form_submit_button("Simpan")
    if kirim:
        lama = df[df.No_Pendaftaran == no] if not df.empty else df
        if not (no and nik and row["Nama Siswa"]): st.error("Nomor, NIK, dan nama wajib diisi.")
        elif len(lama) and str(lama.iloc[0].get("NIK")) != nik: st.error("Data tidak cocok.")
        else:
            row.update({"No_Pendaftaran":no, "NIK":nik}); fe.simpan(con, row)
            h = fe.evaluasi_ulang(con, cfg).set_index("No_Pendaftaran").loc[no]
            st.success(f"Tersimpan: {h.Kategori_FDSS} (indeks {h.Indeks_Fuzzy})")

elif menu == "Operator":
    st.title("Operator Kemahasiswaan"); login("operator")
    if df.empty: st.stop()
    st.dataframe(df.drop(columns="NIK", errors="ignore"))
    no = st.selectbox("Verifikasi berkas", df.No_Pendaftaran)
    status = st.selectbox("Status", ["Terverifikasi","Perlu Visitasi","Ditolak"])
    if st.button("Simpan status"):
        with con: con.execute("UPDATE calon_pendaftar SET status_verifikasi=?, updated_at=? WHERE no_pendaftaran=?", (status, fe.sekarang(), no))
    st.subheader("What-If Analysis")
    c = copy.deepcopy(cfg); fm = c["fuzzy_membership"]
    for k in fm: fm[k] = st.slider(k, 0.0, 1.0, float(fm[k]), 0.01)
    lolos = fe.evaluasi(df[[x for x in df.columns if x not in ["Skor_Pakar","Indeks_Fuzzy","Kategori_FDSS","Flag_Gugur","Peringkat"]]], c)
    st.bar_chart(lolos.Kategori_FDSS.value_counts())
    kuota = st.number_input("Kuota", 1, len(df), min(20, len(df)))
    nominasi = lolos[lolos.Kategori_FDSS.isin(["SANGAT LAYAK","LAYAK"])].head(int(kuota))
    st.write(f"Masuk nominasi: {len(nominasi)}")
    if st.button("Ekspor ke calon_penerima"):
        with con:
            con.execute("DELETE FROM calon_penerima")
            con.executemany("INSERT INTO calon_penerima VALUES(?,?)", [(n, fe.sekarang()) for n in nominasi.No_Pendaftaran])
        st.success("Tersimpan")

else:
    st.title("Administrator"); login("admin")
    f = st.file_uploader("Data awal (Excel)", type="xlsx")
    if f and st.button("Impor"):
        data, kosong = fe.bersihkan(pd.read_excel(f))
        for r in data.to_dict("records"): fe.simpan(con, r)
        st.write("Sel kosong:", kosong); st.success(f"{len(data)} data diimpor")
    st.subheader("Editor bobot")
    edit = st.data_editor(pd.Series(cfg["bobot_prioritas_umum"], name="poin"))
    khusus = {k: st.number_input(k, 1, 500, int(cfg["bobot_khusus"][k])) for k in ["aktif_dtsen","no_kip","no_kks"]}
    if st.button("Simpan + backup + evaluasi ulang"):
        os.makedirs("05_SISTEM_UPDATE_AMAN", exist_ok=True)
        shutil.copy("rules_config.json", f"05_SISTEM_UPDATE_AMAN/rules_{fe.sekarang().replace(':','')}.json")
        cfg["bobot_prioritas_umum"] = {k:int(v) for k, v in edit.items()}
        cfg["bobot_khusus"].update(khusus)
        with open("rules_config.json","w") as out: json.dump(cfg, out, indent=2)
        with con: con.execute("INSERT INTO log_aturan VALUES(?,?)", (fe.sekarang(), json.dumps(cfg)))
        fe.evaluasi_ulang(con, cfg); st.success("Selesai")
    if st.button("Batch Re-Evaluation"):
        fe.evaluasi_ulang(con, cfg); st.success("Selesai")
    nomor = st.text_input("Nomor SK")
    if st.button("Terbitkan SK") and nomor:
        with con:
            con.execute("INSERT OR REPLACE INTO penetapan_final SELECT no_pendaftaran, ?, ? FROM calon_penerima", (nomor, fe.sekarang()))
        st.success("SK tersimpan")
