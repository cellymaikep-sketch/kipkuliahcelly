import re
import json
import numpy as np
import pandas as pd
from datetime import datetime

def load_rules(config_path="rules_config.json"):
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)

def evaluate_applicant(row, cfg):
    skor = 0
    gagal_mutlak = False
    alasan_gugur = []
    detail = {}

    bk = cfg["bobot_khusus"]
    bu = cfg["bobot_prioritas_umum"]

    # 1. Aktif DTSEN (+100)
    t_dtsen = str(row.get("Aktif DTSEN", "")).lower().strip()
    if "aktif" in t_dtsen and "tidak" not in t_dtsen:
        skor += bk["aktif_dtsen"]
        detail["Aktif DTSEN"] = bk["aktif_dtsen"]
    else:
        detail["Aktif DTSEN"] = 0

    # 2. Desil DTSEN (1=150, 2=100, 3=70, 4=30, 5-10=Gugur Mutlak)
    match = re.search(r"\d+", str(row.get("Desil DTSEN", "")))
    if match:
        d = int(match.group())
        if str(d) in bk["desil"]:
            skor += bk["desil"][str(d)]
            detail["Desil DTSEN"] = bk["desil"][str(d)]
        elif d >= 5:
            gagal_mutlak = True
            alasan_gugur.append(f"Terdeteksi pada Desil {d} (Aturan: Desil 5-10 Tidak Memenuhi Syarat)")
            detail["Desil DTSEN"] = 0
    else:
        detail["Desil DTSEN"] = 0

    # 3. No. KIP (+100)
    t_kip = str(row.get("No. KIP", "")).strip()
    if t_kip not in ["-", "", "0", "nan", "None", "Tidak Diketahui", "Tidak Ada"]:
        skor += bk["no_kip"]
        detail["No. KIP"] = bk["no_kip"]
    else:
        detail["No. KIP"] = 0

    # 4. No. KKS (+100)
    t_kks = str(row.get("No. KKS", "")).strip()
    if t_kks not in ["-", "", "0", "nan", "None", "Tidak Diketahui", "Tidak Ada"]:
        skor += bk["no_kks"]
        detail["No. KKS"] = bk["no_kks"]
    else:
        detail["No. KKS"] = 0

    # 5. Pekerjaan Ayah & Ibu
    def kasta_pekerjaan(teks, is_ibu=False):
        t = str(teks).lower().strip()
        if any(k in t for k in ["belum", "tidak bekerja"]):
            return bu["P1"]
        if is_ibu and "ibu rumah tangga" in t:
            return bu["P1"]
        if any(k in t for k in ["buruh", "harian lepas", "pembantu"]):
            return bu["P2"]
        if any(k in t for k in [
            "tukang", "tabib", "paraji", "mekanik", "sopir", "pandai besi",
            "penata", "seniman", "ustadz", "mubaligh"
        ]):
            return bu["P3"]
        if any(k in t for k in [
            "perdagangan", "pedagang", "petani", "pekebun", "peternak",
            "nelayan", "perikanan", "industri", "konstruksi", "transportasi"
        ]):
            return bu["P4"]
        if any(k in t for k in [
            "guru", "perawat", "bidan", "karyawan", "swasta", "honorer",
            "tata usaha", "operator", "wartawan", "pensiunan"
        ]):
            return bu["P5"]
        return bu["P6"]

    p_ayah = kasta_pekerjaan(row.get("Pekerjaan Ayah", ""), False)
    p_ibu = kasta_pekerjaan(row.get("Pekerjaan Ibu", ""), True)
    skor += (p_ayah + p_ibu)
    detail["Pekerjaan Ortu"] = p_ayah + p_ibu

    # 6. Tingkat Penghasilan Ayah & Ibu
    def kasta_penghasilan(teks):
        t = str(teks).lower().strip()
        if "tidak berpenghasilan" in t:
            return bu["P1"]
        elif "<" in t or "kurang" in t or ("1.000.000" in t and "–" not in t and "-" not in t):
            return bu["P2"]
        elif "1.000.000" in t and "2.500.000" in t:
            return bu["P3"]
        elif "2.500.001" in t:
            return bu["P4"]
        elif ">" in t or "4.000.000" in t:
            return bu["P5"]
        return bu["P5"]

    g_ayah = kasta_penghasilan(row.get("Penghasilan Ayah", ""))
    g_ibu = kasta_penghasilan(row.get("Penghasilan Ibu", ""))
    skor += (g_ayah + g_ibu)
    detail["Penghasilan Ortu"] = g_ayah + g_ibu

    # 7. Kepemilikan Rumah
    t_rumah = str(row.get("Kepemilikan Rumah", "")).lower()
    if "bebas sewa" in t_rumah or "menumpang" in t_rumah: p_rumah = bu["P1"]
    elif "kontrak" in t_rumah or "sewa" in t_rumah: p_rumah = bu["P2"]
    elif "milik sendiri" in t_rumah: p_rumah = bu["P3"]
    else: p_rumah = bu["P4"]
    skor += p_rumah

    # 8. Sumber Listrik
    t_listrik = str(row.get("Sumber Listrik", "")).lower()
    if "tidak ada" in t_listrik: p_listrik = bu["P1"]
    elif "menumpang" in t_listrik: p_listrik = bu["P2"]
    elif "genset" in t_listrik or "mandiri" in t_listrik: p_listrik = bu["P3"]
    else: p_listrik = bu["P4"]
    skor += p_listrik

    # 9. Luas Tanah
    t_tanah = str(row.get("Luas Tanah", "")).lower()
    if "tidak memiliki" in t_tanah or re.search(r"(?<!\d)0 m2", t_tanah): p_tanah = bu["P1"]
    elif "< 50" in t_tanah or "sempit" in t_tanah: p_tanah = bu["P2"]
    elif "50-100" in t_tanah or "sederhana" in t_tanah: p_tanah = bu["P3"]
    elif "101-200" in t_tanah or "menengah" in t_tanah: p_tanah = bu["P4"]
    else: p_tanah = bu["P5"]
    skor += p_tanah

    # 10. Luas / Sumber Bangunan
    col_b = "Luas Bangunan" if "Luas Bangunan" in row else "Sumber Bangunan"
    t_bangunan = str(row.get(col_b, "")).lower()
    if "< 21" in t_bangunan or "sangat sempit" in t_bangunan or "darurat" in t_bangunan: p_bangunan = bu["P1"]
    elif "21 - 36" in t_bangunan or "21-36" in t_bangunan or "kecil" in t_bangunan: p_bangunan = bu["P2"]
    elif "37-60" in t_bangunan or "sederhana" in t_bangunan: p_bangunan = bu["P3"]
    elif "61-100" in t_bangunan or "menengah" in t_bangunan: p_bangunan = bu["P4"]
    else: p_bangunan = bu["P5"]
    skor += p_bangunan

    # 11. Sumber Air
    t_air = str(row.get("Sumber Air", "")).lower()
    if any(w in t_air for w in ["mata air", "sungai", "danau", "waduk", "hujan"]): p_air = bu["P1"]
    elif "sumur gali" in t_air or "terlindung" in t_air: p_air = bu["P2"]
    elif "bor" in t_air or "pompa" in t_air or "isi ulang" in t_air: p_air = bu["P3"]
    else: p_air = bu["P4"]
    skor += p_air

    # 12. MCK
    t_mck = str(row.get("MCK", "")).lower()
    if "berbagi" in t_mck: p_mck = bu["P1"]
    elif "diluar" in t_mck: p_mck = bu["P2"]
    else: p_mck = bu["P3"]
    skor += p_mck

    detail["Rumah & Sanitasi"] = p_rumah + p_listrik + p_tanah + p_bangunan + p_air + p_mck

    # 13. Prestasi Siswa
    t_prestasi = str(row.get("Prestasi Siswa", "")).lower()
    if "nasional" in t_prestasi: p_prestasi = bu["P1"]
    elif "provinsi" in t_prestasi or "provensi" in t_prestasi: p_prestasi = bu["P2"]
    elif "kabupaten" in t_prestasi or "kota" in t_prestasi: p_prestasi = bu["P3"]
    elif "sekolah" in t_prestasi: p_prestasi = bu["P4"]
    else: p_prestasi = bu["P5"]
    skor += p_prestasi

    # 14. Jumlah Tanggungan
    t_tanggungan = str(row.get("Jumlah Tanggungan", "")).lower().strip()
    if ">6" in t_tanggungan or "6" in t_tanggungan: p_tanggungan = bu["P1"]
    elif "5" in t_tanggungan: p_tanggungan = bu["P2"]
    elif "4" in t_tanggungan: p_tanggungan = bu["P3"]
    elif "3" in t_tanggungan: p_tanggungan = bu["P4"]
    elif "2" in t_tanggungan: p_tanggungan = bu["P5"]
    else: p_tanggungan = bu["P6"]
    skor += p_tanggungan

    detail["Prestasi & Tanggungan"] = p_prestasi + p_tanggungan

    # Kriteria 15: jarak ke pusat kota
    j = pd.to_numeric(row.get("Jarak Pusat Kota (KM)"), errors="coerce")
    p_jarak = 0 if pd.isna(j) else bu["P1"] if j > 30 else bu["P2"] if j > 20 else bu["P3"] if j > 10 else bu["P4"] if j >= 5 else bu["P5"]
    poin = {"dtsen": detail.get("Aktif DTSEN", 0), "desil": detail.get("Desil DTSEN", 0),
            "kip": detail.get("No. KIP", 0), "kks": detail.get("No. KKS", 0),
            "pekerjaan": p_ayah + p_ibu, "penghasilan": g_ayah + g_ibu, "rumah": p_rumah, "listrik": p_listrik,
            "tanah": p_tanah, "bangunan": p_bangunan, "air": p_air, "mck": p_mck,
            "prestasi": p_prestasi, "tanggungan": p_tanggungan, "jarak": p_jarak}
    batas, w = batas_kriteria(cfg), cfg.get("pengali", {})
    skor, kuat, total, dim = 0, np.zeros(3), 0, {}
    k = cfg.get("kurva", KURVA)
    for d, anggota in DIMENSI.items():
        s = sum(poin[a] * w.get(a, 1) for a in anggota)
        m = sum(batas[a][1] * w.get(a, 1) for a in anggota)
        x = s / m
        kuat += m * np.array([trap(x, *k["rendah"]), trap(x, *k["sedang"]), trap(x, *k["tinggi"])])
        skor += s; total += m; dim[d] = round(x, 4)
    lo, hi = _centroid([1, 0, 0]), _centroid([0, 0, 1])
    indeks = 0.0 if gagal_mutlak else float(np.clip((_centroid(kuat / total) - lo) / (hi - lo), 0, 1))
    fm = cfg["fuzzy_membership"]
    kategori = ("GUGUR ADMINISTRATIF" if gagal_mutlak else "SANGAT LAYAK" if indeks >= fm["sangat_layak_min"]
                else "LAYAK" if indeks >= fm["layak_min"] else "DIPERTIMBANGKAN" if indeks >= fm["dipertimbangkan_min"] else "KURANG LAYAK")
    detail["Jarak"] = p_jarak
    detail.update(dim)
    return {"Skor_Pakar": skor, "Indeks_Fuzzy": round(indeks, 4), "Kategori_Keputusan": kategori,
            "Flag_Gugur": gagal_mutlak, "Keterangan": "; ".join(alasan_gugur) or "Memenuhi Syarat Administratif",
            "Detail_Poin": detail, "Poin": poin, **dim}

