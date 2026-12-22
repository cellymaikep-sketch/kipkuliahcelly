"""Mesin FDSS KIP Kuliah: cleaning, 15 kriteria, fuzzy Mamdani, ranking, SAW, SQLite."""
import copy, json, re, sqlite3
from datetime import datetime
import numpy as np
import pandas as pd

JARAK = "Jarak Pusat Kota (KM)"
KOSONG = "Tidak Diketahui"
# kolom: [(kata kunci, prioritas)], diperiksa berurutan
ATURAN = {
 "Pekerjaan Ayah": [("belum|tidak bekerja","P1"),("buruh|harian|pembantu","P2"),("tukang|mekanik|sopir|penata","P3"),("pedagang|petani|pekebun|nelayan|peternak","P4"),("guru|bidan|perawat|karyawan|honorer|pensiunan","P5"),(".","P6")],
 "Penghasilan Ayah": [("tidak berpenghasilan","P1"),("<","P2"),("1\\.000\\.000.*2\\.500\\.000","P3"),("2\\.500\\.001","P4"),(".","P5")],
 "Kepemilikan Rumah": [("bebas sewa|menumpang","P1"),("kontrak|sewa","P2"),("milik sendiri","P3"),(".","P4")],
 "Sumber Listrik": [("tidak ada","P1"),("menumpang","P2"),("genset|mandiri","P3"),(".","P4")],
 "Luas Tanah": [("tidak memiliki|\\b0 m2","P1"),("< ?50|sempit","P2"),("50-100|sederhana","P3"),("101-200|menengah","P4"),(".","P5")],
 "Luas Bangunan": [("< ?21|sangat sempit|darurat","P1"),("21 ?- ?36|kecil","P2"),("37-60|sederhana","P3"),("61-100|menengah","P4"),(".","P5")],
 "Sumber Air": [("mata air|sungai|danau|waduk|hujan","P1"),("sumur gali|terlindung","P2"),("bor|pompa|isi ulang","P3"),(".","P4")],
 "MCK": [("berbagi","P1"),("di ?luar","P2"),(".","P3")],
 "Prestasi Siswa": [("nasional","P1"),("provinsi","P2"),("kabupaten|kota","P3"),("sekolah","P4"),(".","P5")],
 "Jumlah Tanggungan": [("6|7|8|9","P1"),("5","P2"),("4","P3"),("3","P4"),("2","P5"),(".","P6")],
}
ATURAN["Pekerjaan Ibu"] = [("ibu rumah tangga","P1")] + ATURAN["Pekerjaan Ayah"]
ATURAN["Penghasilan Ibu"] = ATURAN["Penghasilan Ayah"]
EKONOMI = ["Pekerjaan Ayah","Pekerjaan Ibu","Penghasilan Ayah","Penghasilan Ibu"]
DIMENSI = {"C1":["Aktif DTSEN","Desil DTSEN","No. KIP","No. KKS"], "C2":EKONOMI,
 "C3":["Kepemilikan Rumah","Sumber Listrik","Luas Tanah","Luas Bangunan","Sumber Air","MCK"],
 "C4":["Prestasi Siswa","Jumlah Tanggungan",JARAK]}

def load_rules(path="rules_config.json"):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def bersihkan(df, simulasi_jarak=True):
    df = df.copy()
    if "Sumber Bangunan" in df and "Luas Bangunan" not in df:
        df = df.rename(columns={"Sumber Bangunan":"Luas Bangunan"})
    laporan = df.isna().sum()
    if JARAK not in df:  # data SIMULASI; ganti dengan data asli bila ada
        df[JARAK] = np.random.default_rng(42).integers(1, 61, len(df)) if simulasi_jarak else np.nan
    for c in df.columns.drop(JARAK):
        s = df[c].fillna(KOSONG).astype(str).str.replace(r"\s+", " ", regex=True).str.strip()
        s = s.str.replace("(?i)provensi", "Provinsi", regex=True).replace("", KOSONG)
        df[c] = s
    df[JARAK] = pd.to_numeric(df[JARAK], errors="coerce")
    return df, laporan[laporan > 0]

