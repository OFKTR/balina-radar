import json, sys, time, collections
sys.path.insert(0, "scripts")
import vip_test as V
data = json.load(open(sys.argv[1]))
dexs = V.post({"type": "perpDexs"})
print("alt borsalar:", [d["name"] if d else "(ana)" for d in dexs][:20])
for dx in ("xyz",):
    meta, ctxs = V.post({"type": "metaAndAssetCtxs", "dex": dx})
    rows = []
    for u, c in zip(meta["universe"], ctxs):
        rows.append((u["name"], float(c.get("dayNtlVlm") or 0), float(c.get("openInterest") or 0) * float(c.get("markPx") or 0),
                     u.get("maxLeverage"), u.get("onlyIsolated"), u.get("marginMode"), u.get("szDecimals")))
    rows.sort(key=lambda r: -r[1])
    print(f"\n{dx}: {len(rows)} piyasa. hacme göre ilk 50:")
    for r in rows[:50]:
        print(f"  {r[0]:16} hacim {r[1]/1e6:8.1f}M  OI {r[2]/1e6:7.1f}M  maxlev {r[3]}  sadece izole {r[4]} mod {r[5]}")
now = int(time.time() * 1000)
held, traded = collections.Counter(), collections.Counter()
for w in data["whales"]:
    a = w["addr"]
    try:
        cs = V.post({"type": "clearinghouseState", "user": a, "dex": "xyz"})
        ps = [p["position"] for p in cs.get("assetPositions", []) if float(p["position"].get("szi") or 0)]
        for p in ps:
            held[a[:8]] += 1
        f = V.post({"type": "userFillsByTime", "user": a, "startTime": now - 30 * V.DAY, "aggregateByTime": True})
        n_h = sum(1 for x in f if ":" in x["coin"]); n_all = len(f)
        traded[a[:8]] = (n_h, n_all)
        if ps or n_h:
            print(f"{a[:10]} puan {w.get('puan')}: şu an {len(ps)} hisse/emtia pozisyonu "
                  f"({', '.join(p['coin']+' '+str(round(abs(float(p['szi'])*float(p['entryPx']))/1e3))+'K' for p in ps[:5])}); son 30 gün işlemlerinin {n_h}/{n_all}'i bu piyasalarda")
    except Exception as e:
        print("!", a[:8], e)
    time.sleep(0.6)
print(f"\n{len(data['whales'])} balinadan {sum(1 for a,v in traded.items() if v[0])} tanesi son 30 günde hisse/emtia işlemi yapmış, {len(held)} tanesinde şu an açık pozisyon var")
