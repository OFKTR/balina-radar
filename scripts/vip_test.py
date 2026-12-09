#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VIP KOPYA TESTİ: puanı en yüksek 20 balinanın son 30 gündeki işlemlerini bizim kurallarımızla kopyalasaydık?

Her balina için 30 günlük işlem geçmişi alınır, her coin için "pozisyon açtı → kapattı" dönemleri çıkarılır.
Balinanın pozisyonu hesabının belli bir yüzdesine (ciddiyet eşiği) ulaştığı an biz de gireriz.
Bizim kurallar:
  - 100$ başlangıç, işlem başına marjin = bakiyenin %20'si x 0.7 (VIP küçültmesi), kaldıraç 3x (ayrıca 5x denenir)
  - stop: bakiyenin en fazla %6'sı (fiyat mesafesi = 0.06 x bakiye / pozisyon), 1 saatlik mumlarla kontrol
  - balina azalttıkça biz de oranla azaltırız, zirvesinin %25'ine inince hepsini kapatırız, kapatınca kapatırız
  - aynı anda en fazla 4 işlem, aynı coinde tek işlem
  - giriş balinanın fiyatından %0.1 kötü (gecikme), her yönde %0.045 komisyon, fonlama yok sayılır
Basitleştirmeler: kâr kademeleri ve iz süren stop yok (sadece balinayla çıkış + stop).
UYARI: balinalar bugün son dönem başarılarına göre seçildi → sonuçlar olduğundan iyi görünebilir (seçim yanlılığı).
"""
import json, sys, time, collections, urllib.request

INFO = "https://api.hyperliquid.xyz/info"
H = 3600_000
DAY = 24 * H
FEE, SLIP = 0.00045, 0.001
ALLOW_DEX = set()   # hisse/emtia alt borsaları (ör. "xyz") dahil edilsin mi


def post(p, timeout=60):
    for i in range(5):
        try:
            r = urllib.request.Request(INFO, data=json.dumps(p).encode(), headers={"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(r, timeout=timeout).read())
        except Exception:
            if i == 4:
                raise
            time.sleep(3 + 5 * i)


def all_fills(addr, start):
    out, t = [], start
    for _ in range(20):
        f = post({"type": "userFillsByTime", "user": addr, "startTime": t, "aggregateByTime": True})
        if not f:
            break
        f.sort(key=lambda x: x["time"])
        out += f
        if len(f) < 2000:
            break
        t = f[-1]["time"] + 1
        time.sleep(1.5)
    seen, res = set(), []
    for x in out:
        k = (x["time"], x["coin"], x.get("tid"), x["sz"], x["px"])
        if k not in seen:
            seen.add(k); res.append(x)
    return sorted(res, key=lambda x: x["time"])


def acct_history(addr):
    try:
        port = dict(post({"type": "portfolio", "user": addr}))
    except Exception:
        return []
    best = []
    for k in ("month", "perpMonth", "allTime"):
        h = [(int(t), float(v)) for t, v in (port.get(k) or {}).get("accountValueHistory", [])]
        if h and max(v for _, v in h) > (max((v for _, v in best), default=0)):
            best = h
    return sorted(best)


def val_at(hist, t, fallback):
    v = None
    for tt, vv in hist:
        if tt <= t:
            v = vv
        else:
            break
    return v if v and v > 0 else fallback


def episodes(fills, start):
    """coin başına: pozisyon 0'dan açılıp 0'a dönene (ya da ters çevrilene) kadar olan dönemler."""
    per = collections.defaultdict(list)
    for f in fills:
        c = f["coin"]
        if c.startswith("@") or (":" in c and c.split(":")[0] not in ALLOW_DEX):
            continue
        sz = float(f["sz"]) * (1 if f["side"] == "B" else -1)
        st = float(f.get("startPosition") or 0)
        per[c].append((f["time"], st, st + sz, float(f["px"])))
    out = []
    for c, ev in per.items():
        cur = None
        for t, before, after, px in ev:
            eps = 1e-9 * max(abs(before), abs(after), 1)
            if cur is None:
                if abs(before) <= eps and abs(after) > eps:          # sıfırdan açtı
                    cur = {"coin": c, "side": 1 if after > 0 else -1, "pts": [(t, after, px)]}
                elif before * after < 0:                             # ters çevirdi → yeni dönem
                    cur = {"coin": c, "side": 1 if after > 0 else -1, "pts": [(t, after, px)]}
                continue
            if after * cur["side"] <= eps:                           # kapattı ya da ters çevirdi
                cur["pts"].append((t, 0.0, px)); cur["closed"] = True
                out.append(cur)
                cur = None
                if abs(after) > eps:
                    cur = {"coin": c, "side": 1 if after > 0 else -1, "pts": [(t, after, px)]}
            else:
                cur["pts"].append((t, after, px))
        if cur:
            cur["closed"] = False
            out.append(cur)
    return out


def candles(coin, start, end):
    try:
        cs = post({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1h", "startTime": start, "endTime": end}})
        return [(int(x["t"]), float(x["h"]), float(x["l"]), float(x["c"])) for x in cs]
    except Exception:
        return []


def sim_trade(ep, k_entry, cs, lev, last_px, mfrac=0.14):
    """Bir dönemi bizim kurallarla oynat. Getiri marjine göre (oran) ve kapanış zamanı döner."""
    s = ep["side"]
    t0, sz0, px0 = ep["pts"][k_entry]
    entry = px0 * (1 + SLIP * s)
    notional_frac = mfrac * lev                    # bakiyeye göre pozisyon büyüklüğü
    d = min(0.06 / notional_frac, 0.75 / lev)     # stop mesafesi
    stop = entry * (1 - d * s)
    rem, realized, peak = 1.0, 0.0, abs(sz0)
    pts = ep["pts"][k_entry + 1:]
    t_prev = t0
    for t, sz, px in pts + ([] if ep["closed"] else [(None, None, last_px)]):
        # stop: aradaki saatlik mumlar
        hit = False
        for ct, hi, lo, cl in cs:
            if ct <= t_prev or (t is not None and ct >= t):
                continue
            if (s > 0 and lo <= stop) or (s < 0 and hi >= stop):
                hit = True; break
        if hit:
            r = (stop * (1 - 0.005 * s) / entry - 1) * s
            realized += rem * r
            return realized * lev - 2 * FEE * lev, ct, "stop"
        if t is None:                              # hâlâ açık: son fiyattan değerle
            realized += rem * ((px / entry - 1) * s)
            return realized * lev - 2 * FEE * lev, None, "açık"
        a = abs(sz)
        peak = max(peak, a)
        if a <= 0.25 * peak:
            realized += rem * ((px * (1 - SLIP * s) / entry - 1) * s)
            return realized * lev - 2 * FEE * lev, t, "balina kapattı"
        target = min(1.0, a / peak)
        if target < rem - 1e-9:
            part = rem - target
            realized += part * ((px * (1 - SLIP * s) / entry - 1) * s)
            rem = target
        t_prev = t
    return realized * lev - 2 * FEE * lev, t_prev, "?"


def run_portfolio(trades, start_eq=100.0, max_open=4, mfrac=0.14):
    """Kronolojik: girişte marjin bakiyenin %14'ü, kâr/zarar kapanışta bakiyeye eklenir."""
    evs = sorted(trades, key=lambda x: x["t_in"])
    eq, peak, mdd = start_eq, start_eq, 0.0
    open_ = []          # (t_out, pnl_usd, coin)
    taken = []
    for tr in evs:
        for o in sorted([o for o in open_ if o[0] is not None and o[0] <= tr["t_in"]]):
            eq += o[1]; open_.remove(o)
            peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
        if len(open_) >= max_open or any(o[2] == tr["coin"] for o in open_):
            continue
        margin = eq * mfrac
        pnl = margin * tr["ret"]
        open_.append((tr["t_out"] if tr["t_out"] else 10 ** 15, pnl, tr["coin"]))
        taken.append(dict(tr, pnl=pnl))
    for o in sorted(open_):
        eq += o[1]; peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
    return eq, mdd, taken