def poin(row, cfg):
    bk, bu, k = cfg["bobot_khusus"], cfg["bobot_prioritas_umum"], cfg["pengali"]
    ada = lambda v: str(v).strip().lower() not in ["-","","0","nan","none","tidak ada",KOSONG.lower()]
    m = re.search(r"\d+", str(row.get("Desil DTSEN", "")))
    desil = int(m.group()) if m else None
    p = {"Aktif DTSEN": bk["aktif_dtsen"] if str(row.get("Aktif DTSEN","")).lower().strip() == "aktif" else 0,
         "Desil DTSEN": bk["desil"].get(str(desil), 0),
         "No. KIP": bk["no_kip"]*k["kartu"] if ada(row.get("No. KIP","")) else 0,
         "No. KKS": bk["no_kks"]*k["kartu"] if ada(row.get("No. KKS","")) else 0}
    for col, aturan in ATURAN.items():
        t = str(row.get(col, KOSONG)).lower()
        # data tidak diketahui diberi poin terendah agar tidak menguntungkan
        v = bu[aturan[-1][1]] if t == KOSONG.lower() else next(bu[pr] for pola, pr in aturan if re.search(pola, t))
        p[col] = v * (k["ekonomi"] if col in EKONOMI else 1)
    j = row.get(JARAK)
    pr = "P5" if pd.isna(j) or j < 5 else "P4" if j <= 10 else "P3" if j <= 20 else "P2" if j <= 30 else "P1"
    p[JARAK] = bu[pr] * k["jarak"]
    return p, desil

def batas_kriteria(cfg):
    """Min dan max tiap kriteria, dihitung dinamis dari cfg."""
    bk, bu, k = cfg["bobot_khusus"], cfg["bobot_prioritas_umum"], cfg["pengali"]
    b = {"Aktif DTSEN":(0,bk["aktif_dtsen"]), "Desil DTSEN":(0,max(bk["desil"].values())),
         "No. KIP":(0,bk["no_kip"]*k["kartu"]), "No. KKS":(0,bk["no_kks"]*k["kartu"])}
    for col, aturan in list(ATURAN.items()) + [(JARAK, [("",f"P{i}") for i in range(1,6)])]:
        v = [bu[pr] for _, pr in aturan]
        f = k["ekonomi"] if col in EKONOMI else k["jarak"] if col == JARAK else 1
        b[col] = (min(v)*f, max(v)*f)
    return b

def trapmf(x, a, b, c, d):
    x = np.asarray(x, float)
    naik = (x-a)/(b-a) if b > a else (x >= a)*1.0
    turun = (d-x)/(d-c) if d > c else (x <= d)*1.0
    return np.clip(np.minimum(naik, turun), 0, 1)

Y = np.linspace(0, 1, 1001)
SET = [(0,0,.2,.5), (.2,.5,.5,.8), (.5,.8,1,1)]  # rendah, sedang (segitiga), tinggi

def centroid(kuat):
    agg = np.max([np.minimum(w, trapmf(Y,*s)) for w, s in zip(kuat, SET)], axis=0)
    return float((Y*agg).sum()/agg.sum())

def fuzzy(p, batas):
    nilai, bobot = [], []
    for kolom in DIMENSI.values():
        lo, hi = (sum(batas[c][i] for c in kolom) for i in (0,1))
        x = (sum(p[c] for c in kolom)-lo)/(hi-lo)
        nilai.append([float(trapmf(x,*s)) for s in SET]); bobot.append(hi)
    # aturan: IF Ci rendah/sedang/tinggi THEN kelayakan sama; kekuatan = rata-rata berbobot
    kuat = np.average(nilai, axis=0, weights=bobot)
    lo, hi = centroid([1,0,0]), centroid([0,0,1])
    return float(np.clip((centroid(kuat)-lo)/(hi-lo), 0, 1))

