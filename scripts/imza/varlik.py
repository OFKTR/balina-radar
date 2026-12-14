import json, inspect, urllib.request
from hyperliquid import info as I
src = inspect.getsource(I.Info.__init__)
print("\n".join(l for l in src.splitlines() if "offset" in l or "perp_dex" in l or "110000" in l or "10000" in l))
def post(b):
    r = urllib.request.Request("https://api.hyperliquid.xyz/info", data=json.dumps(b).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=20).read())
pd = post({"type": "perpDexs"})
print("perpDexs:", [None if d is None else d.get("name") for d in pd])
m = post({"type": "meta", "dex": "xyz"})
u = m["universe"]
print("xyz ilk 5:", [(i, x["name"], x.get("szDecimals"), x.get("maxLeverage"), x.get("onlyIsolated"), x.get("marginMode")) for i, x in enumerate(u[:5])])
from hyperliquid.info import Info
inf = Info(skip_ws=True, perp_dexs=["", "xyz"])
for n in [u[0]["name"], u[3]["name"], "BTC"]:
    print("SDK varlık no:", n, inf.name_to_asset(n))
mc = post({"type": "metaAndAssetCtxs", "dex": "xyz"})
print("ctx örnek:", json.dumps(mc[1][0])[:300])
c = post({"type": "candleSnapshot", "req": {"coin": u[0]["name"], "interval": "1h", "startTime": 1765500000000, "endTime": 1765600000000}})
print("xyz mum:", len(c), json.dumps(c[:1])[:200])
