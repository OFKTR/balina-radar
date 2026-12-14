#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""6 AYLIK VIP TESTİ: 100$ ile, botun şu anki ayarlarıyla.
- VIP: puanı en yüksek 20 balina, yeni pozisyon açınca kopyala (2 dk'dan kısa pozisyonları bot göremez → atla)
- 3x, işlem başı marjin bakiyenin %15'i, en fazla 6 işlem, aynı coinde tek işlem
- giriş balinanın fiyatından %0.2 kötü (gecikme + kayma), komisyon her yönde %0.045
- stop: işlem başı bakiyenin en fazla %6'sı, saatlik mumlarla kontrol
- balina azalttıkça azalt, zirvenin %25'ine inince kapat
- KARNE canlı gibi çalışır: başta boş, bir balinanın kopyası 5+ işlemden sonra toplamda zarardaysa artık kopyalanmaz
UYARI: balinalar bugünkü puanlarıyla seçildi (seçim yanlılığı). Hyperliquid hesap başına son 10.000 işlemi verir;
çok işlem yapan balinaların eski ayları eksik kalabilir."""
import json, sys, time, collections
sys.path.insert(0, "scripts")
import vip_test as V
from vip_test import post, all_fills, episodes, H, DAY

V.SLIP = 0.002
MF, LEV, MAXO = 0.15, 3, 6


def fills_back(addr, start):
    """Geriye doğru sayfala: API en yeni kayıtları verir, eski tarihe kadar in."""
    out, end = [], int(time.time() * 1000)
    for _ in range(12):
        f = post({"type": "userFillsByTime", "user": addr, "startTime": start, "endTime": end, "aggregateByTime": True})
        if not f:
            break
        f.sort(key=lambda x: x["time"])
        out = f + out
        if len(f) < 2000:
            break
        end = f[0]["time"] - 1
        time.sleep(1.2)
    seen, res = set(), []
    for x in out:
        k = (x["time"], x["coin"], x.get("tid"), x["sz"], x["px"])
        if k not in seen:
            seen.add(k); res.append(x)
    return sorted(res, key=lambda x: x["time"])


def candles_long(coin, start, end, hacim=False):
    out, t = [], start
    while t < end:
        try:
            cs = post({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1h", "startTime": t, "endTime": end}})
        except Exception:
            break
        if not cs:
            break
        out += [(int(x["t"]), float(x["h"]), float(x["l"]), float(x["c"])) + ((float(x.get("v") or 0),) if hacim else ()) for x in cs]
        t = int(cs[-1]["t"]) + 1
        if len(cs) < 4000:
            break
    return sorted(set(out))


def main():
    data = json.load(open(sys.argv[1]))
    ws = sorted(data["whales"], key=lambda w: -(w.get("puan") or 0))[:20]
    now = int(time.time() * 1000); start = now - 182 * DAY
    mids = {k: float(v) for k, v in post({"type": "allMids"}).items() if not k.startswith("@")}
    eps = []
    print("balina | geçmişin başladığı tarih | yeni pozisyon")
    for i, w in enumerate(ws, 1):
        try:
            f = fills_back(w["addr"], start)
        except Exception as ex:
            print("!", w["addr"][:8], ex); continue
        e_ = [e for e in episodes(f, start) if e["coin"] in mids]
        for e in e_:
            e["rank"], e["addr"] = i, w["addr"]
        eps += e_
        first = time.strftime("%Y-%m-%d", time.gmtime(f[0]["time"] / 1000)) if f else "-"
        print(f"  #{i:2} {w['addr'][:10]}  {first}  {len(e_)}")
        time.sleep(1)
    cs = {}
    for c in sorted({e["coin"] for e in eps}):
        cs[c] = candles_long(c, start - DAY, now); time.sleep(0.3)

    trs = []
    for e in eps:
        t0 = e["pts"][0][0]
        tend = e["pts"][-1][0] if e.get("closed") else now
        if tend - t0 < 2 * 60_000:
            continue                                   # bot görmez
        ret, t_out, why = V.sim_trade(e, 0, cs.get(e["coin"], []), LEV, mids[e["coin"]], MF)
        trs.append({"t_in": t0 + 2 * 60_000, "t_out": t_out or now, "coin": e["coin"], "addr": e["addr"],
                    "ret": ret, "why": why})
    trs.sort(key=lambda x: x["t_in"])

    def run(use_karne):
        eq, peak, mdd = 100.0, 100.0, 0.0
        open_, karne, taken = [], collections.defaultdict(lambda: [0, 0.0]), []
        monthly = collections.OrderedDict()
        def close_until(t):
            nonlocal eq, peak, mdd
            for o in sorted([o for o in open_ if o[0] <= t]):
                eq += o[1]; open_.remove(o)
                k = karne[o[3]]; k[0] += 1; k[1] += o[4]
                peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
                monthly[time.strftime("%Y-%m", time.gmtime(o[0] / 1000))] = eq
        for tr in trs:
            close_until(tr["t_in"])
            k = karne[tr["addr"]]
            if use_karne and k[0] >= 5 and k[1] < 0:
                continue
            if len(open_) >= MAXO or any(o[2] == tr["coin"] for o in open_):
                continue
            pnl = eq * MF * tr["ret"]
            open_.append((tr["t_out"], pnl, tr["coin"], tr["addr"], tr["ret"]))
            taken.append(dict(tr, pnl=pnl))
        close_until(10 ** 15)
        return eq, mdd, taken, monthly
    for use in (True, False):
        eq, mdd, taken, monthly = run(use)
        w = sum(1 for t in taken if t["pnl"] > 0)
        print(f"\n===== {'KARNE AÇIK (botun şu anki hâli)' if use else 'karnesiz'} =====")
        print(f"100$ → {eq:.2f}$   işlem {len(taken)} (günde {len(taken)/182:.1f})   kazanan %{100*w/max(len(taken),1):.0f}"
              f"   en büyük düşüş %{mdd*100:.0f}   stop {sum(1 for t in taken if t['why']=='stop')}")
        prev = 100.0
        for m, v in monthly.items():
            print(f"   {m}: ay sonu {v:7.2f}$  ({(v/prev-1)*100:+.1f}%)")
            prev = v


if __name__ == "__main__":
    main()