def run_groups(trades, max_open, start_eq=100.0, mfrac=0.11):
    """Aynı gruptaki ikinci bacak (onay eklemesi) yeni yer kaplamaz; grup açık değilse yer ister."""
    evs = sorted(trades, key=lambda x: x["t_in"])
    eq, peak, mdd, n = start_eq, start_eq, 0.0, 0
    open_ = []          # [t_out, pnl, coin, grp]
    for tr in evs:
        for o in sorted([o for o in open_ if o[0] <= tr["t_in"]]):
            eq += o[1]; open_.remove(o); peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
        grp_open = any(o[3] == tr["grp"] for o in open_)
        if not grp_open:
            groups = {o[3] for o in open_}
            if len(groups) >= max_open or any(o[2] == tr["coin"] for o in open_):
                continue
        pnl = eq * mfrac * tr["size"] * tr["ret"]
        open_.append([tr["t_out"] or 10 ** 15, pnl, tr["coin"], tr["grp"]]); n += 1
    for o in sorted(open_):
        eq += o[1]; peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
    return eq, mdd, n


def main():
    data = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "data.json"))
    ws = sorted(data["whales"], key=lambda w: -(w.get("puan") or 0))[:20]
    now = int(time.time() * 1000)
    start = now - 30 * DAY
    mids = {k: float(v) for k, v in post({"type": "allMids"}).items() if not k.startswith("@")}
    print(f"{len(ws)} balina, son 30 gün\n")
    all_eps, cache_c = [], {}
    for i, w in enumerate(ws, 1):
        a = w["addr"]
        try:
            fills = all_fills(a, start)
        except Exception as e:
            print("  !", a[:8], e); continue
        hist = acct_history(a)
        eps = episodes(fills, start)
        for e in eps:
            e["addr"], e["rank"], e["puan"] = a, i, w.get("puan")
            e["acct"] = lambda t, h=hist, fb=w.get("av") or 1: val_at(h, t, fb)
        all_eps += eps
        print(f"  {i:2}. {(w.get('name') or a[:10]):12} puan {w.get('puan')}  işlem kaydı {len(fills):5}  açılan pozisyon {len(eps)}")
        time.sleep(1)

    coins = sorted({e["coin"] for e in all_eps})
    for c in coins:
        cache_c[c] = candles(c, start - DAY, now)
        time.sleep(0.4)

    results = {}
    for thr in (0.0, 0.05, 0.10, 0.25):
        for lev in (3, 5):
            trades = []
            for e in all_eps:
                k = None
                for j, (t, sz, px) in enumerate(e["pts"]):
                    if t < start:
                        continue
                    if abs(sz) * px >= thr * e["acct"](t):
                        k = j; break
                if k is None or e["coin"] not in mids:
                    continue
                ret, t_out, why = sim_trade(e, k, cache_c.get(e["coin"], []), lev, mids[e["coin"]])
                trades.append({"t_in": e["pts"][k][0], "t_out": t_out, "coin": e["coin"], "addr": e["addr"],
                               "rank": e["rank"], "ret": ret, "why": why, "side": e["side"]})
            eq, mdd, taken = run_portfolio(trades)
            results[(thr, lev)] = (eq, mdd, trades, taken)

    print("\n---- en fazla açık işlem karşılaştırması (balina açar açmaz, 3x) ----")
    lim = {}
    for mo, mf in ((4, 0.14), (6, 0.11), (8, 0.09), (10, 0.08)):
        trs = []
        for e in all_eps:
            if e["coin"] not in mids:
                continue
            ret, t_out, why = sim_trade(e, 0, cache_c.get(e["coin"], []), 3, mids[e["coin"]], mf)
            trs.append({"t_in": e["pts"][0][0], "t_out": t_out, "coin": e["coin"], "addr": e["addr"],
                        "rank": e["rank"], "ret": ret, "why": why, "side": e["side"]})
        eq, mdd, taken = run_portfolio(trs, max_open=mo, mfrac=mf)
        lim[mo] = (round(eq, 2), round(mdd, 3), len(taken))
        print(f"  en fazla {mo:2} işlem, işlem başı marjin %{mf*100:.0f}: yapılan {len(taken):4}  son {eq:7.2f}$  en büyük düşüş %{mdd*100:.0f}")
        if mo == 4:
            base_trs = trs
    by0 = collections.defaultdict(list)
    for t in base_trs:
        by0[t["addr"]].append(t["ret"])
    karne = {a: {"n": len(v), "ret": round(sum(v), 4)} for a, v in by0.items()}
    print("\n---- balina balina (balina açar açmaz, 3x) ----")
    for a, v in sorted(karne.items(), key=lambda x: -x[1]["ret"]):
        print(f"  {a[:10]}  işlem {v['n']:3}  toplam marjin getirisi %{v['ret']*100:+7.1f}")
    json.dump(karne, open("vip_karne_baslangic.json", "w"), indent=1)

    # ---- ONAY TESTİ: ikinci bir VIP balina aynı coine aynı yönde kısa sürede girerse
    print("\n---- onay karşılaştırması (3x, işlem başı tam marjin %11) ----")
    starts = sorted([e for e in all_eps if e["coin"] in mids], key=lambda e: e["pts"][0][0])
    def leg(e, size, grp):
        ret, t_out, why = sim_trade(e, 0, cache_c.get(e["coin"], []), 3, mids[e["coin"]], 0.11 * size)
        return {"t_in": e["pts"][0][0], "t_out": t_out, "coin": e["coin"], "ret": ret, "size": size, "grp": grp}
    for W in (2, 6, 12):
        conf = {}                     # ilk dönemin id'si -> onaylayan dönem
        for i, e in enumerate(starts):
            t1 = e["pts"][0][0]
            for e2 in starts[i + 1:]:
                if e2["pts"][0][0] > t1 + W * H:
                    break
                if e2["coin"] == e["coin"] and e2["side"] == e["side"] and e2["addr"] != e["addr"]:
                    conf[id(e)] = e2; break
        for mo in (4, 6):
            variants = {
                "tek balina (şimdiki)": [leg(e, 1.0, id(e)) for e in starts],
                "sadece onaylı": [leg(e2, 1.0, id(e)) for e in starts if (e2 := conf.get(id(e)))],
                "önce yarım, onayda tam": [leg(e, 0.5, id(e)) for e in starts] +
                                         [leg(e2, 0.5, id(e)) for e in starts if (e2 := conf.get(id(e)))],
            }
            for name, trs in variants.items():
                eq, mdd, n = run_groups(trs, mo)
                print(f"  pencere {W:2} saat, en fazla {mo} işlem | {name:24} | işlem {n:4}  son {eq:7.2f}$  en büyük düşüş %{mdd*100:.0f}")
        print(f"  ({W} saatlik pencerede onaylanan ilk giriş: {len(conf)} / {len(starts)})")

    print("\n================ SONUÇLAR (100$ ile başlasaydık) ================")
    print("ciddiyet = balinanın pozisyonu hesabının en az yüzde kaçı olunca kopyalanır")
    for (thr, lev), (eq, mdd, trades, taken) in results.items():
        w_ = [t for t in taken if t["pnl"] > 0]
        stops = sum(1 for t in taken if t["why"] == "stop")
        print(f"ciddiyet %{thr*100:>4.0f}  {lev}x | aday {len(trades):4}  yapılan {len(taken):4}  kazanan %{100*len(w_)/max(len(taken),1):.0f}"
              f"  stop {stops:3} | son bakiye {eq:7.2f}$  ({eq-100:+.2f}$)  en büyük düşüş %{mdd*100:.0f}")

    thr, lev = 0.10, 3
    eq, mdd, trades, taken = results[(thr, lev)]
    print(f"\n---- balina balina (ciddiyet %10, 3x, işlem başına marjine göre getiri) ----")
    by = collections.defaultdict(list)
    for t in trades:
        by[(t["rank"], t["addr"])].append(t)
    rows = []
    for (rk, ad), ts in sorted(by.items()):
        n = len(ts); wins = sum(1 for t in ts if t["ret"] > 0)
        tot = sum(t["ret"] for t in ts)
        avg = tot / n
        rows.append({"rank": rk, "addr": ad, "n": n, "win": wins / n, "avg": avg, "sum": tot,
                     "stops": sum(1 for t in ts if t["why"] == "stop")})
        print(f"  {rk:2}. {ad[:10]}  işlem {n:3}  kazanan %{100*wins/n:3.0f}  ort %{avg*100:+6.1f}  toplam %{tot*100:+7.1f}  stop {rows[-1]['stops']}")
    print("\nUYARI: seçim yanlılığı var; kâr kademeleri, iz süren stop ve fonlama hesaba katılmadı.")
    json.dump({"ozet": {f"{int(k[0]*100)}_{k[1]}x": {"son": round(v[0], 2), "dd": round(v[1], 3), "aday": len(v[2]),
                                                         "yapilan": len(v[3])} for k, v in results.items()},
               "balina": rows}, open("vip_sonuc.json", "w"), indent=1)


if __name__ == "__main__":
    main()