DIMENSI = {"C1": ["dtsen", "desil", "kip", "kks"], "C2": ["pekerjaan", "penghasilan"],
           "C3": ["rumah", "listrik", "tanah", "bangunan", "air", "mck"], "C4": ["prestasi", "tanggungan", "jarak"]}
KURVA = {"rendah": [0, 0, 0.25, 0.5], "sedang": [0.25, 0.5, 0.5, 0.75], "tinggi": [0.5, 0.75, 1, 1]}

def trap(x, a, b, c, d):
    """Trapesium; segitiga bila b == c."""
    if b <= x <= c: return 1.0
    if a < x < b: return (x - a) / (b - a)
    if c < x < d: return (d - x) / (d - c)
    return 0.0

def _centroid(kuat):
    z = np.linspace(0, 1, 501)
    out = [np.clip((0.5 - z) / 0.5, 0, 1), np.clip(1 - abs(z - 0.5) / 0.3, 0, 1), np.clip((z - 0.5) / 0.5, 0, 1)]
    agg = np.max([np.minimum(a, m) for a, m in zip(kuat, out)], axis=0)
    return float((z * agg).sum() / agg.sum())

def batas_kriteria(cfg):
    """(min, max) tiap kriteria, dibaca dinamis dari cfg."""
    bk, p = cfg["bobot_khusus"], cfg["bobot_prioritas_umum"]
    r = lambda n, kali=1: (kali * min(p[f"P{i}"] for i in range(1, n + 1)), kali * max(p[f"P{i}"] for i in range(1, n + 1)))
    return {"dtsen": (0, bk["aktif_dtsen"]), "desil": (min(bk["desil"].values()), max(bk["desil"].values())),
            "kip": (0, bk["no_kip"]), "kks": (0, bk["no_kks"]), "pekerjaan": r(6, 2), "penghasilan": r(5, 2),
            "rumah": r(4), "listrik": r(4), "tanah": r(5), "bangunan": r(5), "air": r(4), "mck": r(3),
            "prestasi": r(5), "tanggungan": r(6), "jarak": r(5)}