def evaluasi(df, cfg):
    batas, hasil = batas_kriteria(cfg), []
    fm = cfg["fuzzy_membership"]
    for _, row in df.iterrows():
        p, desil = poin(row, cfg)
        gugur = desil is not None and desil >= 5
        idx = 0.0 if gugur else round(fuzzy(p, batas), 4)
        kat = ("GUGUR ADMINISTRATIF" if gugur else "SANGAT LAYAK" if idx >= fm["sangat_layak_min"]
               else "LAYAK" if idx >= fm["layak_min"] else "DIPERTIMBANGKAN" if idx >= fm["dipertimbangkan_min"] else "KURANG LAYAK")
        hasil.append({"Skor_Pakar":sum(p.values()), "Indeks_Fuzzy":idx, "Kategori_FDSS":kat, "Flag_Gugur":gugur})
    out = pd.concat([df.reset_index(drop=True), pd.DataFrame(hasil)], axis=1)
    sah = out[~out.Flag_Gugur]
    kunci = pd.Series(list(zip(sah.Indeks_Fuzzy, sah.Skor_Pakar)), index=sah.index)
    urut = {v:i for i, v in enumerate(sorted(set(kunci)))}
    out["Peringkat"] = kunci.map(urut).rank(ascending=False, method="min")  # seri = sama
    return out.sort_values(["Peringkat","No_Pendaftaran"], na_position="last").reset_index(drop=True)

def saw(df, cfg):
    batas = batas_kriteria(cfg); total = sum(h for _, h in batas.values())
    sah = df[df.Desil_ok] if "Desil_ok" in df else df[~evaluasi(df,cfg).set_index("No_Pendaftaran").loc[df.No_Pendaftaran,"Flag_Gugur"].values]
    skor = sah.apply(lambda r: sum(v/batas[c][1]*batas[c][1]/total for c, v in poin(r,cfg)[0].items() if batas[c][1]), axis=1)
    return pd.DataFrame({"No_Pendaftaran":sah.No_Pendaftaran, "Skor_SAW":skor, "Peringkat_SAW":skor.rank(ascending=False, method="min")})

def sensitivitas(df, cfg):
    skenario = {"S1 Baseline":{}, "S2 Ekonomi":{"ekonomi":1.5,"kartu":0.7}, "S3 Pelosok":{"jarak":2.0}}
    rank = {}
    for nama, ubah in skenario.items():
        c = copy.deepcopy(cfg); c["pengali"].update(ubah)
        rank[nama] = evaluasi(df, c).set_index("No_Pendaftaran").Peringkat
    tabel = pd.DataFrame(rank).dropna()
    return tabel, tabel.rank().corr()  # Spearman = Pearson pada peringkat

def koneksi(db="data_kip.db"):
    con = sqlite3.connect(db, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript("""
    CREATE TABLE IF NOT EXISTS calon_pendaftar(no_pendaftaran TEXT PRIMARY KEY, data_json TEXT, status_verifikasi TEXT, updated_at TEXT);
    CREATE TABLE IF NOT EXISTS hasil_evaluasi_fdss(no_pendaftaran TEXT PRIMARY KEY, skor_pakar REAL, indeks_fuzzy REAL, kategori TEXT, peringkat REAL, evaluated_at TEXT);
    CREATE TABLE IF NOT EXISTS calon_penerima(no_pendaftaran TEXT PRIMARY KEY, tanggal TEXT);
    CREATE TABLE IF NOT EXISTS penetapan_final(no_pendaftaran TEXT PRIMARY KEY, nomor_sk TEXT, tanggal TEXT);
    CREATE TABLE IF NOT EXISTS log_aturan(waktu TEXT, config_json TEXT);""")
    return con

def sekarang():
    return datetime.now().isoformat(timespec="seconds")

def simpan(con, row, status="Menunggu Verifikasi"):
    with con:
        con.execute("INSERT OR REPLACE INTO calon_pendaftar VALUES(?,?,?,?)",
                    (row["No_Pendaftaran"], json.dumps(row, default=str), status, sekarang()))

def muat(con):
    return pd.DataFrame([json.loads(r[0]) for r in con.execute("SELECT data_json FROM calon_pendaftar")])

def evaluasi_ulang(con, cfg):
    df = muat(con)
    if df.empty: return df
    out = evaluasi(bersihkan(df, False)[0], cfg)
    with con:
        con.executemany("INSERT OR REPLACE INTO hasil_evaluasi_fdss VALUES(?,?,?,?,?,?)",
          [(r.No_Pendaftaran, r.Skor_Pakar, r.Indeks_Fuzzy, r.Kategori_FDSS, r.Peringkat, sekarang()) for r in out.itertuples()])
    return out
