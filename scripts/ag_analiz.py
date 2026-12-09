#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BİNANCE BÜYÜK TRADER VERİSİ FİYATI TAHMİN EDİYOR MU? (6 ay, ikiye bölünmüş)
Kaynak: data.binance.vision (5 dakikalık 'metrics' + saatlik mumlar).
Göstergeler (her saat):
  top_poz   : büyük traderların pozisyon long/short oranı (para ağırlıklı)
  ayrisma   : büyük traderlar (para) vs tüm hesaplar (kişi) — "akıllı para kalabalıktan farklı mı"
  top_degisim: büyük trader oranının 24 saatlik değişimi (yeni para giriyor mu)
  taker     : son 4 saatte piyasa alıcıları / satıcıları
  oi_fiyat  : açık pozisyon artarken fiyat yükseliyor mu (yeni long) / düşüyor mu (yeni short)
Her gösterge, coin kendi geçmişine göre (önceki 30 gün) standartlaştırılır. İlk 3 ayda (eğitim) en yüksek %20 / en düşük %20
dilimlerin sonraki 4/24 saatlik getirisi ölçülür; aynı kural son 3 ayda (test) denenir."""
import io, zipfile, csv, json, sys, time, math, statistics, collections, urllib.request, datetime
from concurrent.futures import ThreadPoolExecutor

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "LINK", "AVAX", "SUI", "ADA", "LTC", "HYPE"]
DAYS = 182
BASE = "https://data.binance.vision/data/futures/um"


def get(url):
    for i in range(3):
        try:
            return urllib.request.urlopen(url, timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(2)
        except Exception:
            time.sleep(2)
    return None


def rows_from_zip(b):
    if not b:
        return []
    z = zipfile.ZipFile(io.BytesIO(b))
    with z.open(z.namelist()[0]) as f:
        txt = io.TextIOWrapper(f, encoding="utf-8")
        r = list(csv.reader(txt))
    if r and not r[0][0].replace(".", "").isdigit():
        r = r[1:]
    return r


def load(coin):
    sym = coin + "USDT"
    today = datetime.date.today()
    days = [today - datetime.timedelta(days=i) for i in range(1, DAYS + 1)]
    urls_m = [f"{BASE}/daily/metrics/{sym}/{sym}-metrics-{d}.zip" for d in days]
    urls_k = [f"{BASE}/daily/klines/{sym}/1h/{sym}-1h-{d}.zip" for d in days]
    with ThreadPoolExecutor(16) as ex:
        mz = list(ex.map(get, urls_m)); kz = list(ex.map(get, urls_k))
    met = {}
    for b in mz:
        for r in rows_from_zip(b):
            # create_time,symbol,sum_open_interest,sum_open_interest_value,count_toptrader_long_short_ratio,
            # sum_toptrader_long_short_ratio,count_long_short_ratio,sum_taker_long_short_vol_ratio
            try:
                t = datetime.datetime.strptime(r[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc)
                h = int(t.timestamp()) // 3600 * 3600
                met[h] = (float(r[3] or 0), float(r[4] or 0), float(r[5] or 0), float(r[6] or 0), float(r[7] or 0))
            except Exception:
                continue
    px = {}
    for b in kz:
        for r in rows_from_zip(b):
            try:
                px[int(r[0]) // 1000 // 3600 * 3600] = float(r[4])
            except Exception:
                continue
    return met, px


def zscore(series, i, win=720):
    lo = max(0, i - win)
    w = [x for x in series[lo:i] if x is not None]
    if len(w) < 200 or series[i] is None:
        return None
    m = statistics.fmean(w); s = statistics.pstdev(w)
    return (series[i] - m) / s if s > 0 else None


def main():
    allrows = []
    for c in COINS:
        met, px = load(c)
        hs = sorted(h for h in px if h in met)
        if len(hs) < 1500:
            print(f"{c}: veri yetersiz ({len(hs)} saat)"); continue
        P = [px[h] for h in hs]; M = [met[h] for h in hs]
        top = [math.log(m[2]) if m[2] > 0 else None for m in M]
        crowd = [math.log(m[3]) if m[3] > 0 else None for m in M]
        ayr = [(a - b) if a is not None and b is not None else None for a, b in zip(top, crowd)]
        tdeg = [None] * 24 + [(top[i] - top[i - 24]) if top[i] is not None and top[i - 24] is not None else None for i in range(24, len(top))]
        tak = [None] * 4 + [statistics.fmean(math.log(M[j][4]) for j in range(i - 4, i) if M[j][4] > 0) if all(M[j][4] > 0 for j in range(i - 4, i)) else None for i in range(4, len(M))]
        oif = [None] * 24 + [((M[i][0] / M[i - 24][0] - 1) * (1 if P[i] > P[i - 24] else -1)) if M[i - 24][0] else None for i in range(24, len(M))]
        feats = {"top_poz": top, "ayrisma": ayr, "top_degisim": tdeg, "taker": tak, "oi_fiyat": oif}
        Z = {k: [None] * len(hs) for k in feats}
        for k, ser in feats.items():
            for i in range(len(hs)):
                if i % 1 == 0:
                    Z[k][i] = zscore(ser, i)
        for i in range(len(hs) - 24):
            if i % 4:
                continue                                  # 4 saatte bir örnek (örtüşmeyi azalt)
            row = {"coin": c, "t": hs[i], "r4": P[i + 4] / P[i] - 1, "r24": P[i + 24] / P[i] - 1}
            for k in Z:
                row[k] = Z[k][i]
            allrows.append(row)
        print(f"{c}: {len(hs)} saat")
    if not allrows:
        return
    ts = sorted(r["t"] for r in allrows); cut = ts[len(ts) // 2]
    # piyasa ortalamasını çıkar: coin'in getirisi - o andaki tüm coinlerin ortalaması (genel yükseliş/düşüşü ayıkla)
    byt = collections.defaultdict(list)
    for r in allrows:
        byt[r["t"]].append(r)
    for t, rs in byt.items():
        m4 = statistics.fmean(x["r4"] for x in rs); m24 = statistics.fmean(x["r24"] for x in rs)
        for x in rs:
            x["e4"] = x["r4"] - m4; x["e24"] = x["r24"] - m24
    print(f"\neğitim: ilk 3 ay, test: son 3 ay (kesim {datetime.datetime.utcfromtimestamp(cut):%Y-%m-%d})")
    print("gösterge     | dönem  | yüksek %20 → 24s | düşük %20 → 24s | fark (24s) | fark (4s) | piyasaya göre fark (24s) | örnek")
    out = {}
    for k in ("top_poz", "ayrisma", "top_degisim", "taker", "oi_fiyat"):
        tr = [r for r in allrows if r["t"] < cut and r[k] is not None]
        if len(tr) < 200:
            continue
        vals = sorted(r[k] for r in tr)
        hi_t, lo_t = vals[int(len(vals) * 0.8)], vals[int(len(vals) * 0.2)]
        for name, part in (("eğitim", tr), ("TEST", [r for r in allrows if r["t"] >= cut and r[k] is not None])):
            hi = [r for r in part if r[k] >= hi_t]; lo = [r for r in part if r[k] <= lo_t]
            if not hi or not lo:
                continue
            f = lambda xs, key: statistics.fmean(x[key] for x in xs) * 100
            d24, d4, de = f(hi, "r24") - f(lo, "r24"), f(hi, "r4") - f(lo, "r4"), f(hi, "e24") - f(lo, "e24")
            print(f"{k:12} | {name:6} | {f(hi,'r24'):+6.2f}%         | {f(lo,'r24'):+6.2f}%        | {d24:+6.2f}%   | {d4:+6.2f}%  | {de:+6.2f}%                  | {len(hi)}/{len(lo)}")
            out[f"{k}_{name}"] = {"fark24": round(d24, 3), "fark4": round(d4, 3), "piyasa_fark24": round(de, 3)}
    json.dump(out, open("ag_sonuc.json", "w"), indent=1)
    print("\nOkuma: 'fark' pozitifse gösterge yüksekken fiyat sonra daha çok yükselmiş (takip et), negatifse tersine (kalabalığın tersi).")
    print("Bir gösterge ancak eğitimde ve TESTTE aynı işaretle ve anlamlı büyüklükte çıkarsa işe yarar sayılır.")


if __name__ == "__main__":
    main()
