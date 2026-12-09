#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GECİKME TESTİ: bot balinanın işlemini ancak 1-2 dakika sonra görür, kapanışını da öyle.
Son 17 gün, 5 dakikalık mumlarla: giriş = balina girişinden 2 dk sonraki mumun kapanışı,
çıkış = balina kapanışından 2 dk sonraki mumun kapanışı. 2 dakikadan kısa süren pozisyonlar hiç görülmez."""
import json, sys, time, collections
sys.path.insert(0, "scripts")
from vip_test import post, all_fills, episodes, run_groups, H, DAY

FEE = 0.00045
LAG = 2 * 60_000


def c5(coin, start, end):
    out = []
    t = start
    while t < end:
        try:
            cs = post({"type": "candleSnapshot", "req": {"coin": coin, "interval": "5m", "startTime": t, "endTime": end}})
        except Exception:
            break
        if not cs:
            break
        out += [(int(x["t"]), float(x["o"]), float(x["h"]), float(x["l"]), float(x["c"])) for x in cs]
        t = int(cs[-1]["t"]) + 1
        if len(cs) < 4000:
            break
        time.sleep(0.5)
    return sorted(set(out))


def px_at(cs, t):
    """t anını içeren 5 dakikalık mumun kapanışı (gecikmeli fiyatın kaba tahmini)."""
    lo, hi = 0, len(cs) - 1
    best = None
    while lo <= hi:
        m = (lo + hi) // 2
        if cs[m][0] <= t:
            best = m; lo = m + 1
        else:
            hi = m - 1
    return (cs[best][4], best) if best is not None else (None, None)


def sim(e, cs, lev, mf, lag=LAG):
    s = e["side"]
    t0 = e["pts"][0][0]
    tend = e["pts"][-1][0] if e.get("closed") else None
    if tend is not None and tend - t0 < lag:
        return None                                       # bot bunu hiç görmez
    entry, k = px_at(cs, t0 + lag)
    if not entry:
        return None
    d = min(0.06 / (mf * lev), 0.75 / lev)
    stop = entry * (1 - d * s)
    rem, realized, peak = 1.0, 0.0, abs(e["pts"][0][1])
    for t, sz, wpx in e["pts"][1:] + ([] if e.get("closed") else [(None, None, None)]):
        tt = (t + lag) if t else 10 ** 15
        # stop kontrolü 5 dk mumlarla
        while k is not None and k + 1 < len(cs) and cs[k + 1][0] <= tt:
            k += 1
            _, o, h, l, c = cs[k]
            if (s > 0 and l <= stop) or (s < 0 and h >= stop):
                realized += rem * ((stop * (1 - 0.003 * s) / entry - 1) * s)
                return realized * lev - 2 * FEE * lev, cs[k][0], "stop", t0
        if t is None:
            last = cs[-1][4]
            realized += rem * ((last / entry - 1) * s)
            return realized * lev - 2 * FEE * lev, None, "açık", t0
        px, _ = px_at(cs, tt)
        a = abs(sz)
        peak = max(peak, a)
        if a <= 0.25 * peak:
            realized += rem * ((px / entry - 1) * s)
            return realized * lev - 2 * FEE * lev, tt, "balina kapattı", t0
        target = min(1.0, a / peak)
        if target < rem - 1e-9:
            realized += (rem - target) * ((px / entry - 1) * s)
            rem = target
    return realized * lev - 2 * FEE * lev, tt, "?", t0


def main():
    data = json.load(open(sys.argv[1]))
    ws = sorted(data["whales"], key=lambda w: -(w.get("puan") or 0))
    now = int(time.time() * 1000); start = now - 17 * DAY
    eps = []
    for i, w in enumerate(ws, 1):
        try:
            f = all_fills(w["addr"], start)
        except Exception as ex:
            print("!", ex); continue
        for e in episodes(f, start):
            e["rank"], e["addr"] = i, w["addr"]; eps.append(e)
        time.sleep(1)
    cs = {}
    for c in sorted({e["coin"] for e in eps}):
        cs[c] = c5(c, start - DAY, now); time.sleep(0.4)
    print(f"{len(ws)} balina, son 17 gün, {len(eps)} yeni pozisyon")
    dur = [((e["pts"][-1][0] if e.get("closed") else now) - e["pts"][0][0]) / 60_000 for e in eps]
    print("pozisyon süreleri (dk):", {f"<{x}": sum(1 for d in dur if d < x) for x in (2, 10, 30, 120, 720)}, "toplam", len(dur))

    for lag_min in (0, 2, 5):
        for N in (20, 26):
            for lev in (3, 5):
                for minhold in (0, 30, 120):
                    trs = []
                    for e in eps:
                        if e["rank"] > N or not cs.get(e["coin"]):
                            continue
                        r = sim(e, cs[e["coin"]], lev, 0.11, lag_min * 60_000 if lag_min else 1)
                        if not r:
                            continue
                        ret, t_out, why, t_in = r
                        trs.append({"t_in": t_in + lag_min * 60_000, "t_out": t_out, "coin": e["coin"], "ret": ret,
                                    "size": 1.0, "grp": id(e), "addr": e["addr"], "why": why,
                                    "hold": ((t_out or now) - t_in) / 60_000})
                    if minhold:
                        # balinanın bu pozisyonu en az minhold dakika tuttuğunu BİLEMEYİZ; bu satır sadece
                        # "kısa işlemler mi kazandırıyor uzunlar mı" sorusu için
                        trs = [t for t in trs if t["hold"] >= minhold]
                    eq, mdd, n = run_groups(trs, 6)
                    win = sum(1 for t in trs if t["ret"] > 0) / max(len(trs), 1)
                    print(f"gecikme {lag_min} dk | {N} balina | {lev}x | sadece {minhold:3}+ dk tutulanlar | işlem {n:3} "
                          f"kazanan %{win*100:.0f} | 17 gün sonu {eq:7.2f}$ düşüş %{mdd*100:.0f}")


if __name__ == "__main__":
    main()
