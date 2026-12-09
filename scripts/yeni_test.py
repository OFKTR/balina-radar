#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YENİ KURALLARIN 6 AYLIK TESTİ (100$, botun ayarlarıyla)
- hacme göre ilk 100 coin (bugünkü sıralama), takip edilen bütün balinalar
- ilk 20 coin: 2 saat içinde en az 2 farklı balina, her biri 1M$+ aynı yöne → ikinci girişte gir (ikinci balinayı takip et)
- 21-100: tek balina 100K$+ → gir
- karne: balinanın SON 30 GÜNDE kapanmış kopyaları toplamda eksiyse kopyalanmaz (o anda bilinen bilgiyle, ileriye bakmadan)
- güvenilirlik: balina puanı 25 + karne 30 + inanç (pozisyon/hesap) 20 + sayı 10 + fiyat 15; 45 altı girilmez, puana göre %60-100 büyüklük
- 3x, işlem başı marjin bakiyenin %15 x 0.73 x (0.6..1), en fazla 6 işlem, aynı yönde en fazla 4
- 2 dk'dan kısa pozisyonlar görülmez, fiyat %0.2 kötü, komisyon, saatlik mumlarla stop (işlem başı en fazla %6)"""
import json, sys, time, collections
sys.path.insert(0, "scripts")
import vip_test as V
import vip_6ay as S

V.SLIP = 0.002
DAY, H = V.DAY, V.H
MAXO, SAME, BASE_MF = 6, 4, 0.15 * 0.73


