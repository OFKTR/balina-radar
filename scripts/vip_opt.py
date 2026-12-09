#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VIP ayar taraması: kaç balina, kaç kaldıraç, karne filtresi. 30 gün ikiye bölünür (ilk 15 / son 15 gün)
ki sadece bir döneme uyan (şans eseri) ayar seçilmesin."""
import json, sys, time, collections
sys.path.insert(0, "scripts")
from vip_test import post, all_fills, acct_history, val_at, episodes, candles, sim_trade, run_groups, H, DAY


def main():
    data = json.load(open(sys.argv[1]))
    ws = sorted(data["whales"], key=lambda w: -(w.get("puan") or 0))
    now = int(time.time() * 1000); start = now - 30 * DAY; mid = now - 15 * DAY
    mids = {k: float(v) for k, v in post({"type": "allMids"}).items() if not k.startswith("@")}
    eps = []
    for i, w in enumerate(ws, 1):
        try:
            f = all_fills(w["addr"], start)
        except Exception as e:
            print("!", e); continue
        for e in episodes(f, start):
            if e["coin"] in mids:
                e["rank"], e["addr"] = i, w["addr"]; eps.append(e)
        time.sleep(1)
    print(f"{len(ws)} balina, {len(eps)} yeni pozisyon")
    cs = {}
    for c in sorted({e["coin"] for e in eps}):
        cs[c] = candles(c, start - DAY, now); time.sleep(0.4)
    eps.sort(key=lambda e: e["pts"][0][0])

    def trades(N, lev, mf, half=None):
        out = []
        for e in eps:
            if e["rank"] > N:
                continue
            t = e["pts"][0][0]
            if half == 1 and t >= mid: continue
            if half == 2 and t < mid: continue
            ret, t_out, why = sim_trade(e, 0, cs.get(e["coin"], []), lev, mids[e["coin"]], mf)
            out.append({"t_in": t, "t_out": t_out, "coin": e["coin"], "ret": ret, "size": 1.0, "grp": id(e),
                        "addr": e["addr"], "why": why})
        return out

    print("\nbalina sayısı | kaldıraç | marjin | işlem/gün | 30 gün sonu | düşüş || ilk 15 gün | son 15 gün")
    rows = []
    for N in (10, 15, 20, 26):
        for lev in (3, 4, 5):
            for mf in (0.11,):
                trs = trades(N, lev, mf)
                eq, mdd, n = run_groups(trs, 6, mfrac=mf)
                e1, d1, _ = run_groups(trades(N, lev, mf, 1), 6, mfrac=mf)
                e2, d2, _ = run_groups(trades(N, lev, mf, 2), 6, mfrac=mf)
                rows.append((N, lev, eq, mdd, n, e1, e2))
                print(f"  {N:3}          | {lev}x       | %{mf*100:.0f}   | {n/30:5.1f}     | {eq:7.2f}$ | %{mdd*100:4.0f} || {e1:7.2f}$ ({d1*100:.0f}%) | {e2:7.2f}$ ({d2*100:.0f}%)")

    # karne testi: ilk 15 günde kopyası zarar eden balinayı son 15 günde kopyalama (gerçekçi, ileriye dönük)
    print("\nkarne testi (ilk 15 güne göre seç, son 15 günde uygula), 20 balina 3x:")
    first = trades(26, 3, 0.11, 1)
    by = collections.defaultdict(lambda: [0, 0.0])
    for t in first:
        by[t["addr"]][0] += 1; by[t["addr"]][1] += t["ret"]
    for minn in (3, 5):
        bad = {a for a, (n, r) in by.items() if n >= minn and r < 0}
        sec = [t for t in trades(20, 3, 0.11, 2) if t["addr"] not in bad]
        allsec = trades(20, 3, 0.11, 2)
        e_f, d_f, n_f = run_groups(sec, 6)
        e_a, d_a, n_a = run_groups(allsec, 6)
        print(f"  en az {minn} işlem: engellenen {len(bad)} balina | karnesiz {e_a:.2f}$ (%{d_a*100:.0f}, {n_a} işlem)"
              f"  karneli {e_f:.2f}$ (%{d_f*100:.0f}, {n_f} işlem)")
    # çıkışlar: stop sebepleri
    trs = trades(20, 3, 0.11)
    print("\nçıkış sebepleri (20 balina 3x):", collections.Counter(t["why"] for t in trs))
    hold = [((t["t_out"] or now) - t["t_in"]) / H for t in trs]
    hold.sort(); print(f"tutma süresi medyan {hold[len(hold)//2]:.1f} saat")


if __name__ == "__main__":
    main()
