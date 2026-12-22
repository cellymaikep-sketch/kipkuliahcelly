import json, re, shutil, sqlite3, datetime as dt
from pathlib import Path
import numpy as np, pandas as pd

BASE = Path(__file__).parent
CFG = BASE / "rules_config.json"
DB = BASE / "spk_kip.db"

def load_cfg():
    return json.loads(CFG.read_text())

def save_cfg(cfg):
    d = BASE / "05_SISTEM_UPDATE_AMAN"; d.mkdir(exist_ok=True)
    shutil.copy(CFG, d / f"rules_{dt.datetime.now():%Y%m%d_%H%M%S_%f}.json")
    CFG.write_text(json.dumps(cfg, indent=1))

def generate(n=100, seed=42):
    r, cfg = np.random.default_rng(seed), load_cfg()
    df = pd.DataFrame({"No_Pendaftaran": [f"KIP{i:04d}" for i in range(1, n+1)]})
    for k, a in cfg["kriteria"].items():
        if "map" in a: df[k] = r.choice(list(a["map"]), n)
    df["Desil"] = r.integers(1, 8, n).astype(str)
    df["Penghasilan Ortu"] = r.integers(3, 50, n) * 100000
    df["Tanggungan"] = r.integers(1, 7, n)
    df["Jarak Pusat Kota (KM)"] = r.integers(1, 61, n)
    return df

def clean(df):
    """Rapikan teks dan angka tanpa menghapus baris. Kembalikan (data, jumlah NaN)."""
    df, cfg, kosong = df.copy(), load_cfg(), df.isna().sum()
    typo = {"provensi": "provinsi", "0 m2": "0 m2"}
    for k in df.columns:
        if k == "No_Pendaftaran": continue
        if "batas" in cfg["kriteria"].get(k, {}):
            df[k] = pd.to_numeric(df[k], errors="coerce")  # NaN = 0 poin
        else:
            s = df[k].fillna("Tidak Diketahui").astype(str)
            s = s.map(lambda x: re.sub(r"\s+", " ", x).strip().lower())
            df[k] = s.replace(typo)
    return df, kosong

def poin(v, a):
    if "map" in a: return a["map"].get(str(v), 0)
    if pd.isna(v): return 0
    return next((p for batas, p in a["batas"] if v <= batas), 0)

def maks(a):
    return max(a["map"].values()) if "map" in a else max(p for _, p in a["batas"])

def rentang(cfg):
    """SKOR_MIN dan SKOR_MAX dinamis dari isi cfg."""
    lo = hi = 0
    for a in cfg["kriteria"].values():
        ps = list(a["map"].values()) if "map" in a else [p for _, p in a["batas"]]
        lo += a["bobot"] * min(ps); hi += a["bobot"] * max(ps)
    return lo, hi

def trap(x, a, b, c, d):
    if b <= x <= c: return 1.0
    if a < x < b: return (x-a)/(b-a)
    if c < x < d: return (d-x)/(d-c)
    return 0.0

Z = np.linspace(0, 1, 501)
OUT = [np.clip((0.5-Z)/0.5, 0, 1), np.clip(1-abs(Z-0.5)/0.3, 0, 1), np.clip((Z-0.5)/0.5, 0, 1)]

def centroid(kekuatan):
    agg = np.max([np.minimum(s, m) for s, m in zip(kekuatan, OUT)], axis=0)
    return float((Z*agg).sum()/agg.sum()) if agg.sum() else 0.0

MIN_C, MAX_C = centroid([1, 0, 0]), centroid([0, 0, 1])

