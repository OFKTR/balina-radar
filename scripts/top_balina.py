#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""En çok kazanan Hyperliquid balinaları: bizim listede mi, değilse neden, kopyalasaydık ne olurdu (30 gün)."""
import json, sys, time
sys.path.insert(0, "scripts")
import vip_test as V
import guncelle as G

V.SLIP = 0.002
data = json.load(open("data.json")); st = json.load(open("state.json"))
ours = {w["addr"]: w for w in data["whales"]}
kar = json.load(open("vip_karne_baslangic.json"))
rank, srank = data.get("coin_rank") or {}, data.get("stock_rank") or {}
lb = G.get_json(G.LEADERBOARD_URL)
rows = lb.get("leaderboardRows", lb)
C = G.C
L = []
for r in rows:
    try:
        wp = {k: v for k, v in r["windowPerformances"]}
        L.append({"addr": r["ethAddress"].lower(), "name": r.get("displayName") or "", "av": float(r["accountValue"]),
                  "mp": float(wp["month"]["pnl"]), "mr": float(wp["month"]["roi"]), "mv": float(wp["month"].get("vlm", 0)),
                  "wr": float(wp["week"]["roi"]), "ap": float(wp["allTime"]["pnl"]), "ar": float(wp["allTime"]["roi"])})
    except Exception:
        pass
print(f"liderlik tablosu: {len(L)} hesap")

def neden(x):
    if x["addr"] in ours:
        return "LİSTEDE"
    r = []
    if x["av"] < C["MIN_ACCOUNT_VALUE"]: r.append(f"hesap küçük ({x['av']/1e3:.0f}K$)")
    if x["ap"] < C["MIN_ALLTIME_PNL"]: r.append("toplam kârı az")
    if x["mp"] < -0.10 * x["av"]: r.append("bu ay %10+ zararda")
    if x["wr"] < C["MIN_WEEK_ROI"]: r.append(f"bu hafta %{x['wr']*100:.0f}")
    if x["mv"] <= 0: r.append("bu ay hiç işlem yok")
    elif x["mv"] / x["av"] > C["MAX_VOLUME_RATIO"]: r.append(f"aşırı hacim (hesabın {x['mv']/x['av']:.0f} katı, robot/market maker)")
    h = (st.get("cand_cache", {}).get(x["addr"]) or {}).get("hist")
    if not r and h:
        proven = (h["age_days"] >= C["PROVEN_DAYS"] and h["months"] >= C["PROVEN_MONTHS"]
                  and (h["month_ratio"] or 0) >= C["PROVEN_MONTH_RATIO"] and h["dd_all"] < C["PROVEN_MAX_DD"])
        if h["perp_pnl_all"] < C["MIN_ALLTIME_PNL"] * 0.5: r.append("kârı vadeli işlemden değil (coin/vault)")
        if x["mr"] > C["HIGH_MONTH_ROI"] and not proven: r.append(f"bu ay %{x['mr']*100:.0f}, uzun geçmişi yok")
        if h["max_dd"] > C["MAX_MONTH_DD"] and not proven: r.append(f"ay içinde %{h['max_dd']*100:.0f} düşüş")
        if h["dd_all"] > 1.0 and not proven: r.append("geçmişte hesabını sıfırlayacak kadar kaybetmiş")
        if not r: r.append("ön elemeyi geçti; işlem kalitesi (kâr faktörü/robot/aktiflik/zarara ekleme) ya da puan yetmedi")
    elif not r:
        r.append("henüz incelenmedi")
    return "; ".join(r)

now = int(time.time() * 1000); start = now - 30 * V.DAY
mids = {k: float(v) for k, v in V.post({"type": "allMids"}).items() if not k.startswith("@")}
V.ALLOW_DEX.add("xyz"); mids.update({k: float(v) for k, v in V.post({"type": "allMids", "dex": "xyz"}).items()})
cache_c = {}
def kopya(a):
    """Bu balinayı son 30 gün botun kurallarıyla kopyalasaydık (marjine göre getiri toplamı, işlem sayısı)."""
    try:
        f = V.all_fills(a, start)
    except Exception:
        return None
    res = []
    for e in V.episodes(f, start):
        c = e["coin"]; r_ = rank.get(c); s_ = srank.get(c)
        if (not r_ and not s_) or c not in mids:
            continue
        thr = 250_000 if s_ else 1_000_000 if r_ <= 20 else 100_000
        k = next((j for j, (t, sz, px) in enumerate(e["pts"]) if abs(sz) * px >= thr), None)
        if k is None:
            continue
        tend = e["pts"][-1][0] if e.get("closed") else now
        if tend - e["pts"][k][0] < 120_000:
            continue
        if c not in cache_c:
            cache_c[c] = V.candles(c, start - V.DAY, now); time.sleep(0.3)
        ret, _, _ = V.sim_trade(e, k, cache_c[c], 5, mids[c], 0.15 * 0.73)
        res.append(ret)
    return (len(res), sum(res), sum(1 for x in res if x > 0))

def show(title, key, n=15, filt=lambda x: True):
    print(f"\n===== {title} =====")
    print("sıra | hesap | ad | hesap değeri | bu ay kâr | bu ay ROI | toplam kâr | bizde? / neden | 30 gün kopya")
    for i, x in enumerate(sorted([x for x in L if filt(x)], key=key)[:n], 1):
        nd = neden(x)
        kp = ""
        if x["addr"] in ours:
            k_ = kar.get(x["addr"]) or {}
            kp = f"karne kripto {(k_.get('kripto') or {}).get('n',0)} işlem %{(k_.get('kripto') or {}).get('ret',0)*100:+.0f} | hisse {(k_.get('hisse') or {}).get('n',0)} işlem %{(k_.get('hisse') or {}).get('ret',0)*100:+.0f}"
        else:
            r = kopya(x["addr"]); time.sleep(0.5)
            kp = "kopya hesaplanamadı" if r is None else (f"{r[0]} işlem, %{r[1]*100:+.0f}, kazanan {r[2]}" if r[0] else "kurala uyan işlem yok")
        print(f"{i:2} | {x['addr'][:10]} | {x['name'][:14]:14} | {x['av']/1e6:6.2f}M | {x['mp']/1e6:+6.2f}M | %{x['mr']*100:+6.0f} | {x['ap']/1e6:+7.2f}M | {nd} | {kp}")

show("BU AY EN ÇOK KAZANANLAR ($)", lambda x: -x["mp"])
show("BU AY EN YÜKSEK GETİRİ (%, hesap 100K$+)", lambda x: -x["mr"], filt=lambda x: x["av"] >= 100_000)
show("TÜM ZAMANLAR EN ÇOK KAZANANLAR ($)", lambda x: -x["ap"])
