#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EŞİK TARAMASI (6 ay, 100$): ilk 20 coin kuralı ve 21-100 coin kuralı için farklı eşikler.
Her ayar: 6 ay sonu, işlem sayısı, kazanan oranı, en büyük düşüş, ilk 5 ay ve son 1 ay ayrı.
Kurallar botla aynı: karne (son 30 gün, ileriye bakmadan), 3x, %15x0.73 marjin, 6 işlem, aynı yönde 4,
2 dk'dan kısa pozisyon görülmez, %0.2 kötü fiyat, komisyon, saatlik mumlarla stop, %40 düşüşte durma."""
import json, sys, time, bisect, collections
sys.path.insert(0, "scripts")
import vip_test as V
import vip_6ay as S

DAY, H = V.DAY, V.H
MF, LEV, FEE, SLIP = 0.15 * 0.73, 3, 0.00045, 0.002


def size_at(e, t):
    v = 0.0
    for tt, sz, px in e["pts"]:
        if tt > t:
            break
        v = abs(sz) * px
    return v


def sim(e, k, cs, ct, last_px, tp=None):
    s = e["side"]
    t0, sz0, px0 = e["pts"][k]
    entry = px0 * (1 + SLIP * s)
    d = min(0.06 / (MF * LEV), 0.75 / LEV)
    stop = entry * (1 - d * s)
    rem, real, peak = 1.0, 0.0, abs(sz0)
    cap, tpx = 1.0, (entry * (1 + tp * s) if tp else None)
    tp_t = t0
    for t, sz, px in e["pts"][k + 1:] + ([] if e.get("closed") else [(None, None, last_px)]):
        i = bisect.bisect_right(ct, tp_t)
        j = bisect.bisect_left(ct, t) if t is not None else len(ct)
        for q in range(i, j):
            _, hi, lo, _c = cs[q]
            if (s > 0 and lo <= stop) or (s < 0 and hi >= stop):
                real += rem * ((stop * (1 - 0.003 * s) / entry - 1) * s)
                return real * LEV - 2 * FEE * LEV, cs[q][0], "stop"
            if tpx and cap == 1.0 and ((s > 0 and hi >= tpx) or (s < 0 and lo <= tpx)):
                real += rem * 0.5 * ((tpx / entry - 1) * s)          # yarısını kâr al
                rem *= 0.5; cap = 0.5
        if t is None:
            real += rem * ((px / entry - 1) * s)
            return real * LEV - 2 * FEE * LEV, None, "açık"
        a = abs(sz); peak = max(peak, a)
        if a <= 0.25 * peak:
            real += rem * ((px * (1 - SLIP * s) / entry - 1) * s)
            return real * LEV - 2 * FEE * LEV, t, "kapattı"
        tg = min(1.0, a / peak) * cap
        if tg < rem - 1e-9:
            real += (rem - tg) * ((px * (1 - SLIP * s) / entry - 1) * s); rem = tg
        tp_t = t
    return real * LEV - 2 * FEE * LEV, tp_t, "?"