def rentang_skor(cfg):
    w = cfg.get("pengali", {})
    b = batas_kriteria(cfg)
    return tuple(sum(v[i] * w.get(k, 1) for k, v in b.items()) for i in (0, 1))

def bersihkan(df):
    """Rapikan spasi, huruf, typo; isi teks kosong. Baris tidak dihapus."""
    df, kosong = df.copy(), df.isna().sum()
    for c in df.columns:
        if c == "Jarak Pusat Kota (KM)":
            df[c] = pd.to_numeric(df[c], errors="coerce"); continue
        s = df[c].fillna("Tidak Diketahui").astype(str).str.replace(r"\s+", " ", regex=True).str.strip()
        s = s.str.replace("provensi", "Provinsi", case=False).replace("", "Tidak Diketahui")
        if c not in ("No_Pendaftaran", "NIK", "Nama Siswa"):
            baku = s.groupby(s.str.lower()).agg(lambda x: x.mode().iloc[0])
            s = s.str.lower().map(baku)
        df[c] = s
    return df, kosong

def evaluasi_data(df, cfg):
    df = bersihkan(df)[0].reset_index(drop=True)
    h = pd.DataFrame([evaluate_applicant(r, cfg) for _, r in df.iterrows()])
    out = pd.concat([df.drop(columns=[c for c in h.columns if c in df.columns]), h], axis=1)
    ok = out[~out.Flag_Gugur.astype(bool)]
    kunci = pd.Series(list(zip(ok.Indeks_Fuzzy, ok.Skor_Pakar)), index=ok.index, dtype=object)
    urut = {v: i for i, v in enumerate(sorted(set(kunci)))}
    out["Peringkat"] = kunci.map(urut).rank(ascending=False, method="min")
    out["Peringkat"] = out.Peringkat.fillna(0).astype(int)
    return out.sort_values(["Flag_Gugur", "Peringkat"]).reset_index(drop=True)

