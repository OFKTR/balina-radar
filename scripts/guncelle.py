#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BALİNA RADARI - veri toplayıcı
GitHub Actions 10 dakikada bir çalıştırır. İşlem YAPMAZ, sadece gösterir.

1) Hyperliquid liderlik tablosundan en başarılı 20 büyük hesabı seçer
2) Hepsinin açık pozisyonlarını ve son işlemlerini çeker
3) Balinaların en çok para koyduğu 20 coin için long/short özetini çıkarır
4) site/data.json dosyasını yazar (web sayfası bunu okur)
"""
import json, os, time, urllib.request, traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(ROOT, "state")
SITE_DIR = os.path.join(ROOT, "site")
STATE_FILE = os.path.join(STATE_DIR, "state.json")
BACKUP_DATA = os.path.join(STATE_DIR, "son_data.json")
OUT_FILE = os.path.join(SITE_DIR, "data.json")

INFO_URL = "https://api.hyperliquid.xyz/info"
LEADERBOARD_URL = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"

CONFIG = {
    "WHALE_COUNT": 20,               # takip edilen balina sayısı
    "COIN_COUNT": 20,                # gösterilen coin sayısı
    "ALWAYS_COINS": ["BTC", "ETH", "SOL"],   # her zaman listede olsun
    "WHALE_REFRESH_HOURS": 6,        # balina listesi kaç saatte bir yenilensin
    "MIN_ACCOUNT_VALUE": 1_000_000,  # en az 1M$ hesap
    "MIN_ALLTIME_PNL": 1_000_000,    # tüm zamanlarda en az 1M$ kâr
    "MAX_MONTH_ROI": 2.0,            # aylık +%200 üstü şanslı kumarbaz, alma
    "MIN_WEEK_ROI": -0.10,           # son haftada %10'dan fazla kaybetmesin
    "MAX_VOLUME_RATIO": 150,         # piyasa yapıcı botları ele
    "MANUAL_WHALES": [],             # elle eklemek istediğin adresler
    "MIN_NEWS_USD": 250_000,         # bundan küçük işlemleri haberlerde gösterme
    "BIG_NEWS_USD": 5_000_000,       # bundan büyükler 🚨 ile işaretlenir
    "SHIFT_NEWS_POINTS": 15,         # bir coinde long oranı 1 saatte bu kadar puan değişirse haber yap
    "NEWS_KEEP_DAYS": 7,
}
_cfg = os.path.join(ROOT, "ayarlar.json")
if os.path.exists(_cfg):
    with open(_cfg, encoding="utf-8") as f:
        CONFIG.update(json.load(f))
C = CONFIG


# ------------------------------------------------------------ API
def post_info(payload, timeout=30):
    req = urllib.request.Request(INFO_URL, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "balina-radari"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 + attempt * 3)


def get_json(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": "balina-radari"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# ------------------------------------------------------------ yardımcılar
def now_ms():
    return int(time.time() * 1000)


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"whales": [], "whales_updated": 0, "last_fill": {}, "news": [], "hist": {}, "prev_pct": {}}


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


# ------------------------------------------------------------ balina seçimi
def pick_whales():
    data = get_json(LEADERBOARD_URL)
    rows = data.get("leaderboardRows", data if isinstance(data, list) else [])
    cands = []
    for r in rows:
        try:
            av = float(r["accountValue"])
            wp = {k: v for k, v in r["windowPerformances"]}
            m, w, a = wp["month"], wp["week"], wp["allTime"]
            mp, mr, mv = float(m["pnl"]), float(m["roi"]), float(m.get("vlm", 0))
            wr, ap = float(w["roi"]), float(a["pnl"])
        except Exception:
            continue
        if av < C["MIN_ACCOUNT_VALUE"] or ap < C["MIN_ALLTIME_PNL"]:
            continue
        if mp <= 0 or mr > C["MAX_MONTH_ROI"] or wr < C["MIN_WEEK_ROI"]:
            continue
        if mv <= 0 or mv / av > C["MAX_VOLUME_RATIO"]:
            continue
        score = mr * 0.6 + wr * 0.3 + min(ap / av, 5) * 0.02
        cands.append({"addr": r["ethAddress"].lower(), "name": r.get("displayName") or "",
                      "av": av, "month_roi": mr, "week_roi": wr, "month_pnl": mp,
                      "alltime_pnl": ap, "score": score})
    cands.sort(key=lambda x: -x["score"])
    chosen = cands[:C["WHALE_COUNT"]]
    have = {c["addr"] for c in chosen}
    for addr in C["MANUAL_WHALES"]:
        if addr.lower() not in have:
            chosen.append({"addr": addr.lower(), "name": "elle eklendi", "av": 0, "month_roi": 0,
                           "week_roi": 0, "month_pnl": 0, "alltime_pnl": 0, "score": 0})
    return chosen, len(cands)


# ------------------------------------------------------------ haberler
DIR_TR = {
    "Open Long": ("LONG", "open"), "Close Long": ("LONG", "close"),
    "Open Short": ("SHORT", "open"), "Close Short": ("SHORT", "close"),
    "Long > Short": ("SHORT", "flip"), "Short > Long": ("LONG", "flip"),
}


def fills_to_news(whale, rank, fills, major=None):
    """Aynı balinanın aynı coindeki aynı yöndeki işlemlerini tek habere toplar."""
    groups = {}
    for f in sorted(fills, key=lambda x: x["time"]):
        if f.get("coin", "").startswith("@") or f.get("dir") not in DIR_TR:
            continue
        key = (f["coin"], f["dir"])
        sz = float(f["sz"]) * (1 if f["side"] == "B" else -1)
        g = groups.setdefault(key, {"t": f["time"], "t_last": f["time"], "usd": 0.0, "sz": 0.0,
                                    "pnl": 0.0, "start": float(f.get("startPosition") or 0), "end": 0.0})
        px = float(f["px"])
        g["usd"] += abs(sz) * px
        g["sz"] += abs(sz)
        g["pnl"] += float(f.get("closedPnl") or 0)
        g["t_last"] = f["time"]
        g["end"] = float(f.get("startPosition") or 0) + sz
    out = []
    for (coin, d), g in groups.items():
        if g["usd"] < C["MIN_NEWS_USD"]:
            continue
        side, kind = DIR_TR[d]
        if kind == "open":
            verb = f"{side} AÇTI" if abs(g["start"]) < 1e-12 else f"{side} pozisyonunu BÜYÜTTÜ"
        elif kind == "close":
            verb = f"{side} pozisyonunu KAPATTI" if abs(g["end"]) < 1e-9 else f"{side} pozisyonunu KÜÇÜLTTÜ"
        else:
            verb = f"YÖN DEĞİŞTİRDİ → {side}"
        out.append({"t": g["t_last"], "type": "islem", "addr": whale["addr"], "rank": rank, "coin": coin,
                    "side": side, "kind": kind, "verb": verb, "usd": round(g["usd"]),
                    "px": g["usd"] / g["sz"] if g["sz"] else 0, "pnl": round(g["pnl"]),
                    "big": g["usd"] >= C["BIG_NEWS_USD"],
                    # balinanın ana yönünün tersine açılan işlem = büyük ihtimalle hedge
                    "hedge": bool(major) and kind in ("open", "flip") and side != major})
    return out


# ------------------------------------------------------------ geçmiş (24 saatlik değişim için)
def add_hist(hist, coin, ts, pct, lu, su):
    h = hist.setdefault(coin, [])
    h.append([ts, round(pct, 1), round(lu), round(su)])
    day, week = ts - 86400_000, ts - 7 * 86400_000
    kept, last_hour = [], None
    for p in h:
        if p[0] < week:
            continue
        if p[0] < day:                        # 24 saatten eski: saatte bir nokta yeter
            hr = p[0] // 3600_000
            if hr == last_hour:
                continue
            last_hour = hr
        kept.append(p)
    hist[coin] = kept


def pct_at(hist, coin, ts_target):
    h = hist.get(coin) or []
    best = None
    for p in h:
        if p[0] <= ts_target:
            best = p
    if best is None or ts_target - best[0] > 3 * 3600_000:
        return None
    return best[1]


# ------------------------------------------------------------ ana iş
def run():
    st = load_state()
    errors = []
    t0 = now_ms()

    # 1) balina listesi
    if (time.time() - st.get("whales_updated", 0) > C["WHALE_REFRESH_HOURS"] * 3600
            or len(st["whales"]) < min(C["WHALE_COUNT"], 1)):
        try:
            whales, n = pick_whales()
            if whales:
                old = {w["addr"] for w in st["whales"]}
                for i, w in enumerate(whales, 1):
                    if old and w["addr"] not in old:
                        st["news"].append({"t": t0, "type": "sistem", "rank": i, "addr": w["addr"],
                                           "verb": f"Listeye yeni balina girdi (aylık %{w['month_roi']*100:+.0f}, hesap ${w['av']/1e6:.1f}M)"})
                st["whales"] = whales
                st["whales_updated"] = time.time()
                st["candidates"] = n
        except Exception as e:
            errors.append(f"liderlik tablosu alınamadı: {e}")
    whales = st["whales"]
    if not whales:
        raise RuntimeError("Balina listesi boş: " + "; ".join(errors))

    # 2) fiyatlar
    mids = {k: float(v) for k, v in post_info({"type": "allMids"}).items() if not k.startswith("@")}

    # 3) her balinanın pozisyonu + son işlemleri
    wout = []
    for rank, w in enumerate(whales, 1):
        addr = w["addr"]
        try:
            d = post_info({"type": "clearinghouseState", "user": addr})
        except Exception as e:
            errors.append(f"{addr[:8]} pozisyon: {e}")
            continue
        av = float(d.get("marginSummary", {}).get("accountValue", 0) or 0)
        pos = []
        for ap in d.get("assetPositions", []):
            p = ap.get("position", {})
            szi = float(p.get("szi") or 0)
            if not szi:
                continue
            coin = p["coin"]
            px = mids.get(coin) or float(p.get("entryPx") or 0)
            pos.append({"coin": coin, "side": "LONG" if szi > 0 else "SHORT",
                        "usd": round(abs(szi) * px), "entry": float(p.get("entryPx") or 0),
                        "upnl": round(float(p.get("unrealizedPnl") or 0)),
                        "lev": (p.get("leverage") or {}).get("value"),
                        "liq": float(p["liquidationPx"]) if p.get("liquidationPx") else None})
        pos.sort(key=lambda x: -x["usd"])
        # ---- hedge analizi: ana yönün tersindeki pozisyonlar sigorta sayılır
        L = sum(p["usd"] for p in pos if p["side"] == "LONG")
        S = sum(p["usd"] for p in pos if p["side"] == "SHORT")
        hr = min(L, S) / max(L, S) if max(L, S) else 0.0       # 0 = tek yön, 1 = tam hedge
        major = "LONG" if L > S else "SHORT" if S > L else None
        for p in pos:
            if major is None:
                p["hedge"], p["dir"] = p["usd"], 0
            elif p["side"] == major:
                p["hedge"], p["dir"] = round(p["usd"] * hr), round(p["usd"] * (1 - hr))
            else:
                p["hedge"], p["dir"] = p["usd"], 0
            p["is_hedge"] = p["side"] != major
        if not pos:
            htype = "Pozisyon yok"
        elif hr >= 0.8:
            htype = "Tam hedge"
        elif hr >= 0.3:
            htype = "Kısmi hedge"
        else:
            htype = "Tek yönlü"
        # işlemler
        since = st["last_fill"].get(addr) or (t0 - 24 * 3600_000)
        try:
            fills = post_info({"type": "userFillsByTime", "user": addr, "startTime": int(since) + 1,
                               "aggregateByTime": True})
            if isinstance(fills, list) and fills:
                st["news"].extend(fills_to_news(w, rank, fills, major))
                st["last_fill"][addr] = max(f["time"] for f in fills)
            elif not st["last_fill"].get(addr):
                st["last_fill"][addr] = t0
        except Exception as e:
            errors.append(f"{addr[:8]} işlemler: {e}")
        wout.append({**{k: w[k] for k in ("addr", "name", "month_roi", "week_roi", "month_pnl", "alltime_pnl")},
                     "rank": rank, "av": round(av or w["av"]), "pos": pos,
                     "long_usd": L, "short_usd": S, "hedge_ratio": round(hr, 3), "major": major,
                     "hedge_type": htype, "net_pct": round((L - S) / (L + S) * 100, 1) if L + S else 0,
                     "exposure": round(sum(p["usd"] for p in pos) / av, 2) if av else 0})
        time.sleep(0.15)

    # 4) coin özeti
    agg = {}
    for w in wout:
        for p in w["pos"]:
            a = agg.setdefault(p["coin"], {"long_n": 0, "short_n": 0, "long_usd": 0, "short_usd": 0,
                                           "long_ew": 0.0, "short_ew": 0.0, "long_upnl": 0, "short_upnl": 0,
                                           "dir_long": 0, "dir_short": 0, "hedge_long": 0, "hedge_short": 0,
                                           "who": []})
            k = "long" if p["side"] == "LONG" else "short"
            a[k + "_n"] += 1
            a[k + "_usd"] += p["usd"]
            a[k + "_ew"] += p["usd"] * p["entry"]
            a[k + "_upnl"] += p["upnl"]
            a["dir_" + k] += p["dir"]
            a["hedge_" + k] += p["hedge"]
            a["who"].append({"rank": w["rank"], "side": p["side"], "usd": p["usd"], "entry": p["entry"],
                             "lev": p["lev"], "upnl": p["upnl"], "is_hedge": p["is_hedge"],
                             "hedge_type": w["hedge_type"]})
    order = sorted(agg, key=lambda c: -(agg[c]["long_usd"] + agg[c]["short_usd"]))
    chosen = [c for c in C["ALWAYS_COINS"]]
    for c in order:
        if len(chosen) >= C["COIN_COUNT"]:
            break
        if c not in chosen:
            chosen.append(c)

    coins = []
    nw = max(len(wout), 1)
    for c in chosen:
        a = agg.get(c, {"long_n": 0, "short_n": 0, "long_usd": 0, "short_usd": 0, "long_ew": 0, "short_ew": 0,
                        "long_upnl": 0, "short_upnl": 0, "dir_long": 0, "dir_short": 0,
                        "hedge_long": 0, "hedge_short": 0, "who": []})
        tot = a["long_usd"] + a["short_usd"]
        pct = a["long_usd"] / tot * 100 if tot else 50.0
        n_tot = a["long_n"] + a["short_n"]
        cnt_pct = a["long_n"] / n_tot * 100 if n_tot else 50.0
        price = mids.get(c, 0)
        le = a["long_ew"] / a["long_usd"] if a["long_usd"] else None
        se = a["short_ew"] / a["short_usd"] if a["short_usd"] else None
        dtot = a["dir_long"] + a["dir_short"]
        dpct = a["dir_long"] / dtot * 100 if dtot else None
        # güç: hedge çıkarılmış para + kişi sayısı + katılım
        epct = dpct if dpct is not None else pct
        side = "LONG" if epct >= 50 else "SHORT"
        dom_money = max(epct, 100 - epct)
        dom_count = max(cnt_pct, 100 - cnt_pct) if n_tot else 0
        same_dir = (epct >= 50) == (cnt_pct >= 50)
        agree_n = a["long_n"] if side == "LONG" else a["short_n"]
        if tot == 0:
            label = "Balina yok"
        elif dom_money >= 80 and same_dir and agree_n >= 3:
            label = f"Güçlü {side}"
        elif dom_money >= 65 and same_dir:
            label = f"{side} ağırlıklı"
        else:
            label = "Kararsız"
        if tot:
            add_hist(st["hist"], c, t0, pct, a["long_usd"], a["short_usd"])
        p1h = pct_at(st["hist"], c, t0 - 3600_000)
        p24 = pct_at(st["hist"], c, t0 - 86400_000)
        # oran haberi
        if (tot >= 5_000_000 and n_tot >= 3 and p1h is not None
                and abs(pct - p1h) >= C["SHIFT_NEWS_POINTS"]):
            last_shift = st.setdefault("last_shift", {}).get(c, 0)
            if t0 - last_shift > 3 * 3600_000:
                st["last_shift"][c] = t0
                st["news"].append({"t": t0, "type": "oran", "coin": c,
                                   "verb": f"balina oranı 1 saatte %{p1h:.0f} LONG → %{pct:.0f} LONG oldu",
                                   "big": abs(pct - p1h) >= 30})
        coins.append({
            "coin": c, "price": price, "label": label,
            "long_pct": round(pct, 1), "short_pct": round(100 - pct, 1),
            "long_n": a["long_n"], "short_n": a["short_n"], "none_n": nw - n_tot,
            "long_usd": a["long_usd"], "short_usd": a["short_usd"],
            "long_entry": le, "short_entry": se,
            "long_upnl": a["long_upnl"], "short_upnl": a["short_upnl"],
            "dir_long_pct": round(dpct, 1) if dpct is not None else None,
            "dir_long": round(a["dir_long"]), "dir_short": round(a["dir_short"]),
            "hedge_usd": round(a["hedge_long"] + a["hedge_short"]),
            "hedge_long": round(a["hedge_long"]), "hedge_short": round(a["hedge_short"]),
            "strength": round(dom_money * (1 if same_dir else 0.6) + min(agree_n, 10) * 3, 1) if tot else 0,
            "chg1h": round(pct - p1h, 1) if p1h is not None else None,
            "chg24h": round(pct - p24, 1) if p24 is not None else None,
            "spark": [p[1] for p in st["hist"][c] if p[0] >= t0 - 86400_000][-72:],
            "who": sorted(a["who"], key=lambda x: -x["usd"]),
        })

    # 5) haberleri temizle
    cutoff = t0 - C["NEWS_KEEP_DAYS"] * 86400_000
    seen, news = set(), []
    for n in sorted(st["news"], key=lambda x: -x["t"]):
        key = (n["t"], n.get("addr"), n.get("coin"), n.get("verb"))
        if n["t"] < cutoff or key in seen:
            continue
        seen.add(key)
        news.append(n)
    st["news"] = news[:600]

    total_l = sum(w["long_usd"] for w in wout)
    total_s = sum(w["short_usd"] for w in wout)
    hedge_total = sum(p["hedge"] for w in wout for p in w["pos"])
    dir_l = sum(p["dir"] for w in wout for p in w["pos"] if p["side"] == "LONG")
    dir_s = sum(p["dir"] for w in wout for p in w["pos"] if p["side"] == "SHORT")
    out = {
        "updated": t0, "errors": errors, "whale_count": len(wout), "candidates": st.get("candidates"),
        "whales_updated": int(st.get("whales_updated", 0) * 1000),
        "overall": {"long_usd": total_l, "short_usd": total_s,
                    "long_pct": round(total_l / (total_l + total_s) * 100, 1) if total_l + total_s else 50,
                    "dir_long_pct": round(dir_l / (dir_l + dir_s) * 100, 1) if dir_l + dir_s else 50,
                    "hedge_usd": hedge_total,
                    "hedged_whales": sum(1 for w in wout if w["hedge_ratio"] >= 0.3),
                    "full_hedge_whales": sum(1 for w in wout if w["hedge_ratio"] >= 0.8)},
        "coins": coins, "whales": wout, "news": st["news"][:300],
        "config": {k: C[k] for k in ("MIN_NEWS_USD", "BIG_NEWS_USD", "WHALE_COUNT", "COIN_COUNT")},
    }
    save_json(OUT_FILE, out)
    save_json(BACKUP_DATA, out)
    save_json(STATE_FILE, st)
    print(f"Tamam: {len(wout)} balina, {len(coins)} coin, {len(st['news'])} haber, {len(errors)} uyarı")
    for e in errors:
        print("  uyarı:", e)


def main():
    os.makedirs(STATE_DIR, exist_ok=True)
    os.makedirs(SITE_DIR, exist_ok=True)
    try:
        run()
    except Exception as e:
        traceback.print_exc()
        # site boş kalmasın: son başarılı veriyi hata notuyla yayınla
        if os.path.exists(BACKUP_DATA):
            with open(BACKUP_DATA, encoding="utf-8") as f:
                out = json.load(f)
        else:
            out = {"updated": 0, "coins": [], "whales": [], "news": [], "overall": {}}
        out["errors"] = [f"Son güncelleme başarısız: {e}"]
        save_json(OUT_FILE, out)


if __name__ == "__main__":
    main()
