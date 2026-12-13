"""Gerçek hesabın işlemlerini borsadaki doldurulma kayıtlarından analiz eder (ücret + fonlama dahil NET).
Adres GitHub Secrets'tan gelir, çıktıya yazılmaz."""
import json, os, time, urllib.request, collections

API = "https://api.hyperliquid.xyz/info"
ADDR = os.environ["HL_ADDRESS"].strip()
START = int(time.mktime(time.strptime("2026-12-01", "%Y-%m-%d")) * 1000)


def info(body):
    req = urllib.request.Request(API, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


fills, t = [], START
while True:
    b = info({"type": "userFillsByTime", "user": ADDR, "startTime": t, "aggregateByTime": True})
    if not b:
        break
    fills += b
    if len(b) < 2000:
        break
    t = b[-1]["time"] + 1
fund = info({"type": "userFunding", "user": ADDR, "startTime": START})
bot = json.loads(urllib.request.urlopen("https://raw.githubusercontent.com/OFKTR/balina-radar/veri/bot.json", timeout=20).read())
g = bot["books"]["gercek"]
elle_t = []
for e in g["events"]:
    if "AÇILDI" in e["text"]:
        c = e["text"].split("]")[1].split()[0] if "]" in e["text"] else None
        elle_t.append((c, e["t"], "[elle]" in e["text"]))
for h in g["history"]:
    if h.get("mode"):
        elle_t.append((h["coin"], h["t_open"], h["mode"] == "elle"))

fills.sort(key=lambda f: f["time"])
fsum = collections.defaultdict(float)
for f in fund:
    d = f.get("delta", {})
    fsum[d.get("coin")] += float(d.get("usdc", 0))
trades, cur = [], {}
for f in fills:
    c = f["coin"]; sz = float(f["sz"]) * (1 if f["side"] == "B" else -1)
    st0 = float(f["startPosition"]); end = st0 + sz
    tr = cur.get(c)
    if tr is None and abs(st0) < 1e-12:
        tr = cur[c] = {"coin": c, "side": "LONG" if sz > 0 else "SHORT", "t0": f["time"], "pnl": 0.0, "fee": 0.0,
                       "notional": 0.0, "n": 0}
    if tr is None:
        continue
    tr["pnl"] += float(f["closedPnl"]); tr["fee"] += float(f["fee"]); tr["n"] += 1
    if (sz > 0) == (tr["side"] == "LONG"):
        tr["notional"] += abs(sz) * float(f["px"])
    if abs(end) < 1e-9:
        tr["t1"] = f["time"]; trades.append(tr); del cur[c]
for tr in cur.values():
    tr["t1"] = None; trades.append(tr)


def kim(tr):
    best = None
    for c, t, e in elle_t:
        if c == tr["coin"] and abs(t - tr["t0"]) < 10 * 60_000:
            best = e
    return "SEN" if best else ("BOT" if best is False else "?")


rows = []
for tr in trades:
    tr["kim"] = kim(tr)
    tr["net"] = tr["pnl"] - tr["fee"]
    tr["sure"] = ((tr["t1"] or time.time() * 1000) - tr["t0"]) / 3.6e6
    rows.append(tr)

print(f"\n=== HESAP: {len(fills)} doldurulma, {len(rows)} işlem (açık olanlar dahil) ===")
print(f"{'tarih':12} {'kim':4} {'coin':12} {'yön':5} {'süre':>7} {'büyüklük':>9} {'brüt':>7} {'ücret':>6} {'net':>7}")
for r in rows:
    print(f"{time.strftime('%m-%d %H:%M', time.gmtime(r['t0']/1000 + 3*3600)):12} {r['kim']:4} {r['coin']:12} {r['side']:5} "
          f"{r['sure']:6.1f}s {r['notional']:8.0f}$ {r['pnl']:+7.2f} {r['fee']:6.2f} {r['net']:+7.2f}{'  (AÇIK)' if not r['t1'] else ''}")


def ozet(ad, rs):
    rs = [r for r in rs if r["t1"]]
    if not rs:
        print(f"{ad}: işlem yok"); return
    w = [r for r in rs if r["net"] > 0]; l = [r for r in rs if r["net"] <= 0]
    print(f"{ad:28}: {len(rs):3} işlem | kazanan %{100*len(w)/len(rs):3.0f} | brüt {sum(r['pnl'] for r in rs):+7.2f}$ | "
          f"ücret {sum(r['fee'] for r in rs):5.2f}$ | NET {sum(r['net'] for r in rs):+7.2f}$ | "
          f"ort. kazanç {sum(r['net'] for r in w)/len(w) if w else 0:+.2f}$ ort. kayıp {sum(r['net'] for r in l)/len(l) if l else 0:+.2f}$ | "
          f"ort. süre {sum(r['sure'] for r in rs)/len(rs):.1f}s")


print("\n=== ÖZET (kapanmış işlemler) ===")
ozet("HEPSİ", rows)
ozet("SENİN elle işlemlerin", [r for r in rows if r["kim"] == "SEN"])
ozet("BOTUN işlemleri", [r for r in rows if r["kim"] == "BOT"])
ozet("kimin olduğu belirsiz", [r for r in rows if r["kim"] == "?"])
S = [r for r in rows if r["kim"] == "SEN"]
ozet("sen · 1 saatten kısa", [r for r in S if r["sure"] < 1])
ozet("sen · 1-12 saat", [r for r in S if 1 <= r["sure"] < 12])
ozet("sen · 12 saatten uzun", [r for r in S if r["sure"] >= 12])
ozet("sen · LONG", [r for r in S if r["side"] == "LONG"])
ozet("sen · SHORT", [r for r in S if r["side"] == "SHORT"])
ozet("sen · kripto", [r for r in S if ":" not in r["coin"]])
ozet("sen · hisse", [r for r in S if ":" in r["coin"]])
print(f"\nfonlama toplamı: {sum(fsum.values()):+.2f}$  (eksi = sen ödedin)")
for c, v in sorted(fsum.items(), key=lambda x: x[1])[:8]:
    print(f"   {c}: {v:+.3f}$")
print(f"\nşu anki bakiye {g['equity']:.2f}$ · başlangıç {g['start']:.2f}$ · fark {g['equity']-g['start']:+.2f}$")