def saw(hasil, cfg):
    b, w = batas_kriteria(cfg), cfg.get("pengali", {})
    ok = hasil[~hasil.Flag_Gugur.astype(bool)].copy()
    total = sum(b[k][1] * w.get(k, 1) for k in b)
    ok["SAW"] = [sum(p[k] * w.get(k, 1) for k in b) / total for p in ok.Poin]
    ok["Rank_SAW"] = ok.SAW.rank(ascending=False, method="min").astype(int)
    return ok

def batch_reevaluasi(conn, cfg):
    """Hitung ulang semua pendaftar dan catat waktunya."""
    d = pd.read_sql_query("SELECT * FROM calon_pendaftar", conn)
    if d.empty: return
    nama = {"no_pendaftaran": "No_Pendaftaran", "aktif_dtsen": "Aktif DTSEN", "desil_dtsen": "Desil DTSEN",
            "no_kip": "No. KIP", "no_kks": "No. KKS", "kepemilikan_rumah": "Kepemilikan Rumah",
            "pekerjaan_ayah": "Pekerjaan Ayah", "pekerjaan_ibu": "Pekerjaan Ibu", "penghasilan_ayah": "Penghasilan Ayah",
            "penghasilan_ibu": "Penghasilan Ibu", "sumber_listrik": "Sumber Listrik", "luas_tanah": "Luas Tanah",
            "luas_bangunan": "Luas Bangunan", "sumber_air": "Sumber Air", "mck": "MCK",
            "prestasi_siswa": "Prestasi Siswa", "jumlah_tanggungan": "Jumlah Tanggungan", "jarak_km": "Jarak Pusat Kota (KM)"}
    h = evaluasi_data(d.rename(columns=nama)[list(nama.values())], cfg)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for _, r in h.iterrows():
        conn.execute("INSERT OR REPLACE INTO hasil_evaluasi_fdss (no_pendaftaran, skor_pakar, indeks_fuzzy, kategori_keputusan, flag_gugur, keterangan, rincian_json, evaluated_at) VALUES (?,?,?,?,?,?,?,?)",
                     (r.No_Pendaftaran, float(r.Skor_Pakar), float(r.Indeks_Fuzzy), r.Kategori_Keputusan, int(r.Flag_Gugur), r.Keterangan, json.dumps(r.Detail_Poin), now))
    conn.commit()
