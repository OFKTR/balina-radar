#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VIP işlemleri + Binance verisi: balinanın yönü Binance'teki "yeni para" akışıyla aynıysa daha mı iyi?
oi_fiyat = (açık pozisyonun 24s değişimi) x (fiyat yönü). Yüksek = yeni para fiyatı yukarı itiyor."""
import json, sys, time, math, statistics, collections
sys.path.insert(0, "scripts")
import vip_test as V
import vip_6ay as S
import ag_analiz as A

V.SLIP = 0.002


def main():
    data = json.load(open(sys.argv[1]))
    ws = sorted(data["whales"], key=lambda w: -(w.get("puan") or 0))[:20]
    now = int(time.time() * 1000); start = now - 182 * V.DAY
    mids = {k: float(v) for k, v in V.post({"type": "allMids"}).items() if not k.startswith("@")}
    eps = []
    for i, w in enumerate(ws, 1):
        try:
            f = S.fills_back(w["addr"], start)
        except Exception:
            continue
        for e in V.episodes(f, start):
            if e["coin"] in mids:
                e["addr"] = w["addr"]; eps.append(e)
        time.sleep(1)
    coins = sorted({e["coin"] for e in eps})
    sig = {}
    for c in coins:
        met, px = A.load(c)
        hs = sorted(h for h in px if h in met)
        if len(hs) < 500:
            continue
        P = [px[h] for h in hs]; M = [met[h] for h in hs]
        oif = [None] * 24 + [((M[i][0] / M[i - 24][0] - 1) * (1 if P[i] > P[i - 24] else -1)) if M[i - 24][0] else None
                             for i in range(24, len(M))]
        sig[c] = {h: A.zscore(oif, i) for i, h in enumerate(hs)}
        print(f"{c}: Binance verisi {len(hs)} saat")
    cs = {c: S.candles_long(c, start - V.DAY, now) for c in coins}
    trs = []
    for e in eps:
        t0 = e["pts"][0][0]
        tend = e["pts"][-1][0] if e.get("closed") else now
        if tend - t0 < 2 * 60_000 or e["coin"] not in sig:
            continue
        z = sig[e["coin"]].get(t0 // 1000 // 3600 * 3600 - 3600)
        if z is None:
            continue
        ret, t_out, why = V.sim_trade(e, 0, cs.get(e["coin"], []), 3, mids[e["coin"]], 0.15)
        trs.append({"t_in": t0 + 120_000, "t_out": t_out or now, "coin": e["coin"], "addr": e["addr"], "ret": ret,
                    "al": z * e["side"]})
    print(f"\nBinance verisi olan VIP işlemi: {len(trs)}")
    for name, cond in (("Binance akışı AYNI yönde (al > +0.5)", lambda t: t["al"] > 0.5),
                       ("nötr (-0.5..+0.5)", lambda t: -0.5 <= t["al"] <= 0.5),
                       ("Binance akışı TERS yönde (al < -0.5)", lambda t: t["al"] < -0.5),
                       ("aynı ya da nötr (al >= -0.5)", lambda t: t["al"] >= -0.5),
                       ("hepsi", lambda t: True)):
        xs = [t for t in trs if cond(t)]
        if not xs:
            continue
        r = [t["ret"] for t in xs]
        half = sorted(trs, key=lambda t: t["t_in"])[len(trs) // 2]["t_in"]
        r1 = [t["ret"] for t in xs if t["t_in"] < half]; r2 = [t["ret"] for t in xs if t["t_in"] >= half]
        m = lambda a: statistics.fmean(a) * 100 if a else float("nan")
        print(f"  {name:38} işlem {len(xs):3} | kazanan %{100*sum(1 for x in r if x>0)/len(r):3.0f} | ort %{m(r):+6.1f} "
              f"| ilk yarı %{m(r1):+6.1f} ({len(r1)}) | ikinci yarı %{m(r2):+6.1f} ({len(r2)})")
    print("(ort = işlem başına marjine göre getiri, 3x)")


if __name__ == "__main__":
    main()