def evaluate(df, cfg=None):
    cfg = cfg or load_cfg()
    df, _ = clean(df)
    f, hasil = cfg["fuzzy"], []
    for _, row in df.iterrows():
        skor, kuat, total, per = 0, np.zeros(3), 0, {}
        for d in ["C1", "C2", "C3", "C4"]:
            item = [(k, a) for k, a in cfg["kriteria"].items() if a["dim"] == d]
            s = sum(a["bobot"]*poin(row.get(k, np.nan), a) for k, a in item)
            m = sum(a["bobot"]*maks(a) for _, a in item)
            if not m: continue
            x = s/m
            mu = [trap(x, *f["rendah"]), trap(x, f["sedang"][0], f["sedang"][1], f["sedang"][1], f["sedang"][2]), trap(x, *f["tinggi"])]
            kuat += m*np.array(mu); total += m; skor += s; per[d] = round(x, 3)
        idx = np.clip((centroid(kuat/total)-MIN_C)/(MAX_C-MIN_C), 0, 1)
        hasil.append({**per, "Skor_Pakar": skor, "Indeks_Fuzzy": round(float(idx), 4)})
    out = pd.concat([df.reset_index(drop=True), pd.DataFrame(hasil)], axis=1)
    out["Flag_Gugur"] = pd.to_numeric(out["Desil"], errors="coerce") >= 5
    ok = out[~out.Flag_Gugur]
    # peringkat: Indeks_Fuzzy dulu, lalu Skor_Pakar; kembar sempurna = sama
    kunci = pd.Series(list(zip(ok.Indeks_Fuzzy, ok.Skor_Pakar)), index=ok.index)
    urut = {v: i for i, v in enumerate(sorted(set(kunci)))}
    out["Peringkat"] = kunci.map(urut).rank(ascending=False, method="min")
    out["Peringkat"] = out["Peringkat"].astype("Int64")
    c, s = cfg["cutoff"], out.Indeks_Fuzzy*100
    out["Keputusan"] = np.select([out.Flag_Gugur, s >= c["layak"], s >= c["pertimbang"]],
        ["GUGUR ADMINISTRATIF", "LAYAK", "DIPERTIMBANGKAN"], "TIDAK LAYAK")
    return out.sort_values("Peringkat", na_position="last")

def saw(df):
    cfg = load_cfg(); d, _ = clean(df)
    d = d[pd.to_numeric(d.Desil, errors="coerce") < 5]
    d = d.reindex(columns=list(dict.fromkeys([*d.columns, *cfg["kriteria"]])))
    total = sum(a["bobot"]*maks(a) for a in cfg["kriteria"].values())
    v = sum(a["bobot"]*maks(a)*d[k].map(lambda x: poin(x, a))/maks(a) for k, a in cfg["kriteria"].items())/total
    return pd.DataFrame({"No_Pendaftaran": d.No_Pendaftaran, "SAW": v, "Rank_SAW": v.rank(ascending=False, method="min")})

def skenario(df):
    base = load_cfg(); hasil = {}
    ubah = {"Baseline": {}, "Ekonomi": {"Pekerjaan Ortu": 1.5, "Penghasilan Ortu": 1.5, "Kartu": 0.7},
            "Pelosok": {"Jarak Pusat Kota (KM)": 2}}
    for nama, u in ubah.items():
        cfg = json.loads(json.dumps(base))
        for k, x in u.items(): cfg["kriteria"][k]["bobot"] *= x
        hasil[nama] = evaluate(df, cfg).set_index("No_Pendaftaran").Peringkat
    rank = pd.DataFrame(hasil).dropna().astype(float)
    return rank.sort_values("Baseline"), rank.rank().corr()  # Spearman

def db():
    c = sqlite3.connect(DB, timeout=30); c.execute("PRAGMA journal_mode=WAL"); return c

def baca(tabel):
    with db() as c:
        ada = c.execute("select 1 from sqlite_master where name=?", (tabel,)).fetchone()
        return pd.read_sql(f"select * from {tabel}", c) if ada else pd.DataFrame()

def tulis(df, tabel, aksi):
    now = dt.datetime.now().isoformat(timespec="seconds")
    with db() as c:
        df.assign(Diperbarui=now).to_sql(tabel, c, if_exists="replace", index=False)
        pd.DataFrame([{"waktu": now, "aksi": aksi}]).to_sql("log_audit", c, if_exists="append", index=False)

def batch():
    p = baca("pendaftar")
    if p.empty:
        p = generate(); tulis(p, "pendaftar", "data awal")
    p = p.drop(columns="Diperbarui", errors="ignore")
    tulis(evaluate(p), "hasil_evaluasi_fdss", "batch re-evaluation")
