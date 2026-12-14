import json, sys, inspect
from eth_account import Account
from hyperliquid.utils import signing
o = json.loads(sys.stdin.read())
w = Account.from_key("0x0123456789012345678901234567890123456789012345678901234567890123")
N = 1700000000123
hata = 0
print("adres aynı mı:", w.address == o["address"])
print("sayı formatı:", o["fw"], "SDK:", [signing.float_to_wire(x) for x in [1, 0.1, 100000.5, 0.00000001, 12.3, -0.0]])
params = inspect.signature(signing.sign_l1_action).parameters
for k, v in o.items():
    if not isinstance(v, dict) or "action" not in v:
        continue
    a = v["action"]
    if "expires_after" in params:
        sig = signing.sign_l1_action(w, a, None, N, None, True)
        h = signing.action_hash(a, None, N, None)
    else:
        sig = signing.sign_l1_action(w, a, None, N, True)
        h = signing.action_hash(a, None, N)
    same = int(sig["r"], 16) == int(v["r"], 16) and int(sig["s"], 16) == int(v["s"], 16) and sig["v"] == v["v"]
    hs = "0x" + h.hex() == v["hash"] if isinstance(h, bytes) else str(h) == v["hash"]
    print(f"{k:9}: hash {'AYNI' if hs else 'FARKLI'} | imza {'AYNI ✓' if same else 'FARKLI ✗'}")
    hata += (not same)
# SDK'nın kendi order_wire'ı ile karşılaştır
ow = signing.order_request_to_order_wire({"coin": "X", "is_buy": True, "sz": 812, "limit_px": 0.1, "reduce_only": True,
      "order_type": {"trigger": {"isMarket": True, "triggerPx": 0.11, "tpsl": "tp"}}}, 5)
print("SDK order_wire:", json.dumps(ow), "| bizim:", json.dumps(o["stoplu"]["action"]["orders"][2]))
print("SDK order_wire aynı mı:", ow == o["stoplu"]["action"]["orders"][2])
from hyperliquid.utils.types import Cloid
ow2 = signing.order_request_to_order_wire({"coin": "X", "is_buy": True, "sz": 10, "limit_px": 2.5, "reduce_only": False,
      "order_type": {"limit": {"tif": "Ioc"}}, "cloid": Cloid.from_str("0xba1e01000000000000000000000000ab")}, 3)
print("kimlikli order_wire aynı mı:", ow2 == o["kimlikli"]["action"]["orders"][0], ow2)
print("SONUÇ:", "HEPSİ AYNI" if hata == 0 else f"{hata} FARK VAR")
