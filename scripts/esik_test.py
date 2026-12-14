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


P = {"stop_k": 1.0, "exit_frac": 0.25, "max_hold_h": 0, "add": 0, "be": 0, "trail": 0, "ta_exit": 0}
TXS = {}   # coin -> her 1s mum için (macd4s işareti, trend işareti) — teknik çıkış testi   # tarama parametreleri


def sim(e, k, cs, ct, last_px, tp=None):
    s = e["side"]
    t0, sz0, px0 = e["pts"][k]
    entry = px0 * (1 + SLIP * s)
    d = min(0.06 * P["stop_k"] / (MF * LEV), 0.75 / LEV)
    stop = entry * (1 - d * s)
    rem, real, peak = 1.0, 0.0, abs(sz0)
    base_sz, added = abs(sz0), False
    hold_end = t0 + P["max_hold_h"] * H if P["max_hold_h"] else None
    cap, tpx = 1.0, (entry * (1 + tp * s) if tp else None)
    tp_t = t0
    best = entry
    for t, sz, px in e["pts"][k + 1:] + ([] if e.get("closed") else [(None, None, last_px)]):
        i = bisect.bisect_right(ct, tp_t)
        j = bisect.bisect_left(ct, t) if t is not None else len(ct)
        for q in range(i, j):
            hi, lo, _c = cs[q][1], cs[q][2], cs[q][3]
            if hold_end and cs[q][0] >= hold_end:              # süre sınırı
                real += rem * ((_c * (1 - SLIP * s) / entry - 1) * s)
                return real * LEV - 2 * FEE * LEV, cs[q][0], "süre"
            if (s > 0 and lo <= stop) or (s < 0 and hi >= stop):
                real += rem * ((stop * (1 - 0.003 * s) / entry - 1) * s)
                return real * LEV - 2 * FEE * LEV, cs[q][0], "stop"
            if P["be"]:                                     # kârı koruyan stop (mum kapandıktan sonra güncellenir)
                best = max(best, hi) if s > 0 else min(best, lo)
                fav = (best / entry - 1) * s
                if fav >= P["be"] * d:
                    ns = entry * (1 + 0.003 * s)                # başabaş (+ücret)
                    if P["trail"]:
                        ns = best * (1 - P["trail"] * d * s)    # en iyi fiyatın arkasından takip
                        ns = max(ns, entry * (1 + 0.003 * s)) if s > 0 else min(ns, entry * (1 + 0.003 * s))
                    stop = max(stop, ns) if s > 0 else min(stop, ns)
            if P["ta_exit"] and cs[q][0] - t0 >= 4 * H and e["coin"] in TXS and q < len(TXS[e["coin"]]):
                mg, tg = TXS[e["coin"]][q]
                ters = (P["ta_exit"] == 1 and mg == -s) or (P["ta_exit"] == 2 and mg == -s and tg == -s) \
                    or (P["ta_exit"] == 3 and mg == -s and (_c / entry - 1) * s < 0)
                if ters:                                     # teknik çıkış: mum kapanışında
                    real += rem * ((_c * (1 - SLIP * s) / entry - 1) * s)
                    return real * LEV - 2 * FEE * LEV, cs[q][0], "teknik"
            if tpx and cap == 1.0 and ((s > 0 and hi >= tpx) or (s < 0 and lo <= tpx)):
                real += rem * 0.5 * ((tpx / entry - 1) * s)          # yarısını kâr al
                rem *= 0.5; cap = 0.5
        if t is None:
            real += rem * ((px / entry - 1) * s)
            return real * LEV - 2 * FEE * LEV, None, "açık"
        a = abs(sz)
        if P["add"] and not added and a >= base_sz * (1 + P["add"]) and rem >= 0.999:
            # balina pozisyonu büyüttü: biz de %50 ekleriz (ortalama giriş güncellenir)
            npx = px * (1 + SLIP * s)
            real += 0  # ekleme anında gerçekleşen yok
            entry = (entry * 1.0 + npx * 0.5) / 1.5
            rem, added = 1.5, True
            stop = entry * (1 - d / 1.5 * s)             # toplam kayıp sınırı aynı kalsın
        peak = max(peak, a)
        if a <= P["exit_frac"] * peak:
            real += rem * ((px * (1 - SLIP * s) / entry - 1) * s)
            return real * LEV - 2 * FEE * LEV, t, "kapattı"
        tg = min(1.0, a / peak) * cap * (1.5 if added else 1.0)
        if tg < rem - 1e-9:
            real += (rem - tg) * ((px * (1 - SLIP * s) / entry - 1) * s); rem = tg
        tp_t = t
    return real * LEV - 2 * FEE * LEV, tp_t, "?"


