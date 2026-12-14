// Hyperliquid emir imzalama (tarayıcıda). Resmi Python SDK'daki sign_l1_action ile aynı hesap.
// Kütüphaneler dışarıdan verilir: tarayıcıda jsdelivr, testte npm.
// Anahtar sadece bu cihazda kullanılır; hiçbir yere gönderilmez, sadece imza gönderilir.

export function makeHL({ Wallet, keccak256, getBytes, Signature, encode }) {
  const MAINNET = true;

  // SDK float_to_wire: 8 ondalığa yuvarla, sondaki sıfırları at
  function floatToWire(x) {
    let r = Number(x).toFixed(8);
    if (Math.abs(parseFloat(r) - x) >= 1e-12) throw new Error("yuvarlama hatası: " + x);
    if (r.includes(".")) r = r.replace(/0+$/, "").replace(/\.$/, "");
    if (r === "-0") r = "0";
    return r;
  }

  // fiyat: en fazla 5 anlamlı basamak ve (6 - szDecimals) ondalık (perp kuralı)
  function roundPx(px, szDecimals) {
    if (Number.isInteger(px)) return px;
    const p5 = parseFloat(Number(px).toPrecision(5));
    const d = Math.max(0, 6 - szDecimals);
    return parseFloat(p5.toFixed(d));
  }
  function roundSz(sz, szDecimals) {
    const f = 10 ** szDecimals;
    return Math.floor(sz * f + 1e-9) / f;
  }

  function orderTypeWire(t) {
    if (t.limit) return { limit: { tif: t.limit.tif } };
    if (t.trigger) return { trigger: { isMarket: t.trigger.isMarket, triggerPx: floatToWire(t.trigger.triggerPx), tpsl: t.trigger.tpsl } };
    throw new Error("emir tipi yok");
  }

  function orderWire(o) {
    const w = { a: o.asset, b: o.isBuy, p: floatToWire(o.limitPx), s: floatToWire(o.sz), r: o.reduceOnly, t: orderTypeWire(o.orderType) };
    if (o.cloid) w.c = o.cloid;                      // 0x + 32 hex: emre iliştirilen kimlik (bot "balinayla çık" isteğini buradan okur)
    return w;
  }

  function actionHash(action, nonce) {
    const packed = encode(action);
    const buf = new Uint8Array(packed.length + 9);
    buf.set(packed, 0);
    const dv = new DataView(buf.buffer);
    dv.setBigUint64(packed.length, BigInt(nonce), false);
    buf[packed.length + 8] = 0; // vault yok
    return keccak256(buf);
  }

  async function signL1(wallet, action, nonce) {
    const connectionId = actionHash(action, nonce);
    const domain = { chainId: 1337, name: "Exchange", verifyingContract: "0x0000000000000000000000000000000000000000", version: "1" };
    const types = { Agent: [{ name: "source", type: "string" }, { name: "connectionId", type: "bytes32" }] };
    const sig = await wallet.signTypedData(domain, types, { source: MAINNET ? "a" : "b", connectionId });
    const s = Signature.from(sig);
    return { r: s.r, s: s.s, v: s.v };
  }

  const act = {
    order: (orders, grouping = "na") => ({ type: "order", orders: orders.map(orderWire), grouping }),
    leverage: (asset, leverage, isCross = false) => ({ type: "updateLeverage", asset, isCross, leverage }),
    cancel: (list) => ({ type: "cancel", cancels: list.map((c) => ({ a: c.asset, o: c.oid })) }),
  };

  async function send(key, action, url = "https://api.hyperliquid.xyz/exchange") {
    const wallet = new Wallet(key);
    const nonce = Date.now();
    const signature = await signL1(wallet, action, nonce);
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action, nonce, signature, vaultAddress: null }) });
    const j = await r.json().catch(() => ({ status: "err", response: "borsa cevabı okunamadı (" + r.status + ")" }));
    return j;
  }

  return { floatToWire, roundPx, roundSz, orderWire, actionHash, signL1, act, send, address: (key) => new Wallet(key).address };
}
