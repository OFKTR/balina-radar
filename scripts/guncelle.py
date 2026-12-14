#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BALİNA RADARI v3 - veri toplayıcı
GitHub Actions 10 dakikada bir çalıştırır. İşlem YAPMAZ, sadece gösterir.

1) Liderlik tablosundan adayları alır, her adayın 30 günlük kâr geçmişine bakıp
   İSTİKRARLI kazananları seçer (tek seferlik şanslıları eler)
2) 20 balinanın pozisyonlarını, işlemlerini, hedge'lerini çıkarır
3) Coin başına: balina uzlaşısı (başarıya göre ağırlıklı), 24s balina para akışı,
   piyasa verisi (fonlama, açık pozisyon, fiyat değişimi), balina likidasyon yakınlığı
4) Her coin için 0-100 FIRSAT SKORU hesaplar
5) SİNYAL KARNESİ: güçlü sinyalleri kaydeder, 4s/24s/72s sonra doğru çıkıp çıkmadığını ölçer
"""
import json, os, time, math, urllib.request, traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(ROOT, "state")
SITE_DIR = os.path.join(ROOT, "site")
STATE_FILE = os.path.join(STATE_DIR, "state.json")
BACKUP_DATA = os.path.join(STATE_DIR, "son_data.json")
OUT_FILE = os.path.join(SITE_DIR, "data.json")

INFO_URL = "https://api.hyperliquid.xyz/info"
LEADERBOARD_URL = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"

CONFIG = {
    "WHALE_COUNT": 50,
    "MIN_PUAN": 45,                   # bu puanın altındaki balina listeye girmez (50 dolmasa bile)
    "SELECT_EVERY_SEC": 120,          # balina arama (ağır iş) en fazla bu sıklıkla; tur hızını düşürmesin
    "COIN_RANK_COUNT": 150,           # bot için hacme göre ilk 150 coin sıralaması (evren testi: 100→150 zararsız)
    "STOCK_DEXS": ["xyz"],            # hisse/emtia alt borsaları (trade[XYZ])
    "STOCK_RANK_COUNT": 100,          # hacme göre ilk 100 hisse/emtia (evren testi: 50→100 daha iyi)
    "COIN_COUNT": 20,
    "ALWAYS_COINS": ["BTC", "ETH", "SOL"],
    "WHALE_REFRESH_HOURS": 6,
    "CANDIDATES_TO_CHECK": 900,       # uzun dönem geçmişi incelenecek aday sayısı (hepsi)
    "PER_RUN_HISTORY": 15,            # her turda en fazla bu kadar adayın geçmişi çekilir (hafıza 24 saat)
    "PER_RUN_FILLS": 3,               # her turda en fazla bu kadar adayın işlem karnesi çekilir
    "CACHE_HOURS": 24,
    "MIN_ACTIVE_CLOSES": 3,           # son 30 günde en az bu kadar işlem kapatmış ya da şu an pozisyonu olmalı
    "HIGH_MONTH_ROI": 0.60,           # bu ay bundan fazla kazanan ancak "kanıtlanmış"sa kabul edilir
    "PROVEN_DAYS": 365,               # kanıtlanmış: en az 1 yıllık geçmiş
    "PROVEN_MONTHS": 10,              # ... en az 10 aktif ay
    "PROVEN_MONTH_RATIO": 0.70,       # ... ayların en az %70'i kârlı
    "PROVEN_MAX_DD": 0.50,            # ... tüm geçmişteki en büyük düşüş %50'den az
    "MAX_MONTH_DD": 0.50,             # ay içinde hesabının yarısından fazlasını kaybeden elenir
    "MAX_POSITIONS": 30,              # bundan fazla açık pozisyon = robot / piyasa yapıcı
    "MIN_ACCOUNT_VALUE": 300_000,
    "MIN_ALLTIME_PNL": 300_000,
    "MAX_MONTH_ROI": 2.0,
    "MIN_WEEK_ROI": -0.10,
    "MAX_VOLUME_RATIO": 150,
    "MIN_CONSISTENCY": 0.45,          # 30 günün en az %45'i kârlı kapanmış olsun
    "FILL_CHECK_CANDIDATES": 150,     # işlem karnesi çıkarılacak aday sayısı
    "MIN_PROFIT_FACTOR": 1.0,         # kâr faktörü bunun altındaysa (zarar ettiren balina) listeye alma
    "MIN_CLOSES_FOR_PF": 10,          # karne için en az bu kadar kapanmış işlem olsun
    "FRESH_HOURS": 12,                # "toplu giriş" penceresi (saat): balinalar dakikalar/saatler arayla girebilir
    "FRESH_MIN_WHALES": 2,            # en az bu kadar farklı balina aynı yöne girmiş olmalı
    "FRESH_MIN_USD": 1_000_000,       # toplam en az bu kadar para
    "FRESH_MIN_WHALE_USD": 100_000,   # bir balinanın sayılması için en az bu kadar girmesi gerekir
    "MANUAL_WHALES": [],
    "MIN_NEWS_USD": 250_000,
    "BIG_NEWS_USD": 5_000_000,
    "SHIFT_NEWS_POINTS": 15,
    "NEWS_KEEP_DAYS": 7,
    "FILLS_EVERY_SEC": 240,           # işlem geçmişi (haberler) bu sıklıkla çekilir; pozisyonlar her turda
    "SPOT_EVERY_SEC": 600,            # spot bakiyeler (hedge tespiti) bu sıklıkla
    "SIGNAL_MIN_SCORE": 70,           # karneye girecek sinyal eşiği
    "SIGNAL_END_SCORE": 45,           # sinyal bu skorun altına düşerse "bitti" sayılır
    "SIGNAL_KEEP_DAYS": 30,
    "SIGNAL_MIN_WHALES": 3,           # en az bu kadar balina aynı yönde olmalı
    "SIGNAL_MIN_USD": 3_000_000,      # o yöndeki balina parası en az bu kadar
}
_cfg = os.path.join(ROOT, "ayarlar.json")
if os.path.exists(_cfg):
    with open(_cfg, encoding="utf-8") as f:
        CONFIG.update(json.load(f))
C = CONFIG
H = 3600_000
DAY = 24 * H


# ============================================================ API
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


def pmap(fn, items, workers=12):
    """İstekleri paralel yap (sırayla yapmak bir turu ~60 sn'ye çıkarıyordu). Sonuç: {item: (ok, değer)}."""
    from concurrent.futures import ThreadPoolExecutor
    def one(x):
        try:
            return x, (True, fn(x))
        except Exception as e:
            return x, (False, e)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return dict(ex.map(one, items))


def get_json(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": "balina-radari"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def now_ms():
    return int(time.time() * 1000)


def sleep(s):
    time.sleep(s)


# ============================================================ durum
def load_state():
    st = {}
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                st = json.load(f)
        except Exception:
            st = {}
    for k, v in {"whales": [], "whales_updated": 0, "last_fill": {}, "news": [], "hist": {},
                 "flows": [], "mkt_hist": {}, "signals": [], "last_shift": {}}.items():
        st.setdefault(k, v)
    return st


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


# ============================================================ balina seçimi
def _monthly(points):
    """Kümülatif kâr noktalarından aylık değişimler."""
    by_m = {}
    for t, v in points:
        by_m[t // (30 * DAY)] = v
    ms = sorted(by_m)
    return [by_m[b] - by_m[a] for a, b in zip(ms, ms[1:])]


def _max_dd(points, base):
    peak, mdd = -1e18, 0.0
    for _, v in points:
        peak = max(peak, v)
        mdd = max(mdd, peak - v)
    return mdd / base if base > 0 else 0


def history_from_portfolio(addr):
    """Son 30 gün + tüm geçmiş (vadeli işlem kârı): istikrar, kârlı ay oranı, yaş, en büyük düşüş."""
    data = post_info({"type": "portfolio", "user": addr})
    per = {k: v for k, v in data} if isinstance(data, list) else {}
    out = {}
    # --- son 30 gün
    m = per.get("perpMonth") or per.get("month") or {}
    pnl = [(int(t), float(v)) for t, v in m.get("pnlHistory", [])]
    avh = [float(v) for _, v in m.get("accountValueHistory", []) if float(v) > 0]
    by_day = {}
    for t, v in pnl:
        by_day[t // DAY] = v
    days = sorted(by_day)
    deltas = [by_day[d] - by_day[p] for p, d in zip(days, days[1:])]
    active = [x for x in deltas if abs(x) > 1]
    out["win_days"] = sum(1 for x in active if x > 0)
    out["days"] = len(active)
    out["consistency"] = round(out["win_days"] / len(active), 3) if active else 0.5
    out["max_dd"] = round(min(_max_dd(pnl, sum(avh) / len(avh) if avh else 0), 5), 3)
    # --- tüm geçmiş (vadeli işlem)
    a = per.get("perpAllTime") or {}
    pa = [(int(t), float(v)) for t, v in a.get("pnlHistory", [])]
    ava = [float(v) for _, v in (per.get("allTime") or {}).get("accountValueHistory", []) if float(v) > 0]
    months = [x for x in _monthly(pa) if abs(x) > 1000]
    out["months"] = len(months)
    out["win_months"] = sum(1 for x in months if x > 0)
    out["month_ratio"] = round(out["win_months"] / len(months), 3) if months else None
    out["age_days"] = int((now_ms() - pa[0][0]) / DAY) if pa else 0
    out["perp_pnl_all"] = round(pa[-1][1]) if pa else 0
    out["dd_all"] = round(min(_max_dd(pa, sum(ava) / len(ava) if ava else 0), 5), 3)
    old = [v for t, v in pa if t <= now_ms() - 90 * DAY]
    base90 = [float(v) for t, v in (per.get("allTime") or {}).get("accountValueHistory", [])
              if int(t) >= now_ms() - 90 * DAY and float(v) > 0]
    out["pnl90"] = round(pa[-1][1] - (old[-1] if old else 0)) if pa else 0
    out["roi90"] = round(out["pnl90"] / (sum(base90) / len(base90)), 3) if base90 else None
    out["av_now"] = float((per.get("day") or {}).get("accountValueHistory", [[0, 0]])[-1][1] or 0) \
        if (per.get("day") or {}).get("accountValueHistory") else 0
    return out


def trade_record(addr):
    """Son 30 günün işlem karakteri: kapanmış işlemler, açık zarar, komisyon, fonlama, işlem süresi,
    zarardaki pozisyona ekleme, kârın kaç işlemden geldiği, coin bazında başarı, robot tespiti."""
    fills = post_info({"type": "userFillsByTime", "user": addr, "startTime": now_ms() - 30 * DAY,
                       "aggregateByTime": True}, timeout=60)
    fills = sorted(fills if isinstance(fills, list) else [], key=lambda f: f["time"])
    wins = losses = 0
    gw = gl = fees = 0.0
    wins_list, per_coin = [], {}
    pos, holds, adds, avg_down = {}, [], 0, 0
    for f in fills:
        coin = f.get("coin", "")
        if coin.startswith("@"):
            continue
        pnl = float(f.get("closedPnl") or 0)
        fees += float(f.get("fee") or 0)
        if pnl > 0:
            wins += 1; gw += pnl; wins_list.append(pnl)
        elif pnl < 0:
            losses += 1; gl += -pnl
        if pnl:
            pc = per_coin.setdefault(coin, [0.0, 0])
            pc[0] += pnl; pc[1] += 1
        # pozisyon takibi: süre ve zarardakine ekleme
        sz = float(f["sz"]) * (1 if f.get("side") == "B" else -1)
        start = float(f.get("startPosition") or 0)
        px = float(f["px"])
        new = start + sz
        st_ = pos.get(coin)
        if abs(start) < 1e-12 and abs(new) > 0:
            pos[coin] = {"t": f["time"], "entry": px}
        elif st_ and abs(new) < 1e-9 * max(1, abs(start)):
            holds.append(f["time"] - st_["t"]); pos.pop(coin, None)
        elif st_ and abs(new) > abs(start) and (new > 0) == (start > 0):
            adds += 1
            if (start > 0 and px < st_["entry"]) or (start < 0 and px > st_["entry"]):
                avg_down += 1                                  # zarardaki pozisyona ekleme
            st_["entry"] = (abs(start) * st_["entry"] + abs(sz) * px) / abs(new)
        elif st_ and (new > 0) != (start > 0) and abs(new) > 0:
            holds.append(f["time"] - st_["t"]); pos[coin] = {"t": f["time"], "entry": px}
    n = wins + losses
    funding = 0.0
    try:
        fu = post_info({"type": "userFunding", "user": addr, "startTime": now_ms() - 30 * DAY})
        funding = sum(float((x.get("delta") or {}).get("usdc") or 0) for x in fu if isinstance(x, dict))
    except Exception:
        pass
    # açık pozisyonlardaki zarar da kayıptır (zararı kapatmayıp bekletenleri yakalar)
    open_loss, n_pos = 0.0, 0
    try:
        cs = post_info({"type": "clearinghouseState", "user": addr})
        aps = cs.get("assetPositions", [])
        for dx in C["STOCK_DEXS"]:
            try:
                aps = aps + post_info({"type": "clearinghouseState", "user": addr, "dex": dx}).get("assetPositions", [])
            except Exception:
                pass
        n_pos = len(aps)
        open_loss = -sum(min(0.0, float(ap["position"].get("unrealizedPnl") or 0)) for ap in aps)
    except Exception:
        pass
    loss_all = gl + open_loss
    pf = round(gw / loss_all, 2) if loss_all > 0 else (9.99 if gw > 0 else None)
    holds.sort()
    top3 = sum(sorted(wins_list, reverse=True)[:3]) / gw if gw > 0 else None
    coins_good = sorted(((c, round(v[0]), v[1]) for c, v in per_coin.items() if v[1] >= 3), key=lambda x: -x[1])
    return {"closes": n, "win_rate": round(wins / n, 3) if n else None, "pf": min(pf, 9.99) if pf else pf,
            "pf_realized": round(gw / gl, 2) if gl > 0 else None, "open_loss": round(open_loss),
            "hides_losses": open_loss > max(gl, 1) * 2 and open_loss > 0.25 * gw,
            "n_pos": n_pos, "realized30": round(gw - gl), "fees30": round(fees), "funding30": round(funding),
            "net30": round(gw - gl - fees + funding),
            "hold_h": round(holds[len(holds) // 2] / H, 1) if holds else None,
            "avg_down": round(avg_down / adds, 2) if adds >= 3 else None,
            "top3_share": round(top3, 2) if top3 is not None else None,
            "coin_stats": {c: [p_, k] for c, p_, k in coins_good[:12] + coins_good[-6:]},
            "fills_capped": len(fills) >= 2000}


def whale_score(c):
    """0-100 balina puanı. Her parça ayrı tutulur ki neden yüksek/düşük olduğu görülsün."""
    mr = c.get("month_ratio") if c.get("month_ratio") is not None else 0.5
    pf = c.get("pf")
    parts = {
        "uzun_vade": round(mr * 15 + min(c.get("age_days", 0) / 730, 1) * 10, 1),                 # 25
        "istikrar": round(max(0.0, min(1.0, c.get("consistency", 0.5))) * 15, 1),                   # 15
        "kar_kalitesi": round((min(max((pf or 1) - 1, 0) / 1.5, 1) * 12 if pf is not None else 5)
                              + (8 if (c.get("net30") or 0) > 0 else 0 if c.get("net30") is not None else 4), 1),  # 20
        "risk": round((1 - min(c.get("dd_all", 0.5), 1)) * 12 + (1 - min(c.get("max_dd", 0.5), 1)) * 8, 1),    # 20
        "davranis": round((1 - (c.get("avg_down") if c.get("avg_down") is not None else 0.4)) * 8
                          + (1 - (c.get("top3_share") if c.get("top3_share") is not None else 0.5)) * 7
                          + (0 if c.get("hides_losses") else 5), 1),                                  # 20
    }
    return round(sum(parts.values())), parts


def pick_whales(errors, st):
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
        if mp < -0.10 * av or wr < C["MIN_WEEK_ROI"]:        # bu ay hafif ekside olabilir, uzun vade önemli
            continue
        if mv <= 0 or mv / av > C["MAX_VOLUME_RATIO"]:
            continue
        cands.append({"addr": r["ethAddress"].lower(), "name": r.get("displayName") or "",
                      "av": av, "month_roi": mr, "week_roi": wr, "month_pnl": mp, "alltime_pnl": ap,
                      # ön sıralama: uzun vadeli kâr/hesap oranı ağırlıklı, bu ay ikinci planda
                      "pre": min(ap / av, 10) * 0.5 + max(-0.2, min(mr, 1.0)) * 0.5})
    cands.sort(key=lambda x: -x["pre"])
    checked = []
    cache = st.setdefault("cand_cache", {})
    ttl = C["CACHE_HOURS"] * 3600_000
    tnow = now_ms()
    for k in [k for k, v in cache.items() if tnow - v.get("_t", 0) > 2 * ttl]:
        del cache[k]
    complete = True
    due = [c["addr"] for c in cands[:C["CANDIDATES_TO_CHECK"]]
           if not (cache.get(c["addr"], {}).get("hist") and tnow - cache[c["addr"]].get("_th", 0) < ttl)]
    if len(due) > C["PER_RUN_HISTORY"]:
        complete = False
    got = pmap(history_from_portfolio, due[:C["PER_RUN_HISTORY"]], workers=5)
    for a, (ok, h) in got.items():
        if ok:
            cache.setdefault(a, {}).update({"hist": h, "_th": tnow, "_t": tnow})
        else:
            errors.append(f"geçmiş {a[:8]}: {h}")
    for c in cands[:C["CANDIDATES_TO_CHECK"]]:
        ce = cache.get(c["addr"], {})
        if ce.get("hist"):
            c.update(ce["hist"])                         # taze ya da eski: varsa kullan
        else:
            continue
        # kanıtlanmış: uzun süredir, ayların çoğunda kazanan, büyük düşüş yaşamayan
        c["proven"] = (c["age_days"] >= C["PROVEN_DAYS"] and c["months"] >= C["PROVEN_MONTHS"]
                       and (c["month_ratio"] or 0) >= C["PROVEN_MONTH_RATIO"] and c["dd_all"] < C["PROVEN_MAX_DD"])
        reasons = []
        if c["perp_pnl_all"] < C["MIN_ALLTIME_PNL"] * 0.5:
            reasons.append("kârı vadeli işlemden değil (coin sahibi)")
        if c["month_roi"] > C["HIGH_MONTH_ROI"] and not c["proven"]:
            reasons.append(f"bu ay %{c['month_roi']*100:.0f}, uzun geçmişi yok (şans olabilir)")
        if c["max_dd"] > C["MAX_MONTH_DD"] and not c["proven"]:
            reasons.append(f"ay içinde %{c['max_dd']*100:.0f} düşüş")
        if c["dd_all"] > 1.0 and not c["proven"]:
            reasons.append("geçmişte hesabını sıfırlayacak kadar kaybetmiş")
        c["reject"] = reasons
        mr = c["month_ratio"] if c["month_ratio"] is not None else 0.5
        c["skill"] = round(0.30 * c["consistency"] + 0.30 * mr + 0.15 * min(c["age_days"] / 730, 1)
                           + 0.15 * max(0.0, min(c["month_roi"], 1.0)) + 0.10 * min(c["perp_pnl_all"] / max(c["av"], 1) / 5, 1)
                           - 0.25 * min(c["dd_all"], 1) + (0.08 if c["proven"] else 0), 4)
        checked.append(c)
    # işlem karnesi: en iyi adayların kapanmış işlemleri (ağır sorgu, sınırlı sayıda)
    pool = sorted([c for c in checked if not c["reject"]], key=lambda x: -x["skill"])
    due_f = [c["addr"] for c in pool[:C["FILL_CHECK_CANDIDATES"]]
             if not (cache.get(c["addr"], {}).get("fills2") and tnow - cache[c["addr"]].get("_tf", 0) < ttl)]
    if len(due_f) > C["PER_RUN_FILLS"]:
        complete = False
    for a, (ok, fr_) in pmap(trade_record, due_f[:C["PER_RUN_FILLS"]], workers=3).items():
        if ok:
            cache.setdefault(a, {"_t": tnow}).update({"fills2": fr_, "_tf": tnow})
        else:
            errors.append(f"karne {a[:8]}: {fr_}")
    for c in pool[:C["FILL_CHECK_CANDIDATES"]]:
        ce = cache.setdefault(c["addr"], {"_t": tnow})
        if ce.get("fills2"):
            c.update(ce["fills2"])
    for c in checked:
        for k, v in (("closes", 0), ("pf", None), ("win_rate", None), ("realized30", None), ("open_loss", 0),
                     ("hides_losses", False), ("n_pos", 0)):
            c.setdefault(k, v)
        pf = c["pf"]
        if pf is not None and pf < C["MIN_PROFIT_FACTOR"] and (c["closes"] >= C["MIN_CLOSES_FOR_PF"] or c["open_loss"] > 50_000):
            c["reject"].append(f"zarar ettiriyor (kâr faktörü {pf})")
        if c["n_pos"] > C["MAX_POSITIONS"]:
            c["reject"].append(f"robot hesap ({c['n_pos']} pozisyon)")
        if "n_pos" in c and c.get("_has_fills", "closes" in c) and c["closes"] < C["MIN_ACTIVE_CLOSES"] and c["n_pos"] == 0 \
                and c in pool[:C["FILL_CHECK_CANDIDATES"]] and cache.get(c["addr"], {}).get("fills2"):
            c["reject"].append("aktif değil (son 30 günde işlem yok)")
        if pf is not None and c["closes"] >= C["MIN_CLOSES_FOR_PF"]:
            c["skill"] = round(c["skill"] + min(max(pf - 1, -1), 2) * 0.05, 4)
    for c in checked:
        c["puan"], c["puan_parts"] = whale_score(c)
        if c.get("avg_down") is not None and c["avg_down"] > 0.6 and (c.get("closes") or 0) >= 10 and not c.get("proven"):
            c["reject"].append("zarardaki pozisyonlarına sürekli ekleme yapıyor")
    good = sorted([c for c in checked if not c["reject"] and cache.get(c["addr"], {}).get("fills2")
                   and c["puan"] >= C["MIN_PUAN"]],
                  key=lambda x: -x["puan"])
    chosen = good[:C["WHALE_COUNT"]]
    if len(chosen) < C["WHALE_COUNT"]:
        # boşluğu sadece işlem geçmişi gerçekten incelenmiş balinalarla doldur (incelenmemiş/robot hesap girmesin)
        rest = [c for c in pool if c not in chosen and not c["reject"] and cache.get(c["addr"], {}).get("fills2")
                and c.get("n_pos") is not None and c["n_pos"] <= C["MAX_POSITIONS"]
                and (c.get("pf") is None or c["pf"] >= C["MIN_PROFIT_FACTOR"]) and c.get("puan", 0) >= C["MIN_PUAN"]]
        chosen += rest[:C["WHALE_COUNT"] - len(chosen)]
    have = {c["addr"] for c in chosen}
    for addr in C["MANUAL_WHALES"]:
        if addr.lower() not in have:
            chosen.append({"addr": addr.lower(), "name": "elle eklendi", "av": 0, "month_roi": 0, "week_roi": 0,
                           "month_pnl": 0, "alltime_pnl": 0, "consistency": 0.5, "win_days": 0, "days": 0,
                           "max_dd": 0, "skill": 0.3, "months": 0, "win_months": 0, "month_ratio": None,
                           "age_days": 0, "dd_all": 0, "proven": False})
    for c in chosen:
        c.setdefault("puan", whale_score(c)[0])
        c["weight"] = round(max(0.4, min(1.6, 0.4 + c["puan"] / 100 * 1.2)), 2)   # puan 0→0.4x, 100→1.6x
    rej = [c for c in checked if c["reject"]]
    reasons = {}
    for c in rej:
        for r_ in c["reject"]:
            key = r_.split(" (")[0].split(",")[0]
            key = "bu ay çok yüksek, uzun geçmişi yok" if key.startswith("bu ay") else key
            key = "ay içinde büyük düşüş" if key.startswith("ay içinde") else key
            key = "robot hesap" if key.startswith("robot") else key
            key = "zarar ettiriyor" if key.startswith("zarar") else key
            key = "aktif değil" if key.startswith("aktif") else key
            key = "zarardakine ekleme yapıyor" if key.startswith("zarardaki") else key
            reasons[key] = reasons.get(key, 0) + 1
    return chosen, len(cands), len(checked), len(rej), reasons, complete


# ============================================================ işlemler → haber + para akışı
DIR_TR = {
    "Open Long": ("LONG", "open", +1), "Close Long": ("LONG", "close", -1),
    "Open Short": ("SHORT", "open", -1), "Close Short": ("SHORT", "close", +1),
    "Long > Short": ("SHORT", "flip", -1), "Short > Long": ("LONG", "flip", +1),
}


def process_fills(whale, rank, fills, major, flows):
    """Haberleri üretir, coin başına long yönlü para akışını (flows) kaydeder."""
    groups = {}
    for f in sorted(fills, key=lambda x: x["time"]):
        if f.get("coin", "").startswith("@") or f.get("dir") not in DIR_TR:
            continue
        side, kind, flow_sign = DIR_TR[f["dir"]]
        sz = float(f["sz"]) * (1 if f["side"] == "B" else -1)
        px = float(f["px"])
        if flows is not None:
            flows.append([f["time"], f["coin"], round(flow_sign * abs(sz) * px), rank, whale["addr"], px])
        key = (f["coin"], f["dir"])
        g = groups.setdefault(key, {"t": f["time"], "t_last": f["time"], "usd": 0.0, "sz": 0.0,
                                    "pnl": 0.0, "start": float(f.get("startPosition") or 0), "end": 0.0})
        g["usd"] += abs(sz) * px
        g["sz"] += abs(sz)
        g["pnl"] += float(f.get("closedPnl") or 0)
        g["t_last"] = f["time"]
        g["end"] = float(f.get("startPosition") or 0) + sz
    out = []
    for (coin, d), g in groups.items():
        if g["usd"] < C["MIN_NEWS_USD"]:
            continue
        side, kind, _ = DIR_TR[d]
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
                    "hedge": bool(major) and kind in ("open", "flip") and side != major})
    return out


# ============================================================ geçmiş yardımcıları
def add_hist(hist, key, ts, row):
    h = hist.setdefault(key, [])
    h.append([ts] + row)
    kept, last_hour = [], None
    for p in h:
        if p[0] < ts - 7 * DAY:
            continue
        if p[0] < ts - DAY:
            hr = p[0] // H
            if hr == last_hour:
                continue
            last_hour = hr
        kept.append(p)
    hist[key] = kept


def val_at(hist, key, ts_target, idx=1, max_gap=3 * H):
    best = None
    for p in hist.get(key) or []:
        if p[0] <= ts_target:
            best = p
    if best is None or ts_target - best[0] > max_gap:
        return None
    return best[idx]


def clamp(x, a, b):
    return max(a, min(b, x))


# ============================================================ fırsat skoru
def opportunity(c):
    """0-100. Her parça ayrı gösterilir ki neden yüksek/düşük olduğu anlaşılsın."""
    if not c["long_usd"] + c["short_usd"]:
        return 0, None, {}, []
    side = "LONG" if c["w_long_pct"] >= 50 else "SHORT"
    sgn = 1 if side == "LONG" else -1
    dom = max(c["w_long_pct"], 100 - c["w_long_pct"])
    agree = c["long_n"] if side == "LONG" else c["short_n"]
    against = c["short_n"] if side == "LONG" else c["long_n"]
    notes = []
    # 1) uzlaşı: hedge hariç, başarıya göre ağırlıklı para
    conf = clamp(agree / 3, 0, 1)                      # 1-2 balinanın %100'ü, 5 balinanın %100'ü kadar değerli değil
    p1 = clamp((dom - 50) / 50, 0, 1) * 35 * conf
    # 2) katılım: kaç balina aynı yönde, karşı taraf cezası
    p2 = clamp(agree / 6, 0, 1) * 20 * (1 - clamp(against / max(agree + against, 1), 0, 1) * 0.6)
    # 3) taze akış: son 24 saatte balinalar bu yöne para eklemiş mi
    side_usd = c["long_usd"] if side == "LONG" else c["short_usd"]
    fr = (c["flow24"] * sgn) / side_usd if side_usd else 0
    p3 = clamp(fr / 0.35, 0, 1) * 20
    if fr < -0.10:
        notes.append("Balinalar son 24 saatte bu pozisyonu azaltıyor")
    # 4) giriş mesafesi: balinaların girişine ne kadar yakınız
    ent = c["long_entry"] if side == "LONG" else c["short_entry"]
    if ent and c["price"]:
        gain = (c["price"] / ent - 1) * 100 * sgn       # + = balinalar kârda (biz geç kaldık)
        if gain <= 2:
            p4 = 15 if gain >= -6 else 9 if gain >= -20 else 2
        else:
            p4 = 15 * clamp(1 - (gain - 2) / 8, 0, 1)
        if gain > 8:
            notes.append(f"Balinalar %{gain:.0f} kârda, geç kalınmış olabilir")
        if gain < -6:
            notes.append(f"Balinalar %{-gain:.0f} zararda, yanılıyor olabilirler")
    else:
        p4 = 7
    # 5) kalabalık: fonlama balinaların TERSİNE kalabalık mı (karşı taraf yakıt olur)
    apr = c.get("funding_apr")
    if apr is None:
        p5 = 5
    else:
        lean = apr - 11                                 # Hyperliquid taban fonlaması ~%11/yıl
        crowd_same = lean * sgn                         # + = kalabalık bizimle aynı yönde
        p5 = clamp(5 - crowd_same / 4, 0, 10)
        if crowd_same > 25:
            notes.append("Kalabalık da aynı yönde yığılmış (pahalı fonlama)")
    if c.get("liq_near_usd", 0) > 0:
        notes.append(f"{c['liq_near_n']} balinanın likidasyonu %5 yakında ({c['liq_near_side']})")
    parts = {"uzlasi": round(p1), "katilim": round(p2), "akis": round(p3), "giris": round(p4), "kalabalik": round(p5)}
    score = round(p1 + p2 + p3 + p4 + p5)
    return score, side, parts, notes


# ============================================================ sinyal karnesi
HORIZONS = [("4s", 4 * H), ("24s", DAY), ("72s", 3 * DAY)]


def update_signals(st, coins, mids, t0):
    sig = st["signals"]
    by_coin = {c["coin"]: c for c in coins}
    # açık sinyalleri değerlendir
    for s in sig:
        px = mids.get(s["coin"])
        if not px:
            continue
        sgn = 1 if s["side"] == "LONG" else -1
        ret = (px / s["px"] - 1) * 100 * sgn
        s["now"] = round(ret, 2)
        s["best"] = round(max(s.get("best", ret), ret), 2)
        s["worst"] = round(min(s.get("worst", ret), ret), 2)
        for name, dt in HORIZONS:
            if name not in s["res"] and t0 - s["t"] >= dt:
                s["res"][name] = round(ret, 2)
        if s["status"] == "aktif":
            c = by_coin.get(s["coin"])
            sc = c["score"] if c else 0
            side_now = c["sig_side"] if c else None
            if sc < C["SIGNAL_END_SCORE"] or side_now != s["side"]:
                s["status"] = "bitti"
                s["end_t"], s["end_px"], s["end_ret"] = t0, px, round(ret, 2)
    # yeni sinyaller
    active = {(s["coin"], s["side"]) for s in sig if s["status"] == "aktif"}
    for c in coins:
        agree = c["long_n"] if c["sig_side"] == "LONG" else c["short_n"]
        side_usd = c["long_usd"] if c["sig_side"] == "LONG" else c["short_usd"]
        if (c["score"] >= C["SIGNAL_MIN_SCORE"] and c["sig_side"] and agree >= C["SIGNAL_MIN_WHALES"]
                and side_usd >= C["SIGNAL_MIN_USD"] and (c["coin"], c["sig_side"]) not in active):
            px = mids.get(c["coin"])
            if not px:
                continue
            sig.append({"id": f"{c['coin']}-{t0}", "coin": c["coin"], "side": c["sig_side"], "t": t0,
                        "px": px, "score": c["score"], "status": "aktif", "res": {}, "now": 0.0})
            st["news"].append({"t": t0, "type": "sinyal", "coin": c["coin"], "side": c["sig_side"],
                               "verb": f"için yeni {c['sig_side']} sinyali (skor {c['score']})",
                               "big": c["score"] >= 80})
    st["signals"] = [s for s in sig if s["t"] >= t0 - C["SIGNAL_KEEP_DAYS"] * DAY]
    # özet
    summ = {"total": len(st["signals"]), "active": sum(1 for s in st["signals"] if s["status"] == "aktif")}
    for name, _ in HORIZONS:
        rs = [s["res"][name] for s in st["signals"] if name in s["res"]]
        summ[name] = {"n": len(rs), "win": round(sum(1 for r in rs if r > 0) / len(rs) * 100) if rs else None,
                      "avg": round(sum(rs) / len(rs), 2) if rs else None}
    return summ


# ============================================================ ana iş
def run():
    st = load_state()
    errors = []
    t0 = now_ms()

    # 1) balina listesi (istikrar kontrollü)
    sel_due = time.time() - st.get("whales_updated", 0) > C["WHALE_REFRESH_HOURS"] * 3600 or not st["whales"] \
        or st.get("sel_v") != 10 or not st.get("sel_complete", True)
    if sel_due and (not st["whales"] or t0 - st.get("sel_last", 0) >= C["SELECT_EVERY_SEC"] * 1000):
        st["sel_last"] = t0
        try:
            whales, n, nchk, nbad, why, complete = pick_whales(errors, st)
            st["sel_complete_prev"] = st.get("sel_complete") and st.get("sel_v") == 10
            st["sel_complete"] = complete
            if whales:
                old = {w["addr"] for w in st["whales"]}
                for i, w in enumerate(whales, 1):
                    if old and complete and st.get("sel_complete_prev") and w["addr"] not in old:
                        st["news"].append({"t": t0, "type": "sistem", "rank": i, "addr": w["addr"],
                                           "verb": f"Listeye yeni balina girdi (aylık %{w['month_roi']*100:+.0f}, "
                                                   f"istikrar %{w['consistency']*100:.0f})"})
                if {w["addr"] for w in whales} != old:
                    st["set_changed_t"] = t0   # balina listesi değişti: eski geçmişle kıyas yapılmaz
                st["whales"], st["whales_updated"] = whales, time.time()
                st["sel_v"] = 10
                st["candidates"], st["checked"], st["rejected"], st["reject_why"] = n, nchk, nbad, why
        except Exception as e:
            errors.append(f"liderlik tablosu alınamadı: {e}")
    whales = st["whales"]
    if not whales:
        raise RuntimeError("Balina listesi boş: " + "; ".join(errors))

    # 2) piyasa verisi: fiyat, fonlama, açık pozisyon, 24s değişim
    mkt = {}
    try:
        meta, ctxs = post_info({"type": "metaAndAssetCtxs"})
        for u, cx in zip(meta["universe"], ctxs):
            try:
                mark = float(cx.get("markPx") or 0)
                prev = float(cx.get("prevDayPx") or 0)
                mkt[u["name"]] = {"price": mark,
                                  "chg24": round((mark / prev - 1) * 100, 2) if prev else None,
                                  "funding_apr": round(float(cx.get("funding") or 0) * 24 * 365 * 100, 1),
                                  "oi_usd": round(float(cx.get("openInterest") or 0) * mark),
                                  "vol24": round(float(cx.get("dayNtlVlm") or 0)),
                                  "max_lev": u.get("maxLeverage")}
            except Exception:
                pass
    except Exception as e:
        errors.append(f"piyasa verisi: {e}")
    mids = {k: float(v) for k, v in post_info({"type": "allMids"}).items() if not k.startswith("@")}
    stock_rank = {}
    for dx in C["STOCK_DEXS"]:
        try:
            mids.update({k: float(v) for k, v in post_info({"type": "allMids", "dex": dx}).items()})
            sc_ = st.setdefault("stock_meta", {})
            if t0 - sc_.get("t", 0) > 600_000:
                sm, sctx = post_info({"type": "metaAndAssetCtxs", "dex": dx})
                sc_.update(t=t0, rows=[[u["name"], float(c.get("dayNtlVlm") or 0), u.get("maxLeverage")]
                                       for u, c in zip(sm["universe"], sctx) if not u.get("isDelisted")])
            rows = sorted(sc_.get("rows", []), key=lambda r: -r[1])[:C["STOCK_RANK_COUNT"]]
            stock_rank.update({r[0]: i for i, r in enumerate(rows, len(stock_rank) + 1)})
        except Exception as e:
            errors.append(f"hisse fiyatları ({dx}): {e}")

    # 3) balinalar — bütün istekler önce PARALEL yapılır, sonra sonuçlar işlenir
    jobs = []
    for w in whales:
        a = w["addr"]
        jobs.append((a, "ana")); jobs += [(a, dx) for dx in C["STOCK_DEXS"]]
        sc0 = st.setdefault("spot_cache", {}).get(a)
        if not (sc0 and t0 - sc0["t"] < C["SPOT_EVERY_SEC"] * 1000):
            jobs.append((a, "spot"))
        if t0 - st.get("fills_run", {}).get(a, 0) >= C["FILLS_EVERY_SEC"] * 1000:
            jobs.append((a, "fills"))

    def fetch(job):
        a, kind = job
        if kind == "ana":
            return post_info({"type": "clearinghouseState", "user": a})
        if kind == "spot":
            return post_info({"type": "spotClearinghouseState", "user": a})
        if kind == "fills":
            since_ = st["last_fill"].get(a) or (t0 - DAY)
            return post_info({"type": "userFillsByTime", "user": a, "startTime": int(since_) + 1, "aggregateByTime": True})
        return post_info({"type": "clearinghouseState", "user": a, "dex": kind})
    pre = pmap(fetch, jobs, workers=12)
    for (a, kind), (ok, v) in pre.items():
        if ok and kind == "spot":
            st["spot_cache"][a] = {"t": t0, "d": v}

    wout = []
    for rank, w in enumerate(whales, 1):
        addr = w["addr"]
        ok, d = pre.get((addr, "ana"), (False, "yok"))
        if not ok:
            errors.append(f"{addr[:8]} pozisyon: {d}")
            continue
        av = float(d.get("marginSummary", {}).get("accountValue", 0) or 0)
        aps_all = list(d.get("assetPositions", []))
        for dx in C["STOCK_DEXS"]:
            ok, dd = pre.get((addr, dx), (False, "yok"))
            if not ok:
                errors.append(f"{addr[:8]} hisse pozisyon: {dd}")
                aps_all = None
                break
            aps_all += dd.get("assetPositions", [])
            av += float(dd.get("marginSummary", {}).get("accountValue", 0) or 0)
        if aps_all is None:
            continue
        pos = []
        for ap in aps_all:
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
        # ---- spot hedge: elinde spot coin varken aynı coinde short = sigorta, düşüş tahmini değil
        spot, spot_usdc = {}, 0.0
        sc = st.setdefault("spot_cache", {}).get(addr)
        try:
            if sc:
                sd = sc["d"]
            else:
                raise RuntimeError("spot verisi alınamadı")
            for b in sd.get("balances", []):
                nm, tot = b.get("coin", ""), float(b.get("total") or 0)
                if nm in ("USDC", "USDT0", "USDH", "USDE") and tot > 0:
                    spot_usdc += tot
                    continue
                if tot <= 0:
                    continue
                for cand in (nm, nm[1:] if nm.startswith("U") and len(nm) > 2 else None):
                    if cand and cand in mids:
                        spot[cand] = spot.get(cand, 0) + tot * mids[cand]
                        break
        except Exception as e:
            errors.append(f"{addr[:8]} spot: {e}")
        if len(pos) > C["MAX_POSITIONS"]:                     # canlıda robot gibi davranıyor: sinyale katma
            print(f"{addr[:8]} {len(pos)} pozisyonla robot hesap gibi, bu tur sayılmadı")
            continue
        for p in pos:
            p["spot_hedge"] = round(min(p["usd"], spot.get(p["coin"], 0))) if p["side"] == "SHORT" else 0
        av = av + spot_usdc                                   # birleşik hesapta USDC spot tarafında durur
        # hisse/emtia pozisyonları: kendi aralarında hedge hesabı (kripto ile karıştırma)
        spos = [p for p in pos if ":" in p["coin"]]
        if spos:
            sL = sum(p["usd"] for p in spos if p["side"] == "LONG"); sS = sum(p["usd"] for p in spos if p["side"] == "SHORT")
            smaj = "LONG" if sL > sS else "SHORT" if sS > sL else None
            for p in spos:
                p["is_hedge"] = smaj is not None and p["side"] != smaj and min(sL, sS) / max(sL, sS) >= 0.3
                p["hedge"], p["dir"] = (p["usd"], 0) if p["is_hedge"] else (0, p["usd"])
                px_ = mids.get(p["coin"])
                p["liq_dist"] = round(abs(p["liq"] / px_ - 1) * 100, 1) if p["liq"] and px_ else None
        cpos = [p for p in pos if ":" not in p["coin"]]
        all_pos, pos = pos, cpos
        L = sum(p["usd"] for p in pos if p["side"] == "LONG")
        S = sum(p["usd"] for p in pos if p["side"] == "SHORT")
        S_eff = sum(p["usd"] - p["spot_hedge"] for p in pos if p["side"] == "SHORT")
        hr = min(L, S_eff) / max(L, S_eff) if max(L, S_eff) else 0.0
        major = "LONG" if L > S_eff else "SHORT" if S_eff > L else None
        for p in pos:
            eff = p["usd"] - p["spot_hedge"]
            if major is None:
                p["hedge"], p["dir"] = p["usd"], 0
            elif p["side"] == major:
                p["hedge"], p["dir"] = round(p["spot_hedge"] + eff * hr), round(eff * (1 - hr))
            else:
                p["hedge"], p["dir"] = p["usd"], 0
            p["is_hedge"] = p["side"] != major or p["spot_hedge"] >= p["usd"] * 0.5
            px = mids.get(p["coin"])
            p["liq_dist"] = round(abs(p["liq"] / px - 1) * 100, 1) if p["liq"] and px else None
        pos = all_pos
        spot_h = sum(p["spot_hedge"] for p in pos)
        hr_show = max(hr, min(1.0, spot_h / max(S, 1)) if S else 0)
        htype = ("Pozisyon yok" if not pos else "Tam hedge" if hr_show >= 0.8 else
                 "Kısmi hedge" if hr_show >= 0.3 else "Tek yönlü")
        # ---- ANLIK AKIŞ: pozisyonlardaki değişim (her turda, ~1 dakika gecikme)
        snap = st.setdefault("snap", {})
        prev = snap.get(addr)
        cur = {}
        for ap in aps_all:
            pp_ = ap.get("position", {})
            if float(pp_.get("szi") or 0):
                cur[pp_["coin"]] = float(pp_["szi"])
        if prev is not None:
            for coin in set(prev) | set(cur):
                dsz = cur.get(coin, 0.0) - prev.get(coin, 0.0)
                mpx = mids.get(coin)
                if dsz and mpx and abs(dsz) * mpx >= 1000:
                    st["flows"].append([t0, coin, round(dsz * mpx), rank, addr, mpx])
        snap[addr] = cur
        # pozisyon ne zamandan beri açık (yön değişirse yeniden başlar; ilk gördüğümüzde bilinmiyor = 0)
        ps = st.setdefault("pos_since", {})
        known = addr in ps
        mine = ps.setdefault(addr, {})
        for coin, szi in cur.items():
            dnow = 1 if szi > 0 else -1
            if coin not in mine or mine[coin][0] != dnow:
                mine[coin] = [dnow, t0 if (known and prev is not None) else 0]
        for coin in [c_ for c_ in mine if c_ not in cur]:
            del mine[coin]
        for p in pos:
            p["since"] = (mine.get(p["coin"]) or [0, 0])[1]       # 0 = takibe başlamadan önce açılmış
        # ---- işlem geçmişi: sadece haberler için, birkaç dakikada bir
        if (addr, "fills") in pre:
            st.setdefault("fills_run", {})[addr] = t0
            try:
                ok_f, fills = pre[(addr, "fills")]
                if not ok_f:
                    raise fills
                if isinstance(fills, list) and fills:
                    st["news"].extend(process_fills(w, rank, [f for f in fills if ":" not in f.get("coin", "")], major, None))
                    st["last_fill"][addr] = max(f["time"] for f in fills)
                elif not st["last_fill"].get(addr):
                    st["last_fill"][addr] = t0
            except Exception as e:
                errors.append(f"{addr[:8]} işlemler: {e}")
        wout.append({**{k: w.get(k, 0) for k in ("addr", "name", "month_roi", "week_roi", "month_pnl",
                                                  "alltime_pnl", "consistency", "win_days", "days",
                                                  "max_dd", "weight", "pf", "win_rate", "closes",
                                                  "realized30", "open_loss", "hides_losses", "months",
                                                  "win_months", "month_ratio", "age_days", "dd_all", "proven",
                                                  "perp_pnl_all", "puan", "puan_parts", "fees30", "funding30",
                                                  "net30", "hold_h", "avg_down", "top3_share", "coin_stats",
                                                  "pnl90", "roi90")},
                     "spot_hedge": spot_h, "spot": {k: round(v) for k, v in spot.items() if v >= 50_000},
                     "rank": rank, "av": round(av or w["av"]), "pos": pos,
                     "long_usd": L, "short_usd": S, "hedge_ratio": round(hr_show, 3), "major": major,
                     "hedge_type": htype, "net_pct": round((L - S) / (L + S) * 100, 1) if L + S else 0,
                     "exposure": round(sum(p["usd"] for p in pos) / av, 2) if av else 0})
    st["flows"] = [f for f in st["flows"] if f[0] >= t0 - 2 * DAY]

    # 4) coin özeti
    agg = {}
    for w in wout:
        for p in w["pos"]:
            if ":" in p["coin"]:
                continue                                         # hisse/emtia: coin tablosuna girmez
            wt = w.get("weight") or 1
            cs_ = (w.get("coin_stats") or {}).get(p["coin"])
            if cs_ and cs_[1] >= 5:                              # bu balina bu coinde nasıl?
                wt *= 0.5 if cs_[0] < 0 else 1.15
            a = agg.setdefault(p["coin"], {"long_n": 0, "short_n": 0, "long_usd": 0, "short_usd": 0,
                                           "long_ew": 0.0, "short_ew": 0.0, "long_upnl": 0, "short_upnl": 0,
                                           "dir_long": 0, "dir_short": 0, "hedge_long": 0, "hedge_short": 0,
                                           "w_long": 0.0, "w_short": 0.0, "liq": [], "who": []})
            k = "long" if p["side"] == "LONG" else "short"
            a[k + "_n"] += 1
            a[k + "_usd"] += p["usd"]
            a[k + "_ew"] += p["usd"] * p["entry"]
            a[k + "_upnl"] += p["upnl"]
            a["dir_" + k] += p["dir"]
            a["hedge_" + k] += p["hedge"]
            a["w_" + k] += p["dir"] * wt
            if p["liq_dist"] is not None and p["liq_dist"] <= 5:
                a["liq"].append((p["side"], p["usd"], p["liq_dist"]))
            since_ = st.get("pos_since", {}).get(w["addr"], {}).get(p["coin"])
            a["who"].append({"rank": w["rank"], "side": p["side"], "usd": p["usd"], "entry": p["entry"],
                             "since": since_[1] if since_ else 0,
                             "lev": p["lev"], "upnl": p["upnl"], "is_hedge": p["is_hedge"],
                             "spot_hedge": p["spot_hedge"], "addr": w["addr"],
                             "liq_dist": p["liq_dist"], "weight": wt})
    flow24 = {}
    fresh_raw = {}
    for f in st["flows"]:
        t, coin, usd = f[0], f[1], f[2]
        if t >= t0 - DAY:
            flow24[coin] = flow24.get(coin, 0) + usd
        if len(f) >= 6 and t >= t0 - C["FRESH_HOURS"] * H:
            d = fresh_raw.setdefault(coin, {}).setdefault(f[4], [0.0, 0.0, 0.0, t, t])   # net$, |$|*px, |$|, ilk, son
            d[0] += usd; d[1] += abs(usd) * f[5]; d[2] += abs(usd)
            d[3] = min(d[3], t); d[4] = max(d[4], t)

    order = sorted(agg, key=lambda c: -(agg[c]["long_usd"] + agg[c]["short_usd"]))
    chosen = list(C["ALWAYS_COINS"])
    for c in order:
        if len(chosen) >= C["COIN_COUNT"]:
            break
        if c not in chosen:
            chosen.append(c)

    empty = {"long_n": 0, "short_n": 0, "long_usd": 0, "short_usd": 0, "long_ew": 0, "short_ew": 0,
             "long_upnl": 0, "short_upnl": 0, "dir_long": 0, "dir_short": 0, "hedge_long": 0,
             "hedge_short": 0, "w_long": 0, "w_short": 0, "liq": [], "who": []}
    coins = []
    nw = max(len(wout), 1)
    for c in chosen:
        a = agg.get(c, empty)
        m = mkt.get(c, {})
        tot = a["long_usd"] + a["short_usd"]
        pct = a["long_usd"] / tot * 100 if tot else 50.0
        n_tot = a["long_n"] + a["short_n"]
        cnt_pct = a["long_n"] / n_tot * 100 if n_tot else 50.0
        dtot = a["dir_long"] + a["dir_short"]
        dpct = a["dir_long"] / dtot * 100 if dtot else None
        wtot = a["w_long"] + a["w_short"]
        wpct = a["w_long"] / wtot * 100 if wtot else (dpct if dpct is not None else pct)
        price = mids.get(c) or m.get("price", 0)
        side = "LONG" if wpct >= 50 else "SHORT"
        dom = max(wpct, 100 - wpct)
        same_dir = (wpct >= 50) == (cnt_pct >= 50)
        agree_n = a["long_n"] if side == "LONG" else a["short_n"]
        label = ("Balina yok" if tot == 0 else f"Güçlü {side}" if dom >= 80 and same_dir and agree_n >= 3
                 else f"{side} ağırlıklı" if dom >= 65 and same_dir else "Kararsız")
        # geçmiş: [oran, long$, short$] ve piyasa [oi, fonlama]
        if tot:
            add_hist(st["hist"], c, t0, [round(pct, 1), round(a["long_usd"]), round(a["short_usd"])])
        if m:
            add_hist(st["mkt_hist"], c, t0, [m["oi_usd"], m["funding_apr"]])
        p1h = val_at(st["hist"], c, t0 - H)
        p24 = val_at(st["hist"], c, t0 - DAY)
        oi24 = val_at(st["mkt_hist"], c, t0 - DAY)
        fund_avg = None
        mh = [p[2] for p in st["mkt_hist"].get(c, []) if p[0] >= t0 - 7 * DAY]
        if len(mh) >= 6:
            fund_avg = round(sum(mh) / len(mh), 1)
        if (tot >= 5_000_000 and n_tot >= 3 and p1h is not None
                and abs(pct - p1h) >= C["SHIFT_NEWS_POINTS"] and t0 - st["last_shift"].get(c, 0) > 3 * H):
            st["last_shift"][c] = t0
            st["news"].append({"t": t0, "type": "oran", "coin": c,
                               "verb": f"balina oranı 1 saatte %{p1h:.0f} LONG → %{pct:.0f} LONG oldu",
                               "big": abs(pct - p1h) >= 30})
        liq_l = [x for x in a["liq"] if x[0] == "LONG"]
        liq_s = [x for x in a["liq"] if x[0] == "SHORT"]
        liq_main = max([liq_l, liq_s], key=lambda z: sum(x[1] for x in z))
        apr = m.get("funding_apr")
        crowd = None
        if apr is not None:
            crowd = ("Kalabalık LONG" if apr > 30 else "Kalabalık SHORT" if apr < -5 else "Dengeli")
        row = {
            "coin": c, "price": price, "label": label,
            "long_pct": round(pct, 1), "short_pct": round(100 - pct, 1),
            "long_n": a["long_n"], "short_n": a["short_n"], "none_n": nw - n_tot,
            "long_usd": a["long_usd"], "short_usd": a["short_usd"],
            "long_entry": a["long_ew"] / a["long_usd"] if a["long_usd"] else None,
            "short_entry": a["short_ew"] / a["short_usd"] if a["short_usd"] else None,
            "long_upnl": a["long_upnl"], "short_upnl": a["short_upnl"],
            "dir_long_pct": round(dpct, 1) if dpct is not None else None,
            "w_long_pct": round(wpct, 1),
            "dir_long": round(a["dir_long"]), "dir_short": round(a["dir_short"]),
            "hedge_usd": round(a["hedge_long"] + a["hedge_short"]),
            "hedge_long": round(a["hedge_long"]), "hedge_short": round(a["hedge_short"]),
            "flow24": round(flow24.get(c, 0)),
            "chg24": m.get("chg24"), "funding_apr": apr, "funding_avg7": fund_avg, "crowd": crowd,
            "oi_usd": m.get("oi_usd"), "oi_chg24": round((m["oi_usd"] / oi24 - 1) * 100, 1) if m and oi24 else None,
            "vol24": m.get("vol24"), "max_lev": m.get("max_lev"),
            "liq_near_n": len(liq_main), "liq_near_usd": sum(x[1] for x in liq_main),
            "liq_near_side": liq_main[0][0] if liq_main else None,
            "liq_near_min": min((x[2] for x in liq_main), default=None),
            "chg1h": round(pct - p1h, 1) if p1h is not None else None,
            "chg24h": round(pct - p24, 1) if p24 is not None else None,
            "spark": (lambda h_: h_[::max(1, len(h_) // 72)][-72:])([p[1] for p in st["hist"].get(c, []) if p[0] >= t0 - DAY]),
            "who": sorted(a["who"], key=lambda x: -x["usd"]),
        }
        # ---- ÇOĞUNLUĞUN EVRESİ: taze mi, olgun mu, yorgun mu (kâr alıyor), dönüş mü başlıyor
        evre = None
        real = [x for x in a["who"] if not x["is_hedge"]]
        if real:
            M = "LONG" if wpct >= 50 else "SHORT"
            mside = [x for x in real if x["side"] == M]
            oside = [x for x in real if x["side"] != M]
            m_usd = sum(x["usd"] for x in mside) or 1
            fresh_usd = sum(x["usd"] for x in mside if x["since"] and t0 - x["since"] <= 48 * H)
            # büyüme ve zirveden düşüş: SADECE şu an çoğunlukta olan balinaların kendi işlem akışından
            # (balina listesi değişse de bozulmaz)
            sg_ = 1 if M == "LONG" else -1
            maddrs = {x["addr"] for x in mside}
            cur_side = sum(x["usd"] for x in mside)
            fl_ = sorted((f for f in st["flows"] if len(f) >= 6 and f[1] == c and f[4] in maddrs
                          and f[0] >= t0 - 2 * DAY), key=lambda f: -f[0])
            v_, vals_, val24 = cur_side, [cur_side], None
            for f in fl_:
                if val24 is None and f[0] < t0 - DAY:
                    val24 = v_
                v_ -= sg_ * f[2]
                vals_.append(max(v_, 0))
            if val24 is None:
                val24 = v_
            growth24 = min(cur_side / val24 - 1, 5.0) if val24 > cur_side * 0.05 else (5.0 if cur_side > 0 else None)
            peak72 = max(vals_) or 1
            dd72 = cur_side / peak72 - 1
            fresh_usd = max(fresh_usd, cur_side - max(v_, 0))      # son 48 saatte net giren para
            new_min = [x for x in oside if x["since"] and t0 - x["since"] <= DAY and x["usd"] >= 100_000]
            new_min_usd = sum(x["usd"] for x in new_min)
            fresh_share = fresh_usd / m_usd
            if dd72 <= -0.25 and (growth24 is None or growth24 < 0):
                phase = "dönüş başlıyor" if len(new_min) >= 2 and new_min_usd >= 500_000 else "yorgun çoğunluk"
            elif fresh_share >= 0.30 or (growth24 is not None and growth24 >= 0.15):
                phase = "taze çoğunluk"
            else:
                phase = "olgun çoğunluk"
            evre = {"side": M, "n": len(mside), "against": len(oside), "phase": phase,
                    "fresh_share": round(fresh_share, 2), "growth24": round(growth24, 3) if growth24 is not None else None,
                    "dd72": round(dd72, 3), "new_min": len(new_min), "new_min_usd": round(new_min_usd),
                    "addrs": sorted({x["addr"] for x in mside}), "min_addrs": sorted({x["addr"] for x in new_min}),
                    "known_age": round(sum(1 for x in mside if x["since"]) / max(len(mside), 1), 2),
                    "entry": (a["long_ew"] / a["long_usd"] if M == "LONG" and a["long_usd"] else
                              a["short_ew"] / a["short_usd"] if a["short_usd"] else None)}
        row["evre"] = evre
        # ---- toplu giriş: son X saatte kaç farklı balina aynı yöne ne kadar para soktu
        fr = fresh_raw.get(c, {})
        best = None
        for sgn_, side_ in ((1, "LONG"), (-1, "SHORT")):
            ws = {a_: v for a_, v in fr.items() if v[0] * sgn_ >= C["FRESH_MIN_WHALE_USD"]}
            usd_ = sum(v[0] * sgn_ for v in ws.values())
            if ws and (best is None or usd_ > best["usd"]):
                gross = sum(v[2] for v in ws.values())
                best = {"side": side_, "whales": len(ws), "usd": round(usd_), "addrs": sorted(ws),
                        "avg_px": (sum(v[1] for v in ws.values()) / gross) if gross else None,
                        "first_t": min(v[3] for v in ws.values()), "last_t": max(v[4] for v in ws.values())}
        if best:
            best["trigger"] = best["whales"] >= C["FRESH_MIN_WHALES"] and best["usd"] >= C["FRESH_MIN_USD"]
        row["fresh"] = best
        score, sside, parts, notes = opportunity(row)
        row.update({"score": score, "sig_side": sside, "parts": parts, "notes": notes})
        if best and best["trigger"] and t0 - st.setdefault("last_fresh", {}).get(c + best["side"], 0) > C["FRESH_HOURS"] * H:
            st["last_fresh"][c + best["side"]] = t0
            st["news"].append({"t": t0, "type": "toplu", "coin": c, "side": best["side"],
                               "verb": f"TOPLU GİRİŞ: {best['whales']} balina son {C['FRESH_HOURS']} saatte "
                                       f"{best['usd']/1e6:.1f}M$ {best['side']} açtı", "big": True})
        coins.append(row)

    # 5) sinyal karnesi
    summary = update_signals(st, coins, mids, t0)

    # 6) haberleri temizle
    cutoff = t0 - C["NEWS_KEEP_DAYS"] * DAY
    seen, news = set(), []
    for n in sorted(st["news"], key=lambda x: -x["t"]):
        key = (n["t"], n.get("addr"), n.get("coin"), n.get("verb"))
        if n["t"] < cutoff or key in seen:
            continue
        seen.add(key)
        news.append(n)
    st["news"] = news[:700]

    total_l = sum(w["long_usd"] for w in wout)
    total_s = sum(w["short_usd"] for w in wout)
    dir_l = sum(p["dir"] for w in wout for p in w["pos"] if p["side"] == "LONG")
    dir_s = sum(p["dir"] for w in wout for p in w["pos"] if p["side"] == "SHORT")
    out = {
        "version": 3, "updated": t0, "errors": errors, "whale_count": len(wout),
        "stock_rank": stock_rank,
        "coin_rank": {c: i for i, c in enumerate(sorted(mkt, key=lambda c: -(mkt[c].get("vol24") or 0))[:C["COIN_RANK_COUNT"]], 1)},
        "candidates": st.get("candidates"), "checked": st.get("checked"),
        "whales_updated": int(st.get("whales_updated", 0) * 1000),
        "overall": {"long_usd": total_l, "short_usd": total_s,
                    "long_pct": round(total_l / (total_l + total_s) * 100, 1) if total_l + total_s else 50,
                    "dir_long_pct": round(dir_l / (dir_l + dir_s) * 100, 1) if dir_l + dir_s else 50,
                    "hedge_usd": sum(p["hedge"] for w in wout for p in w["pos"]),
                    "hedged_whales": sum(1 for w in wout if w["hedge_ratio"] >= 0.3),
                    "full_hedge_whales": sum(1 for w in wout if w["hedge_ratio"] >= 0.8),
                    "btc_chg24": mkt.get("BTC", {}).get("chg24"),
                    "rejected": st.get("rejected"), "reject_why": st.get("reject_why"),
                    "sel_complete": st.get("sel_complete"),
                    "flow24": sum(flow24.values())},
        "coins": coins, "whales": wout, "news": st["news"][:300],
        "signals": sorted(st["signals"], key=lambda s: -s["t"])[:150], "scorecard": summary,
        "config": {k: C[k] for k in ("MIN_NEWS_USD", "BIG_NEWS_USD", "WHALE_COUNT", "COIN_COUNT",
                                      "SIGNAL_MIN_SCORE", "SIGNAL_END_SCORE", "MIN_CONSISTENCY",
                                      "SIGNAL_MIN_WHALES", "SIGNAL_MIN_USD")},
    }
    save_json(OUT_FILE, out)
    save_json(BACKUP_DATA, out)
    save_json(STATE_FILE, st)
    print(f"Tamam: {len(wout)} balina, {len(coins)} coin, {len(st['news'])} haber, "
          f"{summary['active']} aktif sinyal, {len(errors)} uyarı")
    for e in errors[:10]:
        print("  uyarı:", e)
    # kısa özet (GitHub Actions kaydında görünür)
    for w in wout:
        print(f"  balina #{w['rank']}: {'KANITLI ' if w.get('proven') else ''}yaş {w.get('age_days')}g ay {w.get('win_months')}/{w.get('months')} dd_tüm {w.get('dd_all')} "
              f"pf {w.get('pf')} kazanma {w.get('win_rate')} kapanış {w.get('closes')} spot-hedge {w.get('spot_hedge')} "
              f"aylık %{w['month_roi']*100:.0f} istikrar {w.get('win_days')}/{w.get('days')} "
              f"ağırlık {w.get('weight')} düşüş {w.get('max_dd')} {w['hedge_type']} poz={len(w['pos'])}")
    for c in sorted(coins, key=lambda c: -c["score"])[:12]:
        print(f"  coin {c['coin']}: skor {c['score']} {c['sig_side']} L{c['long_n']}/S{c['short_n']} {c['parts']} "
              f"fon %{c['funding_apr']} akış {c['flow24']} 24s %{c['chg24']} taze {c['fresh']} {c['notes']}")


def main():
    os.makedirs(STATE_DIR, exist_ok=True)
    os.makedirs(SITE_DIR, exist_ok=True)
    try:
        run()
    except Exception as e:
        traceback.print_exc()
        if os.path.exists(BACKUP_DATA):
            with open(BACKUP_DATA, encoding="utf-8") as f:
                out = json.load(f)
        else:
            out = {"updated": 0, "coins": [], "whales": [], "news": [], "overall": {}}
        out["errors"] = [f"Son güncelleme başarısız: {e}"]
        save_json(OUT_FILE, out)


if __name__ == "__main__":
    main()