def main():
    data = json.load(open(sys.argv[1]))
    rank = data["coin_rank"]
    ws = data["whales"]
    puan = {w["addr"]: w.get("puan") or 50 for w in ws}
    now = int(time.time() * 1000); start = now - 182 * DAY
    mids = {k: float(v) for k, v in V.post({"type": "allMids"}).items() if not k.startswith("@")}
    evs, acct = [], {}
    for w in ws:
        a = w["addr"]
        try:
            f = S.fills_back(a, start)
        except Exception as ex:
            print("!", a[:8], ex); continue
        acct[a] = V.acct_history(a)
        for e in V.episodes(f, start):
            c = e["coin"]; r = rank.get(c)
            if not r or c not in mids:
                continue
            thr = 1_000_000 if r <= 20 else 100_000
            k = next((j for j, (t, sz, px) in enumerate(e["pts"]) if abs(sz) * px >= thr), None)
            if k is None:
                continue
            tk = e["pts"][k][0]
            tend = e["pts"][-1][0] if e.get("closed") else now
            if tend - tk < 2 * 60_000:
                continue
            e.update(addr=a, k=k, t=tk, usd=abs(e["pts"][k][1]) * e["pts"][k][2], crank=r)
            evs.append(e)
        time.sleep(0.8)
    evs.sort(key=lambda e: e["t"])
    print(f"{len(ws)} balina, {len(evs)} eşiği geçen yeni pozisyon (ilk 20: {sum(1 for e in evs if e['crank']<=20)})")
    cs = {}
    for c in sorted({e["coin"] for e in evs}):
        cs[c] = S.candles_long(c, start - DAY, now); time.sleep(0.25)

    # her balina dönemi için tek başına kopya sonucu (karne için)
    for e in evs:
        ret, t_out, why = V.sim_trade(e, e["k"], cs.get(e["coin"], []), 3, mids[e["coin"]], BASE_MF)
        e["solo"], e["solo_out"], e["solo_why"] = ret, (t_out or now), why

    def karne(a, t):
        rs = [x["solo"] for x in evs if x["addr"] == a and x["solo_out"] < t and x["solo_out"] >= t - 30 * DAY]
        return len(rs), sum(rs), (sum(1 for r in rs if r > 0) / len(rs) if rs else 0)

    def guven(use, t):
        q = sum(min(1, max(0, (puan.get(e["addr"], 50) - 45) / 45)) for e in use) / len(use)
        ks = []
        for e in use:
            n, r, wr = karne(e["addr"], t)
            ks.append(0.3 if not n else min(1, max(0, r)) * 0.8 + (0.2 if wr >= 0.5 else 0))
        conv = []
        for e in use:
            av = V.val_at(acct.get(e["addr"], []), t, 0)
            conv.append(min(1, max(0, (e["usd"] / av - 0.03) / 0.3)) if av else 0.3)
        nn = 1.0 if len(use) >= 2 else 0.4
        return round(q * 25 + sum(ks) / len(ks) * 30 + sum(conv) / len(conv) * 20 + nn * 10 + 15)

    # adayları oluştur
    def cands(use_karne=True, tiers=(1, 2), guven_min=45):
        out = []
        for i, e in enumerate(evs):
            tier = 1 if e["crank"] <= 20 else 2
            if tier not in tiers:
                continue
            if tier == 1:
                prev = [x for x in evs[:i] if x["coin"] == e["coin"] and x["side"] == e["side"]
                        and x["addr"] != e["addr"] and e["t"] - x["t"] <= 2 * H]
                if not prev:
                    continue
                use = [prev[-1], e]
            else:
                use = [e]
            if use_karne and any((lambda n, r, w: n > 0 and r < 0)(*karne(x["addr"], e["t"])) for x in use):
                continue
            g = guven(use, e["t"])
            if g < guven_min:
                continue
            boy = 0.6 + 0.4 * min(1, max(0, (g - 45) / 45))
            mf = BASE_MF * boy
            ret, t_out, why = V.sim_trade(e, e["k"], cs.get(e["coin"], []), 3, mids[e["coin"]], mf)
            out.append({"t": e["t"] + 120_000, "t_out": t_out or now, "coin": e["coin"], "side": e["side"],
                        "ret": ret, "mf": mf, "tier": tier, "why": why, "g": g})
        return out

    def run(trs):
        eq, peak, mdd = 100.0, 100.0, 0.0
        open_, taken, monthly = [], [], collections.OrderedDict()
        def close_until(t):
            nonlocal eq, peak, mdd
            for o in sorted([o for o in open_ if o[0] <= t]):
                eq += o[1]; open_.remove(o); peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
                monthly[time.strftime("%Y-%m", time.gmtime(o[0] / 1000))] = eq
        halted = False
        for tr in sorted(trs, key=lambda x: x["t"]):
            close_until(tr["t"])
            if eq < peak * 0.6:
                halted = True; break                          # botun %40 düşüş koruması
            if len(open_) >= MAXO or any(o[2] == tr["coin"] for o in open_):
                continue
            if sum(1 for o in open_ if o[3] == tr["side"]) >= SAME:
                continue
            pnl = eq * tr["mf"] * tr["ret"]
            open_.append((tr["t_out"], pnl, tr["coin"], tr["side"])); taken.append(dict(tr, pnl=pnl))
        close_until(10 ** 16)
        return eq, mdd, taken, monthly, halted

    def show(name, trs):
        eq, mdd, tk, mon, halted = run(trs)
        w = sum(1 for t in tk if t["pnl"] > 0)
        print(f"\n== {name}: 100$ → {eq:.2f}$  işlem {len(tk)} (günde {len(tk)/182:.1f})  kazanan %{100*w/max(len(tk),1):.0f}"
              f"  en büyük düşüş %{mdd*100:.0f}  stop {sum(1 for t in tk if t['why']=='stop')}"
              + ("  ** %40 korumasına takıldı, bot durdu **" if halted else ""))
        prev = 100.0
        for m, v in mon.items():
            print(f"     {m}: {v:7.2f}$ ({(v/prev-1)*100:+6.1f}%)"); prev = v
        last30 = [t for t in tk if t["t"] >= now - 30 * DAY]
        print(f"     son 30 gün işlem {len(last30)}, önceki 5 ay işlem {len(tk)-len(last30)}")
        return tk

    tk = show("YENİ KURALLAR (karne + güven, hepsi)", cands())
    show("karnesiz", cands(use_karne=False))
    show("sadece ilk 20 coin, 2 balina x 1M$", cands(tiers=(1,)))
    show("sadece 21-100 coin, tek balina 100K$", cands(tiers=(2,)))
    show("güven sınırı 60", cands(guven_min=60))
    # güven puanı gerçekten ayırt ediyor mu
    print("\ngüven puanı dilimleri (hepsi, karneli):")
    allc = cands(guven_min=0)
    for lo, hi in ((0, 45), (45, 55), (55, 65), (65, 101)):
        xs = [t["ret"] for t in allc if lo <= t["g"] < hi]
        if xs:
            print(f"   güven {lo}-{hi}: işlem {len(xs):4}  kazanan %{100*sum(1 for x in xs if x>0)/len(xs):.0f}  ort marjin getirisi %{sum(xs)/len(xs)*100:+.1f}")


if __name__ == "__main__":
    main()