def main():
    global LEV
    import os
    data = json.load(open(sys.argv[1]))
    rank = dict(data["coin_rank"])
    if os.environ.get("N_KRIPTO"):                                # evren testi: hacme göre ilk N coin
        mm, cc = V.post({"type": "metaAndAssetCtxs"})
        vv = sorted(((u["name"], float(c.get("dayNtlVlm") or 0)) for u, c in zip(mm["universe"], cc) if not u.get("isDelisted")), key=lambda x: -x[1])
        rank = {n: i for i, (n, _) in enumerate(vv[:int(os.environ["N_KRIPTO"])], 1)}
    HISSE = bool(os.environ.get("HISSE"))
    srank = {}
    if HISSE:
        V.ALLOW_DEX.add("xyz")
        meta, ctxs = V.post({"type": "metaAndAssetCtxs", "dex": "xyz"})
        vol = sorted(((u["name"], float(c.get("dayNtlVlm") or 0)) for u, c in zip(meta["universe"], ctxs)), key=lambda x: -x[1])
        srank = {n: i for i, (n, _) in enumerate(vol[:int(os.environ.get("N_HISSE", 50))], 1)}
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
    by_coin = collections.defaultdict(list)
    for e_ in eps:
        by_coin[e_["coin"]].append(e_)
    cs, ct = {}, {}
    TA2 = bool(os.environ.get("TA2"))
    for c in sorted({e["coin"] for e in eps} | ({"BTC"} if TA2 else set())):
        cs[c] = S.candles_long(c, start - 30 * DAY, now, hacim=TA2); ct[c] = [x[0] for x in cs[c]]; time.sleep(0.25)
    print(f"{len(data['whales'])} balina, ilk 100 coinde {len(eps)} pozisyon dönemi")
    cache = {}

    def event(e, thr, tp=None):
        """Pozisyon thr'yi geçtiği an (bot ancak o an görür); 2 dk'dan kısa kalanlar görülmez."""
        key = (id(e), thr, tp, LEV, tuple(sorted(P.items())))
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
              tp=None, coin_k=None, conv=False, kwin=30, conv_t=(0.05, 0.2), conv_m=(0.6, 1.4), opp=0, kr_hs=False,
              big=False, top_solo=False):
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
            rs = [x["ret"] for x in solo[a] if t - kwin * DAY <= x["out"] < t and (x["e"]["crank"] > 1000) == (cls == "h")]
            if len(rs) < kmin:
                return False                      # kanıtlanmış karne istenirse: en az kmin işlem
            return not rs or sum(rs) >= 0
        for i, ev in enumerate(evs):
            e = ev["e"]
            if e["crank"] <= 20 or (e["crank"] > 1000 and s_two):
                prev = [x for x in evs[:i] if x["e"]["coin"] == e["coin"] and x["e"]["side"] == e["side"]
                        and x["e"]["addr"] != e["addr"] and ev["t"] - x["t"] <= t1_win * H
                        and x["e"]["tend"] > ev["t"]]
                if not prev and not top_solo:
                    continue
                if prev and t1_total and size_at(prev[-1]["e"], ev["t"]) + size_at(e, ev["t"]) < t1_total:
                    continue
                use = [prev[-1]["e"]["addr"], e["addr"]] if prev else [e["addr"]]
                solo_ = not prev
            else:
                use = [e["addr"]]; solo_ = False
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
                size *= conv_m[0] if r_ < conv_t[0] else 1.0 if r_ < conv_t[1] else conv_m[1]
            if opp:                                   # başka takip edilen balinalar ters yönde büyük mü
                ters = sum(size_at(o, ev["t"]) for o in by_coin.get(e["coin"], ())
                           if o["addr"] != e["addr"] and o["side"] != e["side"] and o["pts"][0][0] <= ev["t"] < o["tend"])
                if ters >= opp * ev["usd"]:
                    continue
            if kr_hs and e["crank"] <= 1000 and us_closed(ev["t"], "haftasonu"):
                continue
            out.append({"t": ev["t"] + 120_000, "out": ev["out"], "coin": e["coin"], "side": e["side"],
                        "ret": ev["ret"], "why": ev["why"], "size": size, "usd": ev["usd"], "crank": e["crank"], "solo": solo_})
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
        if os.environ.get("OPT"):
            T4 = now - 60 * DAY
            def runp(trs, maxpos=6, mfs=1.0, same=4, start=None, end=None):
                eq, peak, mdd, open_, n, w = 100.0, 100.0, 0.0, [], 0, 0
                for tr in sorted(trs, key=lambda x: x["t"]):
                    if start and tr["t"] < start: continue
                    if end and tr["t"] >= end: continue
                    for o in sorted([o for o in open_ if o[0] <= tr["t"]]):
                        eq += o[1]; open_.remove(o); peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
                    if eq < peak * 0.6: break
                    if len(open_) >= maxpos or any(o[2] == tr["coin"] for o in open_) or sum(1 for o in open_ if o[3] == tr["side"]) >= same:
                        continue
                    pnl = eq * MF * mfs * tr["ret"] * tr.get("size", 1.0)
                    open_.append((tr["out"], pnl, tr["coin"], tr["side"])); n += 1; w += pnl > 0
                for o in sorted(open_):
                    eq += o[1]; peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
                return eq, mdd, n, (w / n if n else 0)
            def bigev(kr=10_000_000, hs=5_000_000):
                out = []
                for e in eps:
                    ev = event(e, hs if e["crank"] > 1000 else kr)
                    if ev and ev["t"] - e["pts"][0][0] <= 10 * 60_000:
                        out.append({"t": ev["t"] + 120_000, "out": ev["out"], "coin": e["coin"], "side": e["side"], "ret": ev["ret"], "why": ev["why"]})
                return out
            res = []
            def dene(ad, kw=None, pp=None, lev=5, rp=None, big=False):
                global LEV
                old = dict(P); P.update(pp or {}); LEV = lev
                trs = build(**B, coin_k="blok", conv=True, **(kw or {}))
                if big: trs = trs + bigev()
                rp = rp or {}
                f = runp(trs, **rp); a = runp(trs, end=T4, **rp); b_ = runp(trs, start=T4, **rp)
                P.clear(); P.update(old); LEV = 5
                res.append((ad, f, a, b_))
                print(f"{ad:46} | 6 ay {f[0]:7.1f}$ düşüş %{f[1]*100:4.0f} işlem {f[2]:3} kaz %{f[3]*100:3.0f} || ilk 4 ay {a[0]:6.1f}$ (%{a[1]*100:3.0f}) | son 2 ay {b_[0]:6.1f}$ (%{b_[1]*100:3.0f})", flush=True)
            print("ayar | 6 ay | ilk 4 ay (seçim) | son 2 ay (doğrulama)")
            dene("ŞU ANKİ BOT")
            if os.environ.get("OPT") in ("7", "8", "9", "10"):
                # ---------- TEKNİK ANALİZ FİLTRELERİ: sadece işlemden önce kapanmış 1s mumlarla, ileriye bakmadan ----------
                import math
                IND = {}
                def ema(xs, n):
                    k, out, e = 2 / (n + 1), [], None
                    for x in xs:
                        e = x if e is None else e + k * (x - e); out.append(e)
                    return out
                def rsi(xs, n=14):
                    out, ag, al = [None] * len(xs), None, None
                    for i in range(1, len(xs)):
                        d = xs[i] - xs[i - 1]; g, l = max(d, 0), max(-d, 0)
                        if i <= n:
                            ag = (ag or 0) + g / n; al = (al or 0) + l / n
                        else:
                            ag = (ag * (n - 1) + g) / n; al = (al * (n - 1) + l) / n
                        if i >= n:
                            out[i] = 100 - 100 / (1 + ag / al) if al else 100
                    return out
                def ind(c):
                    if c in IND: return IND[c]
                    cl = [x[3] for x in cs[c]]
                    h4 = cl[3::4]                                         # 4 saatlik kapanışlar (yaklaşık)
                    m12, m26 = ema(h4, 12), ema(h4, 26); mac = [a_ - b_ for a_, b_ in zip(m12, m26)]; sig = ema(mac, 9)
                    IND[c] = {"cl": cl, "e20": ema(cl, 20), "e50": ema(cl, 50), "e200": ema(cl, 200), "e600": ema(cl, 600),
                              "r1": rsi(cl), "r4": rsi(h4), "hist4": [a_ - b_ for a_, b_ in zip(mac, sig)]}
                    return IND[c]
                def ta(tr):
                    c = tr["coin"]; I = ind(c)
                    i = bisect.bisect_right(ct[c], tr["t"] - 3600_000) - 1      # son KAPANMIŞ mum
                    if i < 600: return None
                    j4 = max(0, (i - 3) // 4)
                    return {"px": I["cl"][i], "e20": I["e20"][i], "e50": I["e50"][i], "e200": I["e200"][i], "e600": I["e600"][i],
                            "r1": I["r1"][i], "r4": I["r4"][j4], "h4": I["hist4"][j4],
                            "m24": I["cl"][i] / I["cl"][i - 24] - 1, "hi20": max(I["cl"][i - 480:i]), "lo20": min(I["cl"][i - 480:i])}
                L_ = lambda tr: tr["side"] == "LONG"
                FILT = {
                    "trend: fiyat 200 saatlik ortalamanın doğru tarafında": lambda tr, x: (x["px"] > x["e200"]) == L_(tr),
                    "trend: 50 ort. 200 ort.'nın doğru tarafında": lambda tr, x: (x["e50"] > x["e200"]) == L_(tr),
                    "uzun trend: fiyat ~25 günlük ortalamanın doğru tarafında": lambda tr, x: (x["px"] > x["e600"]) == L_(tr),
                    "RSI(1s) aşırıysa girme (long>70, short<30)": lambda tr, x: not ((L_(tr) and x["r1"] > 70) or (not L_(tr) and x["r1"] < 30)),
                    "RSI(4s) aşırıysa girme": lambda tr, x: not ((L_(tr) and x["r4"] > 70) or (not L_(tr) and x["r4"] < 30)),
                    "MACD(4s) aynı yönde": lambda tr, x: (x["h4"] > 0) == L_(tr),
                    "24s momentum aynı yönde": lambda tr, x: (x["m24"] > 0) == L_(tr),
                    "24s momentum TERS (düşüşte al)": lambda tr, x: (x["m24"] < 0) == L_(tr),
                    "20 günlük zirve/dibe %3'ten yakınsa girme": lambda tr, x: not ((L_(tr) and x["px"] > x["hi20"] * .97) or (not L_(tr) and x["px"] < x["lo20"] * 1.03)),
                    "trend + RSI aşırı değil": lambda tr, x: (x["px"] > x["e200"]) == L_(tr) and not ((L_(tr) and x["r1"] > 70) or (not L_(tr) and x["r1"] < 30)),
                    "trend + MACD aynı yönde": lambda tr, x: (x["px"] > x["e200"]) == L_(tr) and (x["h4"] > 0) == L_(tr),
                }

                if os.environ.get("OPT") == "10":
                    import random, statistics
                    def uyum(x, side):
                        L = side == "LONG"
                        return sum([(x["h4"] > 0) == L, (x["e50"] > x["e200"]) == L, (x["m24"] > 0) == L])
                    # ---- ek göstergeler (sadece işlemden önce kapanmış mumlar)
                    EK = {}
                    def ek(c):
                        if c in EK: return EK[c]
                        C = cs[c]; hh = [x[1] for x in C]; ll = [x[2] for x in C]; cl = [x[3] for x in C]; vv = [x[4] if len(x) > 4 else 0 for x in C]
                        tr = [hh[0] - ll[0]] + [max(hh[k] - ll[k], abs(hh[k] - cl[k - 1]), abs(ll[k] - cl[k - 1])) for k in range(1, len(C))]
                        atr = [None] * len(C); a_ = None
                        for k in range(len(C)):
                            a_ = tr[k] if a_ is None else (a_ * 13 + tr[k]) / 14; atr[k] = a_
                        # 4 saatlik ADX(14)
                        g = len(C) // 4; H4 = [max(hh[4*k:4*k+4]) for k in range(g)]; L4 = [min(ll[4*k:4*k+4]) for k in range(g)]; C4 = [cl[4*k+3] for k in range(g)]
                        adx = [None] * g; sp = sm = st_ = None; dx_ = None
                        for k in range(1, g):
                            up, dn = H4[k] - H4[k-1], L4[k-1] - L4[k]
                            pdm, mdm = (up if up > dn and up > 0 else 0), (dn if dn > up and dn > 0 else 0)
                            t4 = max(H4[k] - L4[k], abs(H4[k] - C4[k-1]), abs(L4[k] - C4[k-1]))
                            sp = pdm if sp is None else sp - sp / 14 + pdm; sm = mdm if sm is None else sm - sm / 14 + mdm; st_ = t4 if st_ is None else st_ - st_ / 14 + t4
                            if st_:
                                pdi, mdi = 100 * sp / st_, 100 * sm / st_
                                dx = 100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0
                                dx_ = dx if dx_ is None else (dx_ * 13 + dx) / 14; adx[k] = dx_
                        EK[c] = {"hh": hh, "ll": ll, "cl": cl, "vv": vv, "atr": atr, "adx": adx}
                        return EK[c]
                    FND = {}
                    def fonlama(c):
                        if c in FND: return FND[c]
                        out, t_ = [], start - 2 * DAY
                        for _ in range(15):
                            try:
                                b_ = V.post({"type": "fundingHistory", "coin": c, "startTime": t_})
                            except Exception:
                                break
                            if not b_: break
                            out += [(int(z["time"]), float(z["fundingRate"])) for z in b_]
                            t_ = int(b_[-1]["time"]) + 1
                            if len(b_) < 450: break
                            time.sleep(0.3)
                        FND[c] = (sorted(out), [z[0] for z in sorted(out)])
                        return FND[c]
                    def ozellik(t_):
                        c = t_["coin"]; x = ta(t_)
                        if x is None: return None
                        E = ek(c); i = bisect.bisect_right(ct[c], t_["t"] - 3600_000) - 1; L = t_["side"] == "LONG"; s = 1 if L else -1
                        o = {"uy": uyum(x, t_["side"]), "uzun": (x["px"] > x["e600"]) == L}
                        if ":" not in c and c != "BTC" and "BTC" in cs:
                            bx = ta({"coin": "BTC", "t": t_["t"]}); o["btc"] = uyum(bx, t_["side"]) if bx else None
                        else:
                            o["btc"] = None
                        j4 = max(0, (i - 3) // 4); o["adx"] = E["adx"][j4] if j4 < len(E["adx"]) else None
                        o["kir"] = (E["cl"][i] >= max(E["hh"][i-480:i]) * .995) if L else (E["cl"][i] <= min(E["ll"][i-480:i]) * 1.005)
                        v24 = sum(E["vv"][i-23:i+1]); vavg = sum(E["vv"][i-480:i]) / 20 if i >= 480 else 0
                        o["hac"] = v24 / vavg if vavg else None
                        o["atr"] = E["atr"][i] / E["cl"][i]
                        fh, ft = fonlama(c); k_ = bisect.bisect_right(ft, t_["t"])
                        son8 = [z[1] for z in fh[max(0, k_-8):k_]]
                        o["fon"] = sum(son8) / len(son8) * s if son8 else None     # + = bizim taraf ödüyor (kalabalık taraf)
                        return o
                    # ---- teknik çıkış sinyalleri (her 1s mum için)
                    for c in cs:
                        I = ind(c); n = len(cs[c]); out = []
                        for q in range(n):
                            j4 = max(0, (q - 3) // 4)
                            out.append((1 if I["hist4"][j4] > 0 else -1, 1 if I["e50"][q] > I["e200"][q] else -1))
                        TXS[c] = out
                    def mc(trs, n):
                        r = [MF * t_["ret"] * t_.get("size", 1.0) for t_ in trs]
                        if not r: return 0, 0
                        m = sum(r) / len(r); pool = [x - .5 * m for x in r]; outs = []
                        random.seed(7)
                        for _ in range(6000):
                            eq = pk = 100.0
                            for _ in range(n):
                                eq *= 1 + random.choice(pool); pk = max(pk, eq)
                                if eq < pk * .6: break
                            outs.append(eq)
                        outs.sort(); return outs[len(outs) // 2], 100 * sum(1 for o in outs if o < 100) / len(outs)
                    G2 = {0: .4, 1: .8, 2: 1.2, 3: 1.6}
                    def KUR2(ad, filt=None, size=None, pp=None):
                        global LEV
                        LEV = 4; old = dict(P); P.update({"be": 1.5}); P.update(pp or {})
                        bk = dict(B); bk["t2_thr"] = 50_000
                        trs = build(**bk, coin_k="blok", conv=True, opp=1.0, conv_m=(0.5, 1.6), top_solo=True) + bigev()
                        out = []
                        for t_ in trs:
                            x = ta(t_); u = uyum(x, t_["side"]) if x else None
                            low = t_.get("solo") or (20 < t_.get("crank", 0) <= 1000 and t_.get("usd", 1e9) < B["t2_thr"])
                            if u is None and low: continue
                            if u is not None:
                                if t_.get("solo") and t_.get("crank", 0) <= 20 and u < 3: continue
                                if 20 < t_.get("crank", 0) <= 1000 and t_.get("usd", 1e9) < B["t2_thr"] and u < 2: continue
                                t_ = dict(t_, size=t_.get("size", 1.0) * G2[u])
                            if filt or size:
                                o = OZ.get((t_["coin"], t_["t"], t_["side"]))
                                if o is None:
                                    o = OZ[(t_["coin"], t_["t"], t_["side"])] = ozellik(t_) or {}
                                if filt and o and not filt(o): continue
                                if size and o: t_ = dict(t_, size=t_.get("size", 1.0) * size(o))
                            out.append(t_)
                        f = runp(out, maxpos=8, same=5); a_ = runp(out, end=T4, maxpos=8, same=5); b_ = runp(out, start=T4, maxpos=8, same=5); g = mc(out, f[2])
                        P.clear(); P.update(old); LEV = 5
                        return (ad, f, a_, b_, g, out)
                    OZ = {}
                    ref = KUR2("ŞU ANKİ BOT")
                    # ilk 4 aydaki işlemlerin oynaklık ortancası (sadece geçmişten)
                    atrs = []
                    for t_ in ref[5]:
                        if t_["t"] < T4:
                            o = OZ.get((t_["coin"], t_["t"], t_["side"])) or ozellik(t_)
                            if o: OZ[(t_["coin"], t_["t"], t_["side"])] = o; atrs.append(o["atr"])
                    MED = statistics.median(atrs) if atrs else 0.01
                    if os.environ.get("SIMDIKI"):
                        import math
                        KIR = lambda o: 1.4 if o["kir"] else 1.0
                        ADX = lambda o: 1.3 if (o["adx"] or 0) > 25 else 1.0
                        r = KUR2("ŞU ANKİ AYARLAR", size=lambda o: KIR(o) * ADX(o))
                        _, f, a_, b_, g, trs = r
                        print("\n==== ŞU ANKİ AYARLARLA 6 AY (100$ ile) ====")
                        print(f"GERÇEK 6 AY: {f[0]:.0f}$ | işlem {f[2]} | kazanan %{f[3]*100:.0f} | en büyük düşüş %{abs(f[1])*100:.0f} | ilk 4 ay {a_[0]:.0f}$ | son 2 ay {b_[0]:.0f}$")
                        rr = [MF * t_["ret"] * t_.get("size", 1.0) for t_ in trs]; m = sum(rr) / len(rr); n = f[2]
                        for sad, h in (("EN İYİ", 0.0), ("EN GERÇEKÇİ", 0.5), ("EN KÖTÜ", 1.0)):
                            random.seed(11); pool = [x - h * m for x in rr]; outs, dur = [], 0
                            for _ in range(20000):
                                eq = pk = 100.0
                                for _ in range(n):
                                    eq *= 1 + random.choice(pool); pk = max(pk, eq)
                                    if eq < pk * 0.6: dur += 1; break
                                outs.append(eq)
                            outs.sort(); q = lambda p_: outs[int(p_ * len(outs))]
                            print(f"{sad:12}: ortalama {q(0.5):.0f}$ (kötü şans {q(0.10):.0f}$ – iyi şans {q(0.90):.0f}$) | zararla bitme %{100*sum(1 for x in outs if x < 100)/len(outs):.0f} | %40 korumada durma %{100*dur/len(outs):.0f}")
                        return
                    if os.environ.get("KOMBO2"):
                        import math
                        KIR = lambda o: 1.4 if o["kir"] else 1.0
                        ADX = lambda o: 1.3 if (o["adx"] or 0) > 25 else 1.0
                        OYN = lambda o: max(0.5, min(1.5, MED / o["atr"])) if o["atr"] else 1
                        BTC = lambda o: 1 if o["btc"] is None else [0.6, 0.85, 1.1, 1.3][o["btc"]]
                        K = [("ŞU ANKİ BOT", []), ("kırılım 1.4x", [KIR]), ("kırılım + ADX>25", [KIR, ADX]), ("kırılım + oynaklık boyutu", [KIR, OYN]),
                             ("kırılım + ADX>25 + oynaklık", [KIR, ADX, OYN]), ("oynaklık boyutu", [OYN]), ("kırılım + ADX>25 + oynaklık + BTC", [KIR, ADX, OYN, BTC])]
                        print("\n==== İKİ DÖNEMDE DE GEÇEN GÖSTERGELERİN BİRLEŞİMLERİ ====")
                        for ad, fs_ in K:
                            r = KUR2(ad, size=(lambda o, F=tuple(fs_): math.prod(f(o) for f in F)) if fs_ else None)
                            _, f, a_, b_, g, _ = r
                            print(f"{ad:40} | ilk4 {a_[0]:5.0f}$ düş%{abs(a_[1])*100:3.0f} | son2 {b_[0]:5.0f}$ düş%{abs(b_[1])*100:3.0f} | 6ay {f[0]:5.0f}$ işl {f[2]:3} düş%{abs(f[1])*100:3.0f} | gerçekçi {g[0]:4.0f}$ (zarar %{g[1]:.0f})", flush=True)
                        print(f"(oynaklık ortancası ilk 4 aydan: saatlik %{MED*100:.2f})")
                        return
                    def yaz(r, isaret=""):
                        ad, f, a_, b_, g, _ = r
                        print(f"{isaret:2}{ad:52} | ilk4(seçim) {a_[0]:5.0f}$ düş%{abs(a_[1])*100:3.0f} | SON2(SINAV) {b_[0]:5.0f}$ | 6ay {f[0]:5.0f}$ işl {f[2]:3} düş%{abs(f[1])*100:3.0f} | gerçekçi {g[0]:4.0f}$ (%{g[1]:.0f})", flush=True)
                    print("\n==================== TEKNİK ANALİZ ARAŞTIRMASI 2 ====================")
                    print("Seçim SADECE ilk 4 aya göre (✓ = ilk 4 ayda daha iyi ve düşüş artmadı). Son 2 ay seçimde hiç kullanılmadı = sınav.")
                    yaz(ref, "  ")
                    V_ = [
                        ("BTC yönü aynı (2/3+) değilse girme", dict(filt=lambda o: o["btc"] is None or o["btc"] >= 2)),
                        ("BTC yönü tamamen tersse (0/3) girme", dict(filt=lambda o: o["btc"] is None or o["btc"] >= 1)),
                        ("BTC uyumuna göre boyut (0.6→1.3)", dict(size=lambda o: 1 if o["btc"] is None else [0.6, 0.85, 1.1, 1.3][o["btc"]])),
                        ("uzun trend (25 gün) tersse girme", dict(filt=lambda o: o["uzun"])),
                        ("uzun trend aynıysa 1.3x, tersse 0.7x", dict(size=lambda o: 1.3 if o["uzun"] else 0.7)),
                        ("ADX<20 (trend yok) ise girme", dict(filt=lambda o: o["adx"] is None or o["adx"] >= 20)),
                        ("ADX>25 ise 1.3x", dict(size=lambda o: 1.3 if (o["adx"] or 0) > 25 else 1.0)),
                        ("kırılımda (20g zirve/dip) 1.4x", dict(size=lambda o: 1.4 if o["kir"] else 1.0)),
                        ("hacim ortalamanın 1.2x üstündeyse 1.3x", dict(size=lambda o: 1.3 if (o["hac"] or 0) >= 1.2 else 1.0)),
                        ("hacim düşükse (<0.8x) girme", dict(filt=lambda o: o["hac"] is None or o["hac"] >= 0.8)),
                        ("oynaklığa göre boyut (sakin büyük, oynak küçük)", dict(size=lambda o: max(0.5, min(1.5, MED / o["atr"])) if o["atr"] else 1)),
                        ("çok oynaksa (2x ortanca) girme", dict(filt=lambda o: not o["atr"] or o["atr"] <= 2 * MED)),
                        ("kalabalık tarafsa (fonlama yüksek) girme", dict(filt=lambda o: o["fon"] is None or o["fon"] <= 2.5e-5)),
                        ("kalabalığın tersindeysek (fonlama bize ödüyor) 1.3x", dict(size=lambda o: 1.3 if (o["fon"] or 0) < -1e-5 else 1.0)),
                        ("çıkış: MACD(4s) tersine dönünce", dict(pp={"ta_exit": 1})),
                        ("çıkış: MACD ve trend ikisi de tersse", dict(pp={"ta_exit": 2})),
                        ("çıkış: zarardayken MACD tersine dönünce", dict(pp={"ta_exit": 3})),
                    ]
                    iyi = []
                    for ad, kw_ in V_:
                        r = KUR2(ad, **kw_)
                        ok = r[2][0] > ref[2][0] and abs(r[2][1]) <= abs(ref[2][1]) + 0.02
                        yaz(r, "✓ " if ok else "  ")
                        if ok: iyi.append((r[2][0] - ref[2][0], ad, kw_))
                    print("\n-- BİRLEŞİM (sadece ilk 4 aya göre, en iyiden başlayarak ekle) --")
                    iyi.sort(key=lambda z: -z[0])
                    fs, ss, pp_ = [], [], {}
                    best = ref; secilen = []
                    for _, ad, kw_ in iyi:
                        f2 = fs + ([kw_["filt"]] if "filt" in kw_ else []); s2 = ss + ([kw_["size"]] if "size" in kw_ else []); p2 = {**pp_, **kw_.get("pp", {})}
                        r = KUR2(" + ".join(secilen + [ad])[:52], filt=(lambda o, F=tuple(f2): all(f(o) for f in F)) if f2 else None,
                                 size=(lambda o, S_=tuple(s2): __import__("math").prod(f(o) for f in S_)) if s2 else None, pp=p2)
                        if r[2][0] > best[2][0] and abs(r[2][1]) <= abs(ref[2][1]) + 0.02:
                            fs, ss, pp_, best = f2, s2, p2, r; secilen.append(ad); yaz(r, "+ ")
                        else:
                            yaz(r, "x ")
                    print("\nSEÇİLEN:", " + ".join(secilen) if secilen else "hiçbiri")
                    print("SINAV (son 2 ay, seçimde hiç görülmedi):")
                    yaz(ref, "  "); yaz(best, "→ ")
                    return

                if os.environ.get("OPT") == "9":
                    import random
                    def uyum(x, side):
                        L = side == "LONG"
                        return sum([(x["h4"] > 0) == L, (x["e50"] > x["e200"]) == L, (x["m24"] > 0) == L])
                    def mc(trs, n):
                        r = [MF * t_["ret"] * t_.get("size", 1.0) for t_ in trs]
                        if not r: return 0, 0
                        m = sum(r) / len(r); pool = [x - .5 * m for x in r]; outs = []
                        random.seed(7)
                        for _ in range(8000):
                            eq = pk = 100.0
                            for _ in range(n):
                                eq *= 1 + random.choice(pool); pk = max(pk, eq)
                                if eq < pk * .6: break
                            outs.append(eq)
                        outs.sort(); return outs[len(outs) // 2], 100 * sum(1 for o in outs if o < 100) / len(outs)
                    STD = {"kat": {0: .6, 1: .85, 2: 1.15, 3: 1.4}}
                    def KUR(ad, kw=None, pp=None, rp=None, big=(10e6, 5e6), lev=4, kat=None, alt=None):
                        """alt: (top20 tek balina min uyum, 21-100 düşük eşik min uyum, hisse düşük eşik min uyum)"""
                        global LEV
                        LEV = lev; old = dict(P); P.update({"be": 1.5}); P.update(pp or {})
                        bk = dict(B); bk.update((kw or {}).get("B", {}))
                        kw2 = {k: v for k, v in (kw or {}).items() if k != "B"}
                        trs = build(**bk, coin_k="blok", conv=True, opp=1.0, conv_m=(0.5, 1.6), **kw2) + (bigev(*big) if big else [])
                        kt = kat or STD["kat"]; out = []
                        for t_ in trs:
                            x = ta(t_); u = uyum(x, t_["side"]) if x else None
                            low = t_.get("solo") or (20 < t_.get("crank", 0) <= 1000 and t_.get("usd", 1e9) < B["t2_thr"]) \
                                or (t_.get("crank", 0) > 1000 and t_.get("usd", 1e9) < B["s_thr"])
                            if alt and u is None and low: continue
                            if alt and u is not None:
                                if t_.get("solo") and t_.get("crank", 0) <= 20 and u < alt[0]: continue
                                if 20 < t_.get("crank", 0) <= 1000 and t_.get("usd", 1e9) < B["t2_thr"] and u < alt[1]: continue
                                if t_.get("crank", 0) > 1000 and t_.get("usd", 1e9) < B["s_thr"] and u < alt[2]: continue
                            elif t_.get("solo"):
                                continue
                            if u is not None: t_ = dict(t_, size=t_.get("size", 1.0) * kt[u])
                            out.append(t_)
                        rp = rp or {}
                        f = runp(out, **rp); a_ = runp(out, end=T4, **rp); b_ = runp(out, start=T4, **rp); g = mc(out, f[2])
                        P.clear(); P.update(old); LEV = 5
                        return (ad, f, a_, b_, g)
                    if os.environ.get("EVREN"):
                        G2 = {0: .4, 1: .8, 2: 1.2, 3: 1.6}
                        r = KUR(f"EVREN kripto {len(rank)} · hisse {len(srank)}", kat=G2, rp={"maxpos": 8, "same": 5},
                                kw={"B": {"t2_thr": 50_000}, "top_solo": True}, alt=(3, 2, 9))
                        ad, f, a_, b_, g = r
                        print(f"SONUÇ {ad:34} | 6 ay {f[0]:5.0f}$ | işlem {f[2]:3} | kazanan %{f[3]*100:3.0f} | düşüş %{abs(f[1])*100:3.0f} | ilk4 {a_[0]:5.0f}$ | son2 {b_[0]:5.0f}$ | gerçekçi {g[0]:5.0f}$ (zarar %{g[1]:.0f})", flush=True)
                        return
                    rows = [KUR("0) ŞU ANKİ AYAR (4x + teknik analiz boyutu)")]
                    ref = rows[0]
                    def yaz(r):
                        ad, f, a_, b_, g = r
                        ok = a_[0] > ref[2][0] and b_[0] > ref[3][0]
                        print(f"{'✓ ' if ok else '  '}{ad:58} | {f[0]:5.0f}$ | {f[2]:4} | %{f[3]*100:3.0f} | %{abs(f[1])*100:3.0f} | {a_[0]:5.0f}$ | {b_[0]:5.0f}$ | {g[0]:5.0f}$ (%{g[1]:.0f})", flush=True)
                        return ok
                    print("\n==================== KAZANCI ARTIRMA ARAŞTIRMASI ====================")
                    print("✓ = hem ilk 4 ayda hem son 2 ayda şu anki ayardan iyi")
                    print(f"{'deneme':60} | 6 ay  | işl | kaz  | düş  | ilk4ay | son2ay | gerçekçi (zarar)")
                    yaz(ref)
                    if os.environ.get("KOMBO"):
                        G2 = {0: .4, 1: .8, 2: 1.2, 3: 1.6}
                        KOM = [
                            ("A) güçlü TA", dict(kat=G2)),
                            ("B) güçlü TA + 8 yer (aynı yön 5)", dict(kat=G2, rp={"maxpos": 8, "same": 5})),
                            ("C) B + 21-100 50K$ & 2/3 uyum", dict(kat=G2, rp={"maxpos": 8, "same": 5}, kw={"B": {"t2_thr": 50_000}}, alt=(9, 2, 9))),
                            ("D) C + ilk 20 tek 1M$ & 3/3 uyum", dict(kat=G2, rp={"maxpos": 8, "same": 5}, kw={"B": {"t2_thr": 50_000}, "top_solo": True}, alt=(3, 2, 9))),
                            ("E) B + ilk 20 tek 1M$ & 3/3 uyum", dict(kat=G2, rp={"maxpos": 8, "same": 5}, kw={"top_solo": True}, alt=(3, 9, 9))),
                            ("F) C ama 6 yer", dict(kat=G2, kw={"B": {"t2_thr": 50_000}}, alt=(9, 2, 9))),
                            ("G) C + 5x", dict(kat=G2, rp={"maxpos": 8, "same": 5}, kw={"B": {"t2_thr": 50_000}}, alt=(9, 2, 9), lev=5)),
                            ("H) D + 5x", dict(kat=G2, rp={"maxpos": 8, "same": 5}, kw={"B": {"t2_thr": 50_000}, "top_solo": True}, alt=(3, 2, 9), lev=5)),
                        ]
                        print("\n-- BİRLEŞİMLER --")
                        for ad, kw_ in KOM:
                            yaz(KUR(ad, **kw_))
                        return
                    TEK = [
                        ("1a) ilk 20: tek 1M$ balina + 3/3 uyum", dict(kw={"top_solo": True}, alt=(3, 9, 9))),
                        ("1b) ilk 20: tek 1M$ balina + 2/3 uyum", dict(kw={"top_solo": True}, alt=(2, 9, 9))),
                        ("1c) 21-100: 50K$ eşik + 2/3 uyum", dict(kw={"B": {"t2_thr": 50_000}}, alt=(9, 2, 9))),
                        ("1d) 21-100: 50K$ eşik + 3/3 uyum", dict(kw={"B": {"t2_thr": 50_000}}, alt=(9, 3, 9))),
                        ("1e) hisse: 100K$ eşik + 2/3 uyum", dict(kw={"B": {"s_thr": 100_000}}, alt=(9, 9, 2))),
                        ("1f) hisse: 100K$ eşik + 3/3 uyum", dict(kw={"B": {"s_thr": 100_000}}, alt=(9, 9, 3))),
                        ("2a) teknik analiz daha güçlü (0.4/0.8/1.2/1.6)", dict(kat={0: .4, 1: .8, 2: 1.2, 3: 1.6})),
                        ("2b) teknik analiz çok güçlü (0.3/0.7/1.3/1.9)", dict(kat={0: .3, 1: .7, 2: 1.3, 3: 1.9})),
                        ("3a) balina %50 büyütünce biz de ekle", dict(pp={"add": 0.5})),
                        ("3b) balina 2 katına çıkınca biz de ekle", dict(pp={"add": 1.0})),
                        ("4a) 8 işlem yeri, aynı yönde 5", dict(rp={"maxpos": 8, "same": 5})),
                        ("4b) 8 işlem yeri, aynı yönde 6", dict(rp={"maxpos": 8, "same": 6})),
                        ("5a) dev balina 5M$ (hisse 2M$)", dict(big=(5e6, 2e6))),
                        ("5b) dev balina 3M$ (hisse 1M$)", dict(big=(3e6, 1e6))),
                        ("6a) kâr koruma 1.0x", dict(pp={"be": 1.0})),
                        ("6b) kâr koruma 2.0x", dict(pp={"be": 2.0})),
                        ("6c) balina %40'a inince çık (şu an %25)", dict(pp={"exit_frac": 0.4})),
                        ("7a) 5x (karşılaştırma)", dict(lev=5)),
                    ]
                    iyi = []
                    for ad, kw_ in TEK:
                        r = KUR(ad, **kw_); rows.append(r)
                        if yaz(r) and abs(r[1][1]) <= abs(ref[1][1]) + 0.05:
                            iyi.append((ad, kw_, r))
                    print("\n-- İKİ DÖNEMDE DE İYİ OLANLARIN BİRLEŞİMİ (adım adım ekleyerek) --")
                    iyi.sort(key=lambda z: -z[2][4][0])                # gerçekçi senaryoya göre en iyiden
                    birlesik = {}
                    def birlestir(a, b):
                        c = {k: (dict(v) if isinstance(v, dict) else v) for k, v in a.items()}
                        for k, v in b.items():
                            if k in ("kw", "pp", "rp") and k in c:
                                if k == "kw" and "B" in c[k] and "B" in v:
                                    c[k] = dict(c[k]); c[k].update(v); c[k]["B"] = {**a[k]["B"], **v["B"]}
                                else:
                                    c[k] = {**c[k], **v}
                            elif k == "alt" and "alt" in c:
                                c[k] = tuple(min(x, y) for x, y in zip(c[k], v))
                            else:
                                c[k] = v
                        return c
                    best = ref; adlar = []
                    for ad, kw_, r in iyi:
                        aday = birlestir(birlesik, kw_)
                        r2 = KUR("+ " + ad, **aday)
                        tut = r2[2][0] >= best[2][0] and r2[3][0] >= best[3][0] and r2[4][0] >= best[4][0] - 1 and abs(r2[1][1]) <= abs(ref[1][1]) + 0.05
                        print(("TUTULDU " if tut else "atıldı  ") + f"{r2[0]:56} | {r2[1][0]:5.0f}$ | işlem {r2[1][2]} | düşüş %{abs(r2[1][1])*100:.0f} | ilk4 {r2[2][0]:.0f}$ | son2 {r2[3][0]:.0f}$ | gerçekçi {r2[4][0]:.0f}$ (%{r2[4][1]:.0f})", flush=True)
                        if tut:
                            birlesik, best = aday, r2; adlar.append(ad)
                    print("\nSONUÇ:", " + ".join(adlar) if adlar else "hiçbir ekleme iki dönemde de iyileştirmedi")
                    print(f"   şu anki: {ref[1][0]:.0f}$ düşüş %{abs(ref[1][1])*100:.0f} gerçekçi {ref[4][0]:.0f}$ (%{ref[4][1]:.0f}) → en iyi birleşim: {best[1][0]:.0f}$ düşüş %{abs(best[1][1])*100:.0f} gerçekçi {best[4][0]:.0f}$ (%{best[4][1]:.0f})")
                    print("   birleşim ayarları:", birlesik)
                    return

                if os.environ.get("OPT") == "8":
                    import random
                    def uyum(x, side):
                        L = side == "LONG"
                        return sum([(x["h4"] > 0) == L, (x["e50"] > x["e200"]) == L, (x["m24"] > 0) == L])
                    def mc(trs, n):                       # gerçekçi senaryo: balinaların avantajı yarıya iner
                        r = [MF * t_["ret"] * t_.get("size", 1.0) for t_ in trs]
                        if not r: return 0, 0
                        m = sum(r) / len(r); pool = [x - .5 * m for x in r]; outs = []; dur = 0
                        random.seed(7)
                        for _ in range(8000):
                            eq = pk = 100.0
                            for _ in range(n):
                                eq *= 1 + random.choice(pool); pk = max(pk, eq)
                                if eq < pk * .6: dur += 1; break
                            outs.append(eq)
                        outs.sort(); return outs[len(outs) // 2], 100 * sum(1 for o in outs if o < 100) / len(outs)
                    def SUR(ad, lev, kw, be=0.0, big=False, ta_f=None, ta_s=None):
                        global LEV
                        LEV = lev; P["be"] = be
                        trs = build(**B, **kw) + (bigev() if big else [])
                        out = []
                        for t_ in trs:
                            x = ta(t_)
                            if ta_f and x is not None and not ta_f(t_, x): continue
                            if ta_s and x is not None: t_ = dict(t_, size=t_.get("size", 1.0) * ta_s(t_, x))
                            out.append(t_)
                        f = runp(out); a_ = runp(out, end=T4); b_ = runp(out, start=T4); g = mc(out, f[2])
                        P["be"] = 0.0; LEV = 5
                        return (ad, f, a_, b_, g)
                    K3 = dict(coin_k="blok", conv=True, opp=1.0, conv_m=(0.5, 1.6))
                    MACD = lambda t_, x: (x["h4"] > 0) == (t_["side"] == "LONG")
                    SK = {0: 0.6, 1: 0.85, 2: 1.15, 3: 1.4}
                    rows = [
                        SUR("1) İLK VIP SÜRÜMÜ (10 Aralık, 5x)", 5, {}),
                        SUR("2) 11 ARALIK (5x, coin karnesi, inanç)", 5, dict(coin_k="blok", conv=True)),
                        SUR("3) ŞİMDİKİ (6x, ters balina, 10M, kâr koruma)", 6, K3, 1.5, True),
                        SUR("4) şimdiki + MACD uyumu boyut (1.3/0.7)", 6, K3, 1.5, True, ta_s=lambda t_, x: 1.3 if MACD(t_, x) else 0.7),
                        SUR("5) şimdiki + sadece MACD uyumluysa gir", 6, K3, 1.5, True, ta_f=MACD),
                        SUR("6) şimdiki + trend puanı boyut (0.6→1.4)", 6, K3, 1.5, True, ta_s=lambda t_, x: SK[uyum(x, t_["side"])]),
                        SUR("7) şimdiki + en az 2/3 gösterge uyumlu", 6, K3, 1.5, True, ta_f=lambda t_, x: uyum(x, t_["side"]) >= 2),
                        SUR("8) şimdiki + hiç uyum yoksa girme (0/3)", 6, K3, 1.5, True, ta_f=lambda t_, x: uyum(x, t_["side"]) >= 1),
                        SUR("9) 8 + trend puanı boyut", 6, K3, 1.5, True, ta_f=lambda t_, x: uyum(x, t_["side"]) >= 1, ta_s=lambda t_, x: SK[uyum(x, t_["side"])]),
                        SUR("10) 5x + trend puanı boyut", 5, K3, 1.5, True, ta_s=lambda t_, x: SK[uyum(x, t_["side"])]),
                        SUR("11) 4x + trend puanı boyut", 4, K3, 1.5, True, ta_s=lambda t_, x: SK[uyum(x, t_["side"])]),
                        SUR("12) 5x + MACD uyumu boyut", 5, K3, 1.5, True, ta_s=lambda t_, x: 1.3 if MACD(t_, x) else 0.7),
                    ]
                    ref = rows[2]
                    print("\n==================== BÜTÜN SÜRÜMLER (aynı 6 ay, aynı balinalar) ====================")
                    print("✓ = hem ilk 4 ayda hem son 2 ayda şimdikinden iyi | gerçekçi = balinaların avantajı yarıya inerse ortalama sonuç")
                    print(f"{'sürüm':46} | {'6 ay':>6} | işlem | kazanan | düşüş | {'ilk 4 ay':>8} | {'son 2 ay':>8} | gerçekçi (zarar ihtimali)")
                    for ad, f, a_, b_, g in rows:
                        ok = a_[0] > ref[2][0] and b_[0] > ref[3][0]
                        print(f"{'✓ ' if ok else '  '}{ad:44} | {f[0]:5.0f}$ | {f[2]:5} | %{f[3]*100:5.0f}  | %{abs(f[1])*100:4.0f} | {a_[0]:7.0f}$ | {b_[0]:7.0f}$ | {g[0]:5.0f}$ (%{g[1]:.0f})")
                    return
                LEV = 6; P["be"] = 1.5
                base_trs = build(**B, coin_k="blok", conv=True, opp=1.0, conv_m=(0.5, 1.6)) + bigev()
                for tr in base_trs:
                    tr["ta"] = ta(tr)
                def satir(ad, trs, ref=None):
                    f = runp(trs); a_ = runp(trs, end=T4); b_ = runp(trs, start=T4)
                    ok = ref and a_[0] > ref[1][0] and b_[0] > ref[2][0]
                    print(f"{'✓ ' if ok else '  '}{ad:58} | 6 ay {f[0]:6.0f}$ | işlem {f[2]:3} | kazanan %{f[3]*100:3.0f} | düşüş %{abs(f[1])*100:3.0f} || ilk 4 ay {a_[0]:5.0f}$ | son 2 ay {b_[0]:5.0f}$", flush=True)
                    return (f, a_, b_)
                print("\n==================== ŞİMDİKİ DÜZEN vs TEKNİK ANALİZ ====================")
                print("(✓ = hem ilk 4 ayda hem son 2 ayda şimdiki düzenden iyi)")
                ref = satir("ŞİMDİKİ DÜZEN (balina kuralları, 6x, kâr koruma)", base_trs)
                yok = sum(1 for t_ in base_trs if t_["ta"] is None)
                print(f"   ({len(base_trs)} aday işlem, {yok} tanesinde yeterli mum geçmişi yok → filtreden geçmiş sayılır)")
                print("\n-- FİLTRE: uymayan işleme girme --")
                SON = {}
                for ad, fn in FILT.items():
                    trs = [t_ for t_ in base_trs if t_["ta"] is None or fn(t_, t_["ta"])]
                    SON[ad] = satir(ad, trs, ref)
                print("\n-- BOYUT: uyumluysa 1.3x büyük, uyumsuzsa 0.7x küçük gir --")
                for ad, fn in FILT.items():
                    trs = [dict(t_, size=t_.get("size", 1.0) * ((1.3 if fn(t_, t_["ta"]) else 0.7) if t_["ta"] else 1.0)) for t_ in base_trs]
                    satir(ad, trs, ref)
                print("\n-- Göstergeye göre kazanma oranı (şimdiki düzenin işlemleri, filtre olmadan) --")
                for ad, fn in FILT.items():
                    u = [t_ for t_ in base_trs if t_["ta"] and fn(t_, t_["ta"])]; d_ = [t_ for t_ in base_trs if t_["ta"] and not fn(t_, t_["ta"])]
                    av = lambda xs: sum(x["ret"] for x in xs) / len(xs) * 100 if xs else 0
                    print(f"   {ad:58} | uyumlu {len(u):3} işlem, ort. %{av(u):+5.1f}, kazanan %{100*sum(1 for x in u if x['ret']>0)/max(1,len(u)):3.0f} | uyumsuz {len(d_):3} işlem, ort. %{av(d_):+5.1f}, kazanan %{100*sum(1 for x in d_ if x['ret']>0)/max(1,len(d_)):3.0f}")
                LEV = 5
                return
            if os.environ.get("OPT") in ("3", "6"):
                import random
                if os.environ.get("OPT") == "6":
                    P["be"] = 1.5                                   # kârı koruyan stop
                LEV = 6
                trs = build(**B, coin_k="blok", conv=True, opp=1.0, conv_m=(0.5, 1.6)) + bigev()
                f = runp(trs)
                LEV = 5
                print(f"YENİ BOT (6x) gerçek 6 ay: 100$ → {f[0]:.0f}$, işlem {f[2]}, kazanan %{f[3]*100:.0f}, en büyük düşüş %{abs(f[1])*100:.0f}")
                r = [MF * t["ret"] * t.get("size", 1.0) for t in trs]
                m = sum(r) / len(r); n = f[2]
                print(f"işlem başına ortalama bakiye getirisi %{m*100:.2f}")
                random.seed(11)
                for ad, h in (("EN İYİ: testteki kalite aynen devam eder", 0.0),
                              ("EN GERÇEKÇİ: balinaların avantajı yarıya iner", 0.5),
                              ("EN KÖTÜ: balinaların avantajı tamamen kaybolur", 1.0)):
                    pool = [x - h * m for x in r]
                    outs, dds, dur = [], [], 0
                    for _ in range(20000):
                        eq = pk = 100.0; md = 0.0
                        for _ in range(n):
                            eq *= 1 + random.choice(pool); pk = max(pk, eq); md = min(md, eq / pk - 1)
                            if eq < pk * 0.6:
                                dur += 1; break
                        outs.append(eq); dds.append(md)
                    outs.sort(); dds.sort()
                    q = lambda p: outs[int(p * len(outs))]
                    print(f"\n== {ad}")
                    print(f"   6 ay sonu: kötü şans {q(0.10):.0f}$ | ORTALAMA {q(0.5):.0f}$ | iyi şans {q(0.90):.0f}$")
                    print(f"   zararla bitme ihtimali %{100*sum(1 for x in outs if x < 100)/len(outs):.0f} | bot %40 korumasında durma ihtimali %{100*dur/len(outs):.0f} | ortalama en büyük düşüş %{abs(dds[len(dds)//2])*100:.0f}")
                return
            if os.environ.get("OPT") == "4":
                import random
                def mc(trs, f, ad):
                    r = [MF * t["ret"] * t.get("size", 1.0) for t in trs]; m = sum(r) / len(r); n = f[2]
                    print(f"\n######## {ad}")
                    print(f"   GERÇEK 6 AY: 100$ → {f[0]:.0f}$ | işlem {f[2]} | kazanan %{f[3]*100:.0f} | en büyük düşüş %{abs(f[1])*100:.0f}")
                    for sad, h in (("EN İYİ", 0.0), ("EN GERÇEKÇİ", 0.5), ("EN KÖTÜ", 1.0)):
                        random.seed(11); pool = [x - h * m for x in r]; outs, dur = [], 0
                        for _ in range(20000):
                            eq = pk = 100.0
                            for _ in range(n):
                                eq *= 1 + random.choice(pool); pk = max(pk, eq)
                                if eq < pk * 0.6: dur += 1; break
                            outs.append(eq)
                        outs.sort(); q = lambda p_: outs[int(p_ * len(outs))]
                        print(f"   {sad:12}: ortalama {q(0.5):.0f}$ (kötü şans {q(0.10):.0f}$ – iyi şans {q(0.90):.0f}$) | zararla bitme %{100*sum(1 for x in outs if x < 100)/len(outs):.0f} | %40 korumada durma %{100*dur/len(outs):.0f}")
                LEV = 5
                t_old = build(**B, coin_k="blok", conv=True)
                f_old = runp(t_old); mc(t_old, f_old, "ÖNCEKİ SÜRÜM: 5x, inanç 0.6/1.4, ters balina filtresi YOK, 10M kuralı YOK")
                LEV = 6
                t_new = build(**B, coin_k="blok", conv=True, opp=1.0, conv_m=(0.5, 1.6)) + bigev()
                f_new = runp(t_new); mc(t_new, f_new, "ŞİMDİKİ SÜRÜM: 6x, inanç 0.5/1.6, ters balina filtresi, 10M/5M kuralı")
                for ad_, rp_ in (("ilk 4 ay", {"end": T4}), ("son 2 ay", {"start": T4})):
                    LEV = 5; o_ = runp(t_old, **rp_); LEV = 6; n_ = runp(t_new, **rp_)
                    print(f"   {ad_}: önceki {o_[0]:.0f}$ (düşüş %{abs(o_[1])*100:.0f}) | şimdiki {n_[0]:.0f}$ (düşüş %{abs(n_[1])*100:.0f})")
                LEV = 5
                return
            if os.environ.get("OPT") == "5":
                K = dict(kw={"opp": 1.0, "conv_m": (0.5, 1.6)}, big=True, lev=6)
                dene("ŞİMDİKİ BOT (6x, kârı koruyan stop YOK)", **K)
                for be in (0.5, 1.0, 1.5, 2.0, 3.0):
                    dene(f"kâr stop mesafesinin {be}x'i olunca stop girişe", pp={"be": be}, **K)
                for be, tr in ((1.0, 1.0), (1.5, 1.0), (2.0, 1.0), (2.0, 1.5), (3.0, 1.5)):
                    dene(f"{be}x kârda takip eden stop ({tr}x geride)", pp={"be": be, "trail": tr}, **K)
                base = res[0]
                print("\n== İKİ DÖNEMDE DE ŞİMDİKİ BOTU GEÇENLER:")
                for ad, f, a_, b_ in res[1:]:
                    if a_[0] > base[2][0] and b_[0] > base[3][0]:
                        print(f"   ✓ {ad}: 6 ay {base[1][0]:.0f}$ → {f[0]:.0f}$ | ilk 4 ay {base[2][0]:.0f}→{a_[0]:.0f} | son 2 ay {base[3][0]:.0f}→{b_[0]:.0f} | düşüş %{abs(f[1])*100:.0f}")
                return
            if os.environ.get("OPT") == "2":
                dene("A) ters balina filtresi + 10M kuralı", kw={"opp": 1.0}, big=True)
                dene("B) A + inanç 0.5x/1.6x", kw={"opp": 1.0, "conv_m": (0.5, 1.6)}, big=True)
                dene("C) B + işlem başı %120 marjin", kw={"opp": 1.0, "conv_m": (0.5, 1.6)}, big=True, rp={"mfs": 1.2})
                dene("D) B + 6x", kw={"opp": 1.0, "conv_m": (0.5, 1.6)}, big=True, lev=6)
                dene("E) ters balina filtresi 2x + 10M", kw={"opp": 2.0}, big=True)
                dene("F) ters balina filtresi 0.5x + 10M", kw={"opp": 0.5}, big=True)
                return
            print("-- çıkış"); dene("balina %50'ye inince kapat", pp={"exit_frac": 0.5}); dene("balina ilk azaltmada hepsini kapat", pp={"exit_frac": 0.99}); dene("balina %10'a inince kapat", pp={"exit_frac": 0.10})
            dene("en fazla 24 saat tut", pp={"max_hold_h": 24}); dene("en fazla 72 saat tut", pp={"max_hold_h": 72}); dene("en fazla 7 gün tut", pp={"max_hold_h": 168})
            print("-- stop"); dene("stop daha yakın (kayıp %4)", pp={"stop_k": 0.67}); dene("stop daha uzak (kayıp %8)", pp={"stop_k": 1.33}); dene("stop çok uzak (kayıp %10)", pp={"stop_k": 1.67})
            print("-- kaldıraç"); dene("4x", lev=4); dene("6x", lev=6); dene("7x", lev=7)
            print("-- pozisyon sayısı / büyüklük"); dene("en fazla 8 işlem, %80 marjin", rp={"maxpos": 8, "mfs": 0.8, "same": 6}); dene("en fazla 4 işlem, %130 marjin", rp={"maxpos": 4, "mfs": 1.3, "same": 3})
            dene("aynı yönde sınır yok (6)", rp={"same": 6}); dene("işlem başı %120 marjin", rp={"mfs": 1.2})
            print("-- karne"); dene("karne penceresi 14 gün", kw={"kwin": 14}); dene("karne penceresi 60 gün", kw={"kwin": 60})
            print("-- inanç"); dene("inanç 0.5x / 1.6x", kw={"conv_m": (0.5, 1.6)}); dene("inanç eşikleri %3 / %15", kw={"conv_t": (0.03, 0.15)}); dene("inanç eşikleri %10 / %30", kw={"conv_t": (0.10, 0.30)})
            print("-- filtreler"); dene("başka balinalar tersteyse (1x) girme", kw={"opp": 1.0}); dene("başka balinalar tersteyse (3x) girme", kw={"opp": 3.0})
            dene("kriptoda da hafta sonu girme", kw={"kr_hs": True})
            print("-- ekleme"); dene("balina %50 büyütünce biz de ekle", pp={"add": 0.5}); dene("balina 2 katına çıkınca ekle", pp={"add": 1.0})
            print("-- büyük işlem"); dene("+ 10M$/5M$ tek sefer kuralı", big=True)
            base = res[0]
            print("\n== İKİ DÖNEMDE DE ŞU ANKİ BOTU GEÇEN ve düşüşü artırmayanlar:")
            for ad, f, a, b_ in res[1:]:
                if a[0] > base[2][0] and b_[0] > base[3][0] and f[1] >= base[1][1] - 0.02:
                    print(f"   ✓ {ad}: 6 ay {base[1][0]:.0f}$ → {f[0]:.0f}$ | ilk 4 ay {base[2][0]:.0f}→{a[0]:.0f} | son 2 ay {base[3][0]:.0f}→{b_[0]:.0f} | düşüş %{f[1]*100:.0f}")
            return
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
