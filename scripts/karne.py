#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KOPYA KARNESİ (her gün): takip edilen her balinanın son 30 gündeki işlemlerini botun kurallarıyla kopyalasaydık?
- hacme göre ilk 100 coin ve ilk 50 hisse/emtia; ilk 20 coinde 1M$, diğer coinlerde 100K$, hisselerde 250K$'a ulaştığı an giriş
- 2 dakikadan kısa pozisyonlar sayılmaz (bot göremez), giriş/çıkış %0.2 kötü fiyat, 3x, stop
Çıktı: vip_karne_baslangic.json  {adres: {n, ret, win}}  (ret = işlem başı marjine göre getirilerin toplamı)"""
import json, sys, time
sys.path.insert(0, "scripts")
import vip_test as V

V.SLIP = 0.002


def main():
    data = json.load(open(sys.argv[1]))
    rank = data.get("coin_rank") or {}
    if not rank:
        print("data.json'da coin sıralaması yok, karne yazılmadı"); sys.exit(1)
    now = int(time.time() * 1000); start = now - 60 * V.DAY; start30 = now - 30 * V.DAY
    mids = {k: float(v) for k, v in V.post({"type": "allMids"}).items() if not k.startswith("@")}
    srank = data.get("stock_rank") or {}
    if srank:
        V.ALLOW_DEX.add("xyz")
        mids.update({k: float(v) for k, v in V.post({"type": "allMids", "dex": "xyz"}).items()})
    per, cache_c = {}, {}
    for w in data["whales"]:
        a = w["addr"]
        try:
            f = V.all_fills(a, start)
        except Exception as e:
            print("!", a[:8], e); continue
        res = {"kripto": [], "hisse": []}
        per_coin = {}
        for e in V.episodes(f, start):
            c = e["coin"]
            r = rank.get(c)
            sr = srank.get(c)
            if (not r and not sr) or c not in mids:
                continue
            thr = 250_000 if sr else 1_000_000 if r <= 20 else 100_000
            k = next((j for j, (t, sz, px) in enumerate(e["pts"]) if abs(sz) * px >= thr), None)
            if k is None:
                continue
            tend = e["pts"][-1][0] if e.get("closed") else now
            if tend - e["pts"][k][0] < 2 * 60_000:
                continue
            if c not in cache_c:
                cache_c[c] = V.candles(c, start - V.DAY, now); time.sleep(0.3)
            ret, _, _ = V.sim_trade(e, k, cache_c[c], 5, mids[c], 0.15 * 0.73)
            per_coin.setdefault(c, []).append(ret)                    # coin karnesi: 60 gün
            if e["pts"][k][0] >= start30:
                res["hisse" if sr else "kripto"].append(ret)         # sınıf karnesi: 30 gün
        per[a] = {cl: {"n": len(r), "ret": round(sum(r), 4),
                       "win": round(sum(1 for x in r if x > 0) / len(r), 2) if r else None} for cl, r in res.items()}
        per[a]["coin"] = {c: {"n": len(r), "ret": round(sum(r), 4)} for c, r in per_coin.items()}
        print(f"{a[:10]} puan {w.get('puan')}: kripto {len(res['kripto']):3} işlem %{sum(res['kripto'])*100:+7.1f} | "
              f"hisse {len(res['hisse']):3} işlem %{sum(res['hisse'])*100:+7.1f}")
        time.sleep(0.8)
    json.dump(per, open("vip_karne_baslangic.json", "w"), indent=1)
    for cl in ("kripto", "hisse"):
        print(f"{cl}: artıda {sum(1 for v in per.values() if v[cl]['n'] and v[cl]['ret'] >= 0)}, "
              f"ekside {sum(1 for v in per.values() if v[cl]['ret'] < 0)}, işlemsiz {sum(1 for v in per.values() if not v[cl]['n'])}")


if __name__ == "__main__":
    main()
