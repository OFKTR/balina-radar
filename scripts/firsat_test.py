#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Göze çarpan 4 hesabı 6 ay botun kurallarıyla (5x, eşikler, 2 dk gecikme, stop) kopyalasaydık."""
import json, sys, time, collections
sys.path.insert(0, "scripts")
import vip_test as V
import vip_6ay as S
import guncelle as G

V.SLIP = 0.002
PRE = ["0x880ac484", "0x039bb804", "0xa8dacc6b", "0xb71ae0e3"]
data = json.load(open("data.json"))
rank, srank = data.get("coin_rank") or {}, data.get("stock_rank") or {}
lb = G.get_json(G.LEADERBOARD_URL)
rows = lb.get("leaderboardRows", lb)
addrs = {}
for r in rows:
    a = r["ethAddress"].lower()
    for p in PRE:
        if a.startswith(p):
            addrs[p] = (a, r.get("displayName") or "")
now = int(time.time() * 1000); start = now - 182 * V.DAY
mids = {k: float(v) for k, v in V.post({"type": "allMids"}).items() if not k.startswith("@")}
V.ALLOW_DEX.add("xyz"); mids.update({k: float(v) for k, v in V.post({"type": "allMids", "dex": "xyz"}).items()})
cs = {}
allt = []
for p in PRE:
    if p not in addrs:
        print(p, "liderlik tablosunda bulunamadı"); continue
    a, nm = addrs[p]
    f = S.fills_back(a, start)
    first = time.strftime("%Y-%m-%d", time.gmtime(f[0]["time"] / 1000)) if f else "-"
    trs = []
    for e in V.episodes(f, start):
        c = e["coin"]; r_ = rank.get(c); s_ = srank.get(c)
        if (not r_ and not s_) or c not in mids:
            continue
        thr = 250_000 if s_ else 1_000_000 if r_ <= 20 else 100_000
        if r_ and r_ <= 20:
            continue                       # ilk 20 coinde tek balina kopyalanmaz (2 balina kuralı)
        k = next((j for j, (t, sz, px) in enumerate(e["pts"]) if abs(sz) * px >= thr), None)
        if k is None:
            continue
        tend = e["pts"][-1][0] if e.get("closed") else now
        if tend - e["pts"][k][0] < 120_000:
            continue
        if c not in cs:
            cs[c] = S.candles_long(c, start - V.DAY, now); time.sleep(0.3)
        ret, t_out, why = V.sim_trade(e, k, cs[c], 5, mids[c], 0.15 * 0.73)
        trs.append({"t": e["pts"][k][0] + 120_000, "out": t_out or now, "coin": c, "ret": ret, "why": why, "who": p})
    allt += trs
    eq = 100.0
    for t in sorted(trs, key=lambda x: x["t"]):
        eq += eq * 0.15 * 0.73 * t["ret"]
    mon = collections.OrderedDict()
    for t in sorted(trs, key=lambda x: x["out"]):
        m = time.strftime("%Y-%m", time.gmtime(t["out"] / 1000)); mon[m] = mon.get(m, 0) + t["ret"]
    print(f"\n== {p} {nm}: verisi {first}'den başlıyor, {len(f)} işlem kaydı")
    print(f"   kopyalanacak işlem {len(trs)}, kazanan {sum(1 for t in trs if t['ret']>0)}, stop {sum(1 for t in trs if t['why']=='stop')}, "
          f"tek başına 100$ → {eq:.2f}$ (sıralı, örtüşme yok sayıldı)")
    print("   ay ay marjin getirisi toplamı:", ", ".join(f"{m}: %{v*100:+.0f}" for m, v in mon.items()))

# hepsi birlikte, botun portföy kurallarıyla (6 işlem, aynı coinde tek)
eq, peak, mdd, open_ = 100.0, 100.0, 0.0, []
n = 0
for tr in sorted(allt, key=lambda x: x["t"]):
    for o in sorted([o for o in open_ if o[0] <= tr["t"]]):
        eq += o[1]; open_.remove(o); peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
    if len(open_) >= 6 or any(o[2] == tr["coin"] for o in open_):
        continue
    open_.append((tr["out"], eq * 0.15 * 0.73 * tr["ret"], tr["coin"])); n += 1
for o in sorted(open_):
    eq += o[1]; peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
print(f"\n== 4'ü birlikte, botun kurallarıyla: 100$ → {eq:.2f}$, işlem {n}, en büyük düşüş %{mdd*100:.0f}")
