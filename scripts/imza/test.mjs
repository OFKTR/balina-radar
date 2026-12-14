import { Wallet, keccak256, getBytes, Signature } from "ethers";
import { encode } from "@msgpack/msgpack";
import { makeHL } from "../../site/hl.js";
const H = makeHL({ Wallet, keccak256, getBytes, Signature, encode });
const KEY = "0x0123456789012345678901234567890123456789012345678901234567890123";   // deneme anahtarı (gerçek değil)
const w = new Wallet(KEY);
const N = 1700000000123;
const cases = {
  piyasa: H.act.order([{ asset: 0, isBuy: true, limitPx: 105123.5, sz: 0.00123, reduceOnly: false, orderType: { limit: { tif: "Ioc" } } }]),
  stoplu: H.act.order([
    { asset: 5, isBuy: false, limitPx: 0.12345, sz: 812, reduceOnly: false, orderType: { limit: { tif: "Ioc" } } },
    { asset: 5, isBuy: true, limitPx: 0.14, sz: 812, reduceOnly: true, orderType: { trigger: { isMarket: true, triggerPx: 0.1312, tpsl: "sl" } } },
    { asset: 5, isBuy: true, limitPx: 0.1, sz: 812, reduceOnly: true, orderType: { trigger: { isMarket: true, triggerPx: 0.11, tpsl: "tp" } } }], "normalTpsl"),
  hisse: H.act.order([{ asset: 110003, isBuy: true, limitPx: 181.2, sz: 0.5, reduceOnly: false, orderType: { limit: { tif: "Gtc" } } }]),
  kimlikli: H.act.order([{ asset: 3, isBuy: true, limitPx: 2.5, sz: 10, reduceOnly: false, orderType: { limit: { tif: "Ioc" } }, cloid: "0xba1e01000000000000000000000000ab" }]),
  kaldirac: H.act.leverage(110003, 4, false),
  iptal: H.act.cancel([{ asset: 0, oid: 123456789012 }]),
};
const out = { address: w.address, fw: [1, 0.1, 100000.5, 0.00000001, 12.30000, -0.0].map(H.floatToWire),
  px: [[105123.456, 5], [0.123456, 0], [181.234, 2], [2.345678, 1]].map(([p, d]) => H.roundPx(p, d)) };
for (const [k, a] of Object.entries(cases)) {
  const s = await H.signL1(w, a, N);
  out[k] = { action: a, hash: H.actionHash(a, N), r: BigInt(s.r).toString(16), s: BigInt(s.s).toString(16), v: s.v };
}
console.log(JSON.stringify(out));