def main():
    global LEV
    import os
    data = json.load(open(sys.argv[1]))
    rank = dict(data["coin_rank"])
    HISSE = bool(os.environ.get("HISSE"))
    srank = {}
    if HISSE:
        V.ALLOW_DEX.add("xyz")
        meta, ctxs = V.post({"type": "metaAndAssetCtxs", "dex": "xyz"})
        vol = sorted(((u["name"], float(c.get("dayNtlVlm") or 0)) for u, c in zip(meta["universe"], ctxs)), key=lambda x: -x[1])
        srank = {n: i for i, (n, _) in enumerate(vol[:50], 1)}
    now = int(time.time() * 1000); start = now - 182 * DAY; cut = now - 30 * DAY
    mids = {k: float(v) for k, v in V.post({"type": "allMids"}).items() if not k.startswith("@")}
    if HISSE:
        mids.update({k: float(v) for k, v in V.post({"type": "allMids", "dex": "xyz"}).items()})
    eps = []
    for w in data["whales"]:
        try:
            f = S.fills_back(w["addr"], start)
        except Exception as ex:
            print("!", ex); continue
        for e in V.episodes(f, start):
            if (rank.get(e["coin"]) or srank.get(e["coin"])) and e["coin"] in mids:
                e["addr"], e["crank"] = w["addr"], rank.get(e["coin"]) or (1000 + srank[e["coin"]])
                e["tend"] = e["pts"][-1][0] if e.get("closed") else now
                eps.append(e)
        time.sleep(0.8)
    cs, ct = {}, {}
    for c in sorted({e["coin"] for e in eps}):
        cs[c] = S.candles_long(c, start - DAY, now); ct[c] = [x[0] for x in cs[c]]; time.sleep(0.25)
    print(f"{len(data['whales'])} balina, ilk 100 coinde {len(eps)} pozisyon dönemi")
    cache = {}

    def event(e, thr, tp=None):
        """Pozisyon thr'yi geçtiği an (bot ancak o an görür); 2 dk'dan kısa kalanlar görülmez."""
        key = (id(e), thr, tp)
        if key not in cache:
            k = next((j for j, (t, sz, px) in enumerate(e["pts"]) if abs(sz) * px >= thr), None)
            if k is None or e["tend"] - e["pts"][k][0] < 2 * 60_000:
                cache[key] = None
            else:
                ret, to, why = sim(e, k, cs[e["coin"]], ct[e["coin"]], mids[e["coin"]], tp)
                cache[key] = {"e": e, "k": k, "t": e["pts"][k][0], "ret": ret, "out": to or now, "why": why,
                              "usd": abs(e["pts"][k][1]) * e["pts"][k][2]}
        return cache[key]

    def us_closed(t, mode):
        """ABD borsası kapalı mı (UTC, yaklaşık: 14:30-21:00 açık, hafta içi)."""
        g = time.gmtime(t / 1000); wd, hm = g.tm_wday, g.tm_hour + g.tm_min / 60
        if mode == "haftasonu":            # cuma 20:00 → pazartesi 14:30
            return (wd == 4 and hm >= 20) or wd in (5, 6) or (wd == 0 and hm < 14.5)
        if mode == "kapali":               # borsa kapalı her an
            return wd in (5, 6) or hm < 14.5 or hm >= 21
        return False

    AV = {w["addr"]: (w.get("av") or 0) for w in data["whales"]}

    def build(t1_each, t1_total, t1_win, t2_thr, s_thr=None, s_two=False, crypto=True, s_saat=None, kmin=0,
              tp=None, coin_k=None, conv=False):
        out, solo = [], collections.defaultdict(list)
        evs = []
        for e in eps:
            if e["crank"] > 1000:
                thr = s_thr
            elif not crypto:
                thr = None
            else:
                thr = (t1_each if e["crank"] <= 20 else t2_thr)
            if thr is None:
                continue
            ev = event(e, thr, tp)
            if ev:
                evs.append(ev)
                solo[e["addr"]].append(ev)
        evs.sort(key=lambda x: x["t"])
        def karne_ok(a, t, cls):
            rs = [x["ret"] for x in solo[a] if t - 30 * DAY <= x["out"] < t and (x["e"]["crank"] > 1000) == (cls == "h")]
            if len(rs) < kmin:
                return False                      # kanıtlanmış karne istenirse: en az kmin işlem
            return not rs or sum(rs) >= 0
        for i, ev in enumerate(evs):
            e = ev["e"]
            if e["crank"] <= 20 or (e["crank"] > 1000 and s_two):
                prev = [x for x in evs[:i] if x["e"]["coin"] == e["coin"] and x["e"]["side"] == e["side"]
                        and x["e"]["addr"] != e["addr"] and ev["t"] - x["t"] <= t1_win * H
                        and x["e"]["tend"] > ev["t"]]
                if not prev:
                    continue
                if t1_total and size_at(prev[-1]["e"], ev["t"]) + size_at(e, ev["t"]) < t1_total:
                    continue
                use = [prev[-1]["e"]["addr"], e["addr"]]
            else:
                use = [e["addr"]]
            if not all(karne_ok(a, ev["t"], "h" if e["crank"] > 1000 else "k") for a in use):
                continue
            if s_saat and e["crank"] > 1000 and us_closed(ev["t"], s_saat):
                continue
            size = 1.0
            if coin_k:                                # balina × coin karnesi (son 60 gün, ileriye bakmadan)
                cr = [x["ret"] for x in solo[e["addr"]] if x["e"]["coin"] == e["coin"] and ev["t"] - 60 * DAY <= x["out"] < ev["t"]]
                if len(cr) >= 2 and sum(cr) < 0:
                    continue
                if coin_k == "buyut" and len(cr) >= 2 and sum(cr) > 0:
                    size *= 1.5
            if conv:                                  # inanç: pozisyon / balinanın hesabı
                av_ = AV.get(e["addr"]) or 0
                r_ = ev["usd"] / av_ if av_ else 0.1
                size *= 0.6 if r_ < 0.05 else 1.0 if r_ < 0.2 else 1.4
            out.append({"t": ev["t"] + 120_000, "out": ev["out"], "coin": e["coin"], "side": e["side"],
                        "ret": ev["ret"], "why": ev["why"], "size": size})
        return out

    def run(trs, fixed=False):
        eq, peak, mdd, open_, n, w, halted = 100.0, 100.0, 0.0, [], 0, 0, False
        monthly = {}
        eq_cut = None
        for tr in sorted(trs, key=lambda x: x["t"]):
            for o in sorted([o for o in open_ if o[0] <= tr["t"]]):
                eq += o[1]; open_.remove(o); peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
            if eq_cut is None and tr["t"] >= cut:
                eq_cut = eq
            if eq < peak * 0.6:
                halted = True; break
            if len(open_) >= 6 or any(o[2] == tr["coin"] for o in open_) or sum(1 for o in open_ if o[3] == tr["side"]) >= 4:
                continue
            pnl = (100.0 if fixed else eq) * MF * tr["ret"] * tr.get("size", 1.0)
            open_.append((tr["out"], pnl, tr["coin"], tr["side"])); n += 1; w += pnl > 0
        for o in sorted(open_):
            eq += o[1]; peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
        eq_cut = eq_cut or eq
        run.last_mdd = mdd
        return eq, mdd, n, (w / n if n else 0), eq_cut, halted

    def line(name, trs):
        eq, mdd, n, wr, ec, halted = run(trs)
        print(f"{name:44} | {eq:7.2f}$ | {n:4} ({n/6:4.1f}/ay) | %{wr*100:3.0f} | %{mdd*100:4.0f} | {(ec/100-1)*100:+6.1f}% | {(eq/ec-1)*100:+6.1f}%"
              + ("  DURDU" if halted else ""))

    hdr = f"{'ayar':44} | 6 ay sonu | işlem      | kazan | düşüş | ilk 5 ay | son ay"
    import os
    if HISSE:
        LEV = 5
        print("\n---- HİSSE/EMTİA (trade[XYZ] hacme göre ilk 50), 5x ----"); print(hdr)
        B = dict(t1_each=1_000_000, t1_total=None, t1_win=2, t2_thr=100_000, s_thr=250_000, s_saat="haftasonu")
        if os.environ.get("BUYUK"):
            def big(cthr, sthr, tek, karne):
                out, solo = [], collections.defaultdict(list)
                evs = []
                for e in eps:
                    thr = sthr if e["crank"] > 1000 else cthr
                    ev = event(e, thr)
                    if not ev:
                        continue
                    if tek and ev["t"] - e["pts"][0][0] > 10 * 60_000:
                        continue                          # 10 dakika içinde bu büyüklüğe ulaşmadıysa "tek sefer" değil
                    evs.append(ev); solo[e["addr"]].append(ev)
                for ev in sorted(evs, key=lambda x: x["t"]):
                    e = ev["e"]
                    if karne:
                        rs = [x["ret"] for x in solo[e["addr"]] if ev["t"] - 30 * DAY <= x["out"] < ev["t"]]
                        if rs and sum(rs) < 0:
                            continue
                    out.append({"t": ev["t"] + 120_000, "out": ev["out"], "coin": e["coin"], "side": e["side"],
                                "ret": ev["ret"], "why": ev["why"], "hs": e["crank"] > 1000})
                return out
            for lv in (10, 5):
                LEV = lv; cache.clear()
                print(f"\n---- {lv}x ----"); print(hdr)
                for tek in (True, False):
                    for karne in (False, True):
                        trs = big(10_000_000, 5_000_000, tek, karne)
                        nm_ = f"{'tek seferde (10 dk)' if tek else 'zamanla ulaşınca'}{', karneli' if karne else ''}"
                        line(f"10M$ kripto / 5M$ hisse, {nm_}", trs)
                        if tek and not karne:
                            st_ = sum(1 for t in trs if t["why"] == "stop")
                            print(f"     → stop olan {st_}/{len(trs)}; kripto {sum(1 for t in trs if not t['hs'])}, hisse {sum(1 for t in trs if t['hs'])}")
                if lv == 10:
                    line("ŞU ANKİ BOT ama 10x", build(**B, coin_k="blok", conv=True))
                else:
                    line("ŞU ANKİ BOT (5x)", build(**B, coin_k="blok", conv=True))
                    line("şu anki bot + 10M$/5M$ tek seferde", build(**B, coin_k="blok", conv=True) + big(10_000_000, 5_000_000, True, True))
            return
        if os.environ.get("MC"):
            import random
            trs = build(**B, coin_k="blok", conv=True)
            line("ŞU ANKİ AYARLAR (coin karnesi + inanç)", trs)
            per = [MF * t["ret"] * t.get("size", 1.0) for t in trs]          # bakiyeye göre işlem başı getiri
            early = [MF * t["ret"] * t.get("size", 1.0) for t in trs if t["t"] < cut]
            print(f"işlem: {len(per)} (ilk 5 ay {len(early)}), bakiyeye göre ortalama işlem getirisi %{sum(per)/len(per)*100:+.2f}, ilk 5 ay %{sum(early)/len(early)*100:+.2f}")
            random.seed(7)
            n6 = len(per)
            for nm_, pool in (("BÜTÜN 6 AYIN işlemleri", per), ("sadece İLK 5 AYIN işlemleri (seçim yanlılığı daha az)", early)):
                outs, dds = [], []
                for _ in range(20000):
                    eq = pk = 100.0; md = 0.0
                    for _ in range(n6):                       # 6 ayda ~aynı sayıda işlem
                        eq *= 1 + random.choice(pool)
                        pk = max(pk, eq); md = min(md, eq / pk - 1)
                    outs.append(eq); dds.append(md)
                outs.sort(); dds.sort()
                q = lambda p: outs[int(p * len(outs))]
                print(f"\n== {nm_}: 100$ ile 6 ay sonra (20.000 senaryo)")
                print(f"   en kötü %5: {q(0.05):.0f}$ | kötü %25: {q(0.25):.0f}$ | ORTA: {q(0.5):.0f}$ | iyi %75: {q(0.75):.0f}$ | en iyi %5: {q(0.95):.0f}$")
                print(f"   zararla bitme ihtimali: %{100*sum(1 for x in outs if x < 100)/len(outs):.0f} | 6 ayda en büyük düşüş (orta): %{dds[len(dds)//2]*100:.0f}, kötü %5: %{dds[int(0.05*len(dds))]*100:.0f}")
            return
        line("ŞU ANKİ AYARLAR", build(**B))
        print("-- 1) coin uzmanlığı (balina x coin karnesi)")
        line("  coinde zarar ettiriyorsa o coinde kopyalama", build(**B, coin_k="blok"))
        line("  + coinde kazandırıyorsa 1.5x büyük", build(**B, coin_k="buyut"))
        print("-- 2) inanca göre büyüklük")
        line("  hesabının <%5'i küçük, >%20'si büyük", build(**B, conv=True))
        print("-- 3) kısmi kâr al (fiyat +X% olunca yarısı)")
        for tp in (0.03, 0.06, 0.10, 0.15):
            line(f"  fiyat %{tp*100:.0f} lehe gidince yarısını al", build(**B, tp=tp))
        print("-- birlikte")
        line("  coin blok + inanç", build(**B, coin_k="blok", conv=True))
        line("  coin büyüt + inanç", build(**B, coin_k="buyut", conv=True))
        return
        line("SADECE KRİPTO", build(1_000_000, None, 2, 100_000))
        line("kripto + hisse 250K (şu anki bot)", build(1_000_000, None, 2, 100_000, 250_000))
        line("  + hafta sonu yeni hisse yok", build(1_000_000, None, 2, 100_000, 250_000, s_saat="haftasonu"))
        line("  + borsa kapalıyken yeni hisse yok", build(1_000_000, None, 2, 100_000, 250_000, s_saat="kapali"))
        line("sadece hisse 250K", build(None, None, 2, None, 250_000, crypto=False))
        line("sadece hisse 250K, hafta sonu yok", build(None, None, 2, None, 250_000, crypto=False, s_saat="haftasonu"))
        line("sadece hisse 250K, borsa kapalıyken yok", build(None, None, 2, None, 250_000, crypto=False, s_saat="kapali"))
        # hisse işlemlerinin açılış zamanına göre ortalaması
        allx = build(None, None, 2, None, 250_000, crypto=False)
        for md, nm_ in (("acik", "borsa açıkken açılan"), ("haftasonu", "hafta sonu açılan"), ("gece", "hafta içi gece açılan")):
            xs = [t["ret"] for t in allx if (md == "haftasonu" and us_closed(t["t"], "haftasonu")) or
                  (md == "acik" and not us_closed(t["t"], "kapali")) or
                  (md == "gece" and us_closed(t["t"], "kapali") and not us_closed(t["t"], "haftasonu"))]
            if xs:
                print(f"   {nm_:26}: {len(xs):3} işlem, kazanan %{100*sum(1 for x in xs if x>0)/len(xs):.0f}, ortalama marjin getirisi %{sum(xs)/len(xs)*100:+.1f}, stop {sum(1 for t in allx if t['why']=='stop')}")
        return
        line("SADECE KRİPTO (şu anki bot)", build(1_000_000, None, 2, 100_000))
        for st_, two in ((100_000, False), (250_000, False), (500_000, False), (1_000_000, False), (250_000, True), (500_000, True)):
            line(f"sadece hisse: {'2 balina' if two else 'tek balina'} {st_/1e3:.0f}K", build(None, None, 2, None, st_, two, crypto=False))
        for st_, two in ((100_000, False), (250_000, False), (500_000, False), (250_000, True)):
            line(f"kripto + hisse {'2 balina' if two else 'tek'} {st_/1e3:.0f}K", build(1_000_000, None, 2, 100_000, st_, two))
        return
    if os.environ.get("LEVS"):
        print("\n---- KALDIRAÇ KARŞILAŞTIRMASI (ilk20: 2 balina x 1M$ 2 saat, diğer: 100K$) ----"); print(hdr)
        for lv in [int(x) for x in os.environ["LEVS"].split(",")]:
            LEV = lv; cache.clear()
            trs = build(1_000_000, None, 2, 100_000)
            for fixed in (False, True):
                eq, mdd, n, wr, ec, halted = run(trs, fixed)
                print(f"{lv}x, {'SABİT 100$ büyüklük' if fixed else 'bakiyeyle BÜYÜYEN':22} | 6 ay sonu {eq:7.2f}$ | işlem {n} | kazanan %{wr*100:.0f}"
                      f" | düşüş %{mdd*100:.0f} | ilk 5 ay {(ec/100-1)*100:+.1f}% | son ay {(eq/ec-1)*100:+.1f}%")
            # aylık seyir (büyüyen)
            eq, open_, mon = 100.0, [], {}
            for tr in sorted(trs, key=lambda x: x["t"]):
                for o in sorted([o for o in open_ if o[0] <= tr["t"]]):
                    eq += o[1]; open_.remove(o); mon[time.strftime("%Y-%m", time.gmtime(o[0] / 1000))] = eq
                if len(open_) >= 6 or any(o[2] == tr["coin"] for o in open_) or sum(1 for o in open_ if o[3] == tr["side"]) >= 4:
                    continue
                open_.append((tr["out"], eq * MF * tr["ret"], tr["coin"], tr["side"]))
            for o in sorted(open_):
                eq += o[1]; mon[time.strftime("%Y-%m", time.gmtime(o[0] / 1000))] = eq
            prev = 100.0
            for m, v in sorted(mon.items()):
                print(f"     {m}: {v:7.2f}$ ({(v/prev-1)*100:+.1f}%)"); prev = v
        return
    print("\n---- İLK 20 COİN kuralı (21-100 kapalı) ----"); print(hdr)
    for each, total, win in ((1_000_000, None, 2), (1_000_000, None, 6), (500_000, None, 2), (500_000, None, 6),
                             (250_000, None, 2), (250_000, None, 6), (100_000, 1_000_000, 2), (100_000, 1_000_000, 6),
                             (100_000, 500_000, 6), (100_000, None, 6)):
        nm = f"2 balina, her biri {each/1e3:.0f}K" + (f", toplam {total/1e6:.1f}M" if total else "") + f", {win} saat"
        line(nm, build(each, total, win, None))
    print("\n---- 21-100 COİN kuralı (ilk 20 kapalı) ----"); print(hdr)
    for thr in (250_000, 100_000, 50_000, 25_000):
        line(f"tek balina {thr/1e3:.0f}K", build(None, None, 2, thr))
    print("\n---- BİRLİKTE ----"); print(hdr)
    for each, total, win, thr in ((1_000_000, None, 2, 100_000), (500_000, None, 6, 100_000), (250_000, None, 6, 100_000),
                                  (100_000, 1_000_000, 6, 100_000), (500_000, None, 6, 50_000), (250_000, None, 6, 50_000),
                                  (100_000, 1_000_000, 6, 50_000), (250_000, None, 6, 25_000)):
        nm = f"ilk20: {each/1e3:.0f}K" + (f"/top {total/1e6:.0f}M" if total else "") + f" {win}s | diğer: {thr/1e3:.0f}K"
        line(nm, build(each, total, win, thr))


if __name__ == "__main__":
    main()
