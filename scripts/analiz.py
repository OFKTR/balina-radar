#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GERİYE DÖNÜK ANALİZ: balina çoğunluğunun "evresi" fiyatı tahmin ediyor mu?

Takip edilen balinaların son 30 günlük bütün işlemlerinden saat saat pozisyonları yeniden kurar.
Her coin ve her saat için:
  - çoğunluk hangi tarafta (kişi ve para), oran (ör. 5-1)
  - taze pay: çoğunluk parasının son 48 saatte açılmış/büyütülmüş kısmı
  - yorgunluk: çoğunluğun parası son 72 saatin zirvesinden ne kadar düştü (kâr alma)
  - azınlıkta yeni girenler: son 24 saatte ters yöne yeni pozisyon açan balina sayısı
Sinyal türleri ve sonraki 4/24/48 saatte fiyatın o yönde gidip gitmediği ölçülür.

UYARI: Balinalar bugün, son 30 gündeki başarılarına bakılarak seçildi. Bu yüzden "balinayı takip et"
sonuçları olduğundan iyi çıkar (seçim yanlılığı). Asıl bakılacak şey sinyal türlerinin BİRBİRİNE göre farkı.
"""
import json, os, sys, time, math, urllib.request, collections

INFO = "https://api.hyperliquid.xyz/info"
H = 3600_000
DAY = 24 * H


def post(p, timeout=60):
    for i in range(4):
        try:
            r = urllib.request.Request(INFO, data=json.dumps(p).encode(), headers={"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(r, timeout=timeout).read())
        except Exception as e:
            if i == 3:
                raise
            time.sleep(3 + 4 * i)


def all_fills(addr, start):
    out, t = [], start
    for _ in range(15):
        f = post({"type": "userFillsByTime", "user": addr, "startTime": t, "aggregateByTime": True})
        if not f:
            break
        f.sort(key=lambda x: x["time"])
        out += f
        if len(f) < 2000:
            break
        t = f[-1]["time"] + 1
        time.sleep(2)
    seen, res = set(), []
    for x in out:
        k = (x["time"], x["coin"], x.get("tid"), x["sz"], x["px"])
        if k not in seen:
            seen.add(k); res.append(x)
    return sorted(res, key=lambda x: x["time"])


def main():
    data = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "data.json"))
    whales = [w["addr"] for w in data["whales"]]
    now = int(time.time() * 1000) // H * H
    start = now - 30 * DAY
    print(f"{len(whales)} balina, {time.strftime('%Y-%m-%d', time.gmtime(start/1000))} → bugün")

    # 1) her balinanın coin bazında pozisyon zaman çizelgesi: [(t, signed_size)]
    tl = collections.defaultdict(dict)          # coin -> addr -> [(t, size)]
    activity = collections.Counter()
    for i, a in enumerate(whales):
        try:
            fills = all_fills(a, start)
        except Exception as e:
            print("  ! işlem geçmişi alınamadı", a[:8], e); continue
        per = collections.defaultdict(list)
        for f in fills:
            c = f["coin"]
            if c.startswith("@") or ":" in c:
                continue
            sz = float(f["sz"]) * (1 if f["side"] == "B" else -1)
            st = float(f.get("startPosition") or 0)
            if not per[c]:
                per[c].append((start, st))                 # pencere başındaki pozisyon
            per[c].append((f["time"], st + sz))
            activity[c] += abs(sz) * float(f["px"])
        for c, v in per.items():
            tl[c][a] = v
        print(f"  {i+1}/{len(whales)} {a[:8]}… {len(fills)} işlem, {len(per)} coin")
        time.sleep(1.5)

    coins = [c for c, _ in activity.most_common(25)]
    print("en aktif coinler:", coins)

    # 2) saatlik kapanış fiyatları
    hours = list(range(start, now + 1, H))
    px = {}
    for c in coins:
        try:
            cs = post({"type": "candleSnapshot", "req": {"coin": c, "interval": "1h", "startTime": start - H, "endTime": now + H}})
            m = {int(x["t"]) // H * H: float(x["c"]) for x in cs}
            last, arr = None, []
            for h in hours:
                last = m.get(h, last); arr.append(last)
            px[c] = arr
        except Exception as e:
            print("  ! fiyat yok", c, e)
        time.sleep(0.6)

    # 3) saat saat durum ve sinyaller
    events = collections.defaultdict(list)       # tür -> [(coin, saat_idx, yön)]
    last_fire = {}
    MIN_USD = 50_000

    def size_at(seq, t):
        s = 0.0
        for tt, v in seq:
            if tt <= t:
                s = v
            else:
                break
        return s

    for c in coins:
        if c not in px:
            continue
        P = px[c]
        whale_seqs = tl[c]
        hist_side_usd = []                     # [(L$, S$)] saatlik
        open_since = {}                        # addr -> (yön, açılış saati)
        for hi, h in enumerate(hours):
            p = P[hi]
            if not p:
                hist_side_usd.append((0, 0)); continue
            L = S = 0.0; Ln = Sn = 0
            sizes = {}
            for a, seq in whale_seqs.items():
                s = size_at(seq, h)
                usd = s * p
                sizes[a] = usd
                d = 1 if usd > MIN_USD else -1 if usd < -MIN_USD else 0
                prev = open_since.get(a)
                if d == 0:
                    open_since.pop(a, None)
                elif not prev or prev[0] != d:
                    open_since[a] = (d, h if hi > 0 else start - 30 * DAY)   # pencere başında açık olan = eski
                if d > 0: L += usd; Ln += 1
                elif d < 0: S += -usd; Sn += 1
            hist_side_usd.append((L, S))
            if hi < 72 or hi + 48 >= len(hours):
                continue
            tot = L + S
            if tot < 1_000_000 or (Ln + Sn) < 3:
                continue
            M = 1 if L >= S else -1
            Mn, mn = (Ln, Sn) if M > 0 else (Sn, Ln)
            Mus = L if M > 0 else S
            dom = Mus / tot
            # taze pay: çoğunluk parasının son 48 saatte açılan pozisyonlardan gelen kısmı
            fresh = sum(abs(sizes[a]) for a, (d, t0) in open_since.items() if d == M and h - t0 <= 48 * H)
            fresh_share = fresh / Mus if Mus else 0
            # büyüme/yorgunluk: çoğunluk parası 24 saat öncesine ve 72 saatin zirvesine göre
            side_hist = [(x[0] if M > 0 else x[1]) for x in hist_side_usd[hi - 72:hi + 1]]
            peak72 = max(side_hist) or 1
            prev24 = side_hist[-25] or 1
            growth24 = Mus / prev24 - 1
            drawdown = Mus / peak72 - 1                    # 0 = zirvede, -0.3 = %30 azalttılar
            # azınlıkta yeni girenler (son 24 saat)
            new_min = [a for a, (d, t0) in open_since.items() if d == -M and h - t0 <= 24 * H]
            new_min_usd = sum(abs(sizes[a]) for a in new_min)
            # fiyat 72 saatte çoğunluk yönünde ne kadar gitti
            p72 = P[hi - 72]
            run72 = (p / p72 - 1) * M if p72 else 0

            def fire(kind, direction):
                k = (kind, c)
                if hi - last_fire.get(k, -999) >= 24:     # aynı coin/tür için 24 saatte bir
                    last_fire[k] = hi
                    events[kind].append((c, hi, direction))

            ratio_ok = Mn >= 3 and Mn >= 2.5 * max(mn, 0.4) and dom >= 0.7
            if ratio_ok:
                fire("A_sadece_cogunluk", M)
                if fresh_share >= 0.3 or growth24 >= 0.15:
                    fire("B_taze_cogunluk", M)
                if drawdown <= -0.25 and growth24 < 0:
                    fire("C_yorgun_cogunluk_(cogunluk_yonu)", M)
            if drawdown <= -0.25 and len(new_min) >= 2 and new_min_usd >= 500_000:
                fire("D_donus_(azinlik_yonu)", -M)
            if drawdown <= -0.25 and run72 > 0.03:
                fire("E_kar_alan_cogunluk_+fiyat_gitmis_(cogunluk_yonu)", M)

    # 4) sonuçlar
    print("\n================ SONUÇLAR ================")
    print("tür | olay | 4s isabet/ort | 24s isabet/ort | 48s isabet/ort")
    out = {}
    for kind in sorted(events):
        row = {"n": len(events[kind])}
        for hh in (4, 24, 48):
            rs = []
            for c, hi, d in events[kind]:
                a, b = px[c][hi], px[c][hi + hh]
                if a and b:
                    rs.append((b / a - 1) * d * 100)
            if rs:
                row[hh] = (round(sum(1 for r in rs if r > 0) / len(rs) * 100), round(sum(rs) / len(rs), 2),
                           round(sorted(rs)[len(rs) // 2], 2))
        out[kind] = row
        print(f"{kind} | {row['n']} | " + " | ".join(
            f"%{row[h][0]} / {row[h][1]:+.2f}% (medyan {row[h][2]:+.2f})" if h in row else "-" for h in (4, 24, 48)))
    # coin bazında rastgele yön (karşılaştırma)
    base = []
    for c in px:
        P = px[c]
        for hi in range(72, len(hours) - 48, 24):
            if P[hi] and P[hi + 24]:
                base.append((P[hi + 24] / P[hi] - 1) * 100)
    if base:
        up = sum(1 for r in base if r > 0) / len(base) * 100
        print(f"karşılaştırma: aynı coinlerde rastgele bir günde fiyatın yükselme oranı %{up:.0f}, ort {sum(base)/len(base):+.2f}%")
    json.dump(out, open("analiz_sonuc.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
