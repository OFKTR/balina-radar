/* ================= BORSA: piyasa listesi, mum grafiği, emir paneli, anında işlem =================
   Emirler bu cihazda, Hyperliquid API cüzdanının anahtarıyla imzalanıp doğrudan borsaya gönderilir.
   Anahtar sadece bu cihazın tarayıcısında (localStorage) durur; hiçbir sunucuya gönderilmez.        */
const BX = { v: "liste", coin: null, iv: "15m", seg: "kripto", ara: "", side: "LONG", tip: "piyasa", m: 0, k: 4, sl: 3, tp: 0, lpx: "", mesaj: null, mt: 0 };
let MK = { list: [], by: {}, t: 0 }, BOO = { oo: [], t: 0 }, CH = null, CHS = null, CHL = [], CHC = { coin: null, iv: null, t: 0, bars: [] }, HLlib = null;
const IVS = [["5m", "5d", 300], ["15m", "15d", 1200], ["1h", "1s", 3600], ["4h", "4s", 14400], ["1d", "1g", 86400]];
const TZ = 3 * 3600;

function anahtar() { try { return localStorage.getItem("hlAnahtar") || "" } catch (e) { return "" } }
function favs() { try { return JSON.parse(localStorage.getItem("bxFav") || "[]") } catch (e) { return [] } }
function favT(c) { const f = favs(), i = f.indexOf(c); i < 0 ? f.push(c) : f.splice(i, 1); try { localStorage.setItem("bxFav", JSON.stringify(f)) } catch (e) { } borsaCiz(true) }
const yuzde = x => `${x >= 0 ? "+" : "−"}${Math.abs(x).toFixed(2)}%`;

async function hlKutu() {
  if (HLlib) return HLlib;
  const [eth, mp, hl] = await Promise.all([
    import("https://cdn.jsdelivr.net/npm/ethers@6.13.4/+esm"),
    import("https://cdn.jsdelivr.net/npm/@msgpack/msgpack@3.0.0-beta2/+esm"),
    import("./hl.js?v=" + SURUM)]);
  HLlib = hl.makeHL({ Wallet: eth.Wallet, keccak256: eth.keccak256, getBytes: eth.getBytes, Signature: eth.Signature, encode: mp.encode });
  return HLlib;
}
function grafikKutu() {
  if (window.LightweightCharts) return Promise.resolve();
  return new Promise((ok, no) => { const s = document.createElement("script"); s.src = "https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"; s.onload = ok; s.onerror = no; document.head.appendChild(s) });
}

/* ---------- piyasa verisi */
async function piyasaGetir() {
  if (Date.now() - MK.t < 12e3) return;
  MK.t = Date.now();
  try {
    const [a, b] = await Promise.all([hlPost({ type: "metaAndAssetCtxs" }), hlPost({ type: "metaAndAssetCtxs", dex: "xyz" })]);
    const list = [];
    const ekle = (meta, ctx, dex) => meta.universe.forEach((u, i) => {
      if (u.isDelisted) return; const c = ctx[i] || {}; const p = +(c.midPx || c.markPx || 0); if (!p) return;
      list.push({ coin: u.name, dex, asset: dex ? 110000 + i : i, sz: u.szDecimals, mx: u.maxLeverage, px: p, prev: +c.prevDayPx || p, vol: +c.dayNtlVlm || 0, fund: +c.funding || 0, oi: (+c.openInterest || 0) * p });
    });
    ekle(a[0], a[1], ""); ekle(b[0], b[1], "xyz");
    MK.list = list; MK.by = Object.fromEntries(list.map(x => [x.coin, x]));
  } catch (e) { MK.t = 0 }
  borsaCiz();
}
async function emirlerGetir() {
  const a = adres(); if (!a || Date.now() - BOO.t < 4e3) return; BOO.t = Date.now();
  try { const [m, x] = await Promise.all([hlPost({ type: "frontendOpenOrders", user: a }), hlPost({ type: "frontendOpenOrders", user: a, dex: "xyz" })]); BOO.oo = [...(m || []), ...(x || [])] } catch (e) { }
}

/* ---------- ana çizim: sadece değişen parçalar yenilenir, grafik korunur */
function borsaCiz(zorla) {
  if (tab != "borsa") return;
  const m = $("#main");
  const key = BX.v + "|" + (BX.coin || "");
  if (m.dataset.bx != key || zorla) {
    if (m.dataset.bx != key) { if (CH) { try { CH.remove() } catch (e) { } CH = null; CHS = null; CHL = [] } }
    m.dataset.bx = key;
    m.innerHTML = BX.v == "liste" ? listeHTML() : coinHTML();
    if (BX.v == "coin") grafikKur();
    if (anahtar()) apiKontrol();
  }
  parcalar();
}
function parcalar() {
  const s = id => document.getElementById(id);
  if (BX.v == "liste") { if (s("bxRows")) s("bxRows").innerHTML = satirlar(); }
  else {
    const x = MK.by[BX.coin];
    if (s("bxHead") && x) s("bxHead").innerHTML = basHTML(x);
    if (s("bxStat") && x) s("bxStat").innerHTML = statHTML(x);
    const odak = document.activeElement && document.activeElement.closest && document.activeElement.closest("#bxForm");
    if (s("bxForm") && !odak) s("bxForm").innerHTML = formHTML(x);
  }
  if (s("bxPoz")) s("bxPoz").innerHTML = pozHTML(BX.v == "coin" ? BX.coin : null);
  if (s("bxMsg")) s("bxMsg").innerHTML = BX.mesaj && Date.now() - BX.mt < 15e3 ? `<div class="bxm ${BX.mesaj.ok ? "ok" : "no"}">${BX.mesaj.t}</div>` : "";
  if (BX.v == "coin") grafikCizgiler();
}

/* ---------- liste */
function listeHTML() {
  return `${anahtar() ? anahtarKart() : `<div class="hline" style="margin-top:4px">🔑 <span>Grafikleri herkes görebilir. Buradan anında işlem açıp kapatmak için <a href="#" onclick="anahtarAc();return false" style="color:var(--y)">işlem anahtarını ekle</a>.</span></div>`}
  <div id="bxMsg"></div>
  <div class="grp" style="margin-top:6px"><h2>Pozisyonlarım</h2><span class="n">borsadan anlık</span></div><div id="bxPoz"></div>
  <div class="grp"><h2>Piyasalar</h2><span class="n">dokun → grafik ve işlem</span></div>
  <input id="bxAra" class="bxin" placeholder="Ara: BTC, NVDA, altın…" value="${esc(BX.ara)}" oninput="BX.ara=this.value;parcalar()" autocomplete="off">
  <div class="chips" style="margin:8px 0">${[["kripto", "Kripto"], ["hisse", "Hisse & emtia"], ["fav", "★ Favoriler"]].map(([k, v]) => `<button class="chip ${BX.seg == k ? "on" : ""}" onclick="BX.seg='${k}';borsaCiz(true)">${v}</button>`).join("")}</div>
  <div class="card" style="padding:4px 12px"><div class="bxr bxh"><span>Piyasa</span><span>Fiyat</span><span>24s</span></div><div id="bxRows">${satirlar()}</div></div>`;
}
function satirlar() {
  if (!MK.list.length) return `<div class="m" style="padding:14px 0">Piyasalar yükleniyor…</div>`;
  const q = BX.ara.trim().toUpperCase(), F = favs();
  let L = MK.list.filter(x => BX.seg == "fav" ? F.includes(x.coin) : BX.seg == "hisse" ? !!x.dex : !x.dex);
  if (q) L = MK.list.filter(x => nm(x.coin).toUpperCase().includes(q));
  L = L.sort((a, b) => b.vol - a.vol).slice(0, q ? 40 : 80);
  if (!L.length) return `<div class="m" style="padding:14px 0">${BX.seg == "fav" ? "Henüz favorin yok. Bir piyasayı açıp ☆'a dokun." : "Bulunamadı."}</div>`;
  return L.map(x => { const p = live[x.coin] || x.px, ch = (p / x.prev - 1) * 100;
    return `<div class="bxr" onclick="coinAc('${x.coin}')"><span><b>${esc(nm(x.coin))}</b>${x.dex ? '<span class="badge hs">hisse</span>' : ""}<small>${usd(x.vol)} hacim · ${x.mx}x</small></span><span class="num">${px(p)}</span><span><i class="bxp ${ch >= 0 ? "u" : "d"}">${yuzde(ch)}</i></span></div>` }).join("");
}
function coinAc(c) { BX.v = "coin"; BX.coin = c; BX.lpx = ""; BX.m = 0; const x = MK.by[c]; BX.k = Math.min(BOT?.cfg?.vip_kaldirac || 4, x?.mx || 4); borsaCiz(); scrollTo({ top: 0 }) }
function listeDon() { BX.v = "liste"; borsaCiz(); scrollTo({ top: 0 }) }

/* ---------- coin ekranı */
function coinHTML() {
  const x = MK.by[BX.coin];
  return `<div id="bxHead">${x ? basHTML(x) : ""}</div>
  <div class="chips" style="margin:4px 0 8px">${IVS.map(([k, t]) => `<button class="chip ${BX.iv == k ? "on" : ""}" onclick="BX.iv='${k}';CHC.t=0;borsaCiz(true)">${t}</button>`).join("")}</div>
  <div class="bxch" id="bxChart"><div class="m" style="padding:120px 0;text-align:center">Grafik yükleniyor…</div></div>
  <div class="bxleg"><span><i style="background:#eaecef"></i>giriş</span><span><i style="background:#f6465d"></i>stop</span><span><i style="background:#2ebd85"></i>kâr al</span><span><i style="background:#f08a24"></i>tasfiye</span><span><i class="dash"></i>🐋 balina</span></div>
  <div id="bxStat"></div>
  <div id="bxMsg"></div>
  <div class="card" id="bxForm">${formHTML(x)}</div>
  <div class="grp"><h2>Bu piyasada pozisyonum</h2></div><div id="bxPoz"></div>
  ${anahtarKart()}`;
}
function basHTML(x) {
  const p = live[x.coin] || x.px, ch = (p / x.prev - 1) * 100, fav = favs().includes(x.coin);
  return `<div class="bxtop"><button class="bxgeri" onclick="listeDon()" aria-label="Geri">‹</button>
  <div style="flex:1;min-width:0"><div class="bxnm">${esc(nm(x.coin))} <span class="m" style="font-size:12px;font-weight:500">${x.dex ? "hisse/emtia" : "kripto"} · en fazla ${x.mx}x</span></div>
  <div class="bxpx num ${ch >= 0 ? "g" : "r"}">${px(p)} <span style="font-size:14px">${yuzde(ch)}</span></div></div>
  <button class="bxfav" onclick="favT('${x.coin}')" aria-label="Favori">${fav ? "★" : "☆"}</button></div>`;
}
function statHTML(x) {
  const ws = []; for (const w of D?.whales || []) for (const p of w.pos || []) if (p.coin == x.coin && !p.is_hedge) ws.push(p);
  const L = ws.filter(p => p.side == "LONG").reduce((s, p) => s + p.usd, 0), S = ws.filter(p => p.side == "SHORT").reduce((s, p) => s + p.usd, 0);
  const b = CHC.coin == x.coin && CHC.bars.length ? CHC.bars : null;
  const son = b ? b.filter(k => k.time >= b[b.length - 1].time - 86400) : null;
  return `<div class="bxst"><div><span>24s yüksek</span><b class="num">${son ? px(Math.max(...son.map(k => k.high))) : "–"}</b></div><div><span>24s düşük</span><b class="num">${son ? px(Math.min(...son.map(k => k.low))) : "–"}</b></div>
  <div><span>Hacim</span><b>${usd(x.vol)}</b></div><div><span>Fonlama (saatlik)</span><b class="${x.fund > 0 ? "r" : "g"}">${(x.fund * 100).toFixed(4)}%</b></div>
  <div><span>Açık pozisyon</span><b>${usd(x.oi)}</b></div><div><span>Balinalar</span><b>${L + S ? `<span class="g">${usd(L)}</span> / <span class="r">${usd(S)}</span>` : "yok"}</b></div></div>
  ${typeof taRozet == "function" && taRozet(x.coin, "LONG") ? `<div class="m" style="font-size:12.5px;margin:2px 2px 0">Teknik analiz: ${taRozet(x.coin, "LONG")} long için · ${taRozet(x.coin, "SHORT")} short için</div>` : ""}`;
}

/* ---------- emir paneli */
function bakiye() {
  const eq = LA?.eq ?? BOT?.books?.gercek?.equity ?? 0;
  const kul = LA ? Object.values(LA.pos).reduce((s, p) => s + (p.margin || 0), 0) : 0;
  return { eq, bos: Math.max(0, eq - kul) };
}
function hesap(x) {
  const p = live[x.coin] || x.px, L = BX.side == "LONG", s = L ? 1 : -1;
  const giris = BX.tip == "limit" && +BX.lpx > 0 ? +BX.lpx : p;
  const m = BX.m || Math.max(5, Math.round(bakiye().eq * (BOT?.cfg?.marjin_yuzde || 15) / 100 * (BOT?.cfg?.vip_boyut || .73) * 10) / 10);
  const k = Math.min(BX.k, x.mx), not = m * k, sz = not / giris;
  const sl = BX.sl ? giris * (1 - s * BX.sl / 100) : null, tp = BX.tp ? giris * (1 + s * BX.tp / 100) : null;
  const liq = giris * (1 - s * (1 / k) * 0.9);
  return { p, giris, m, k, not, sz, sl, tp, liq, kayip: sl ? not * BX.sl / 100 : m, kazanc: tp ? not * BX.tp / 100 : null, L };
}
function formHTML(x) {
  if (!x) return `<div class="m">Piyasa bilgisi yükleniyor…</div>`;
  const h = hesap(x), b = bakiye(), key = anahtar();
  const ch = (arr, cur, set, f) => arr.map(v => `<button class="chip ${v == cur ? "on" : ""}" onclick="${set}=${typeof v == "string" ? `'${v}'` : v};parcalar()">${f(v)}</button>`).join("");
  const kl = [...new Set([2, 3, 4, 5, 10, 20].filter(v => v <= x.mx).concat([x.mx]))].sort((a, c) => a - c).slice(0, 6);
  return `<div class="bxseg"><button class="${h.L ? "on l" : ""}" onclick="BX.side='LONG';parcalar()">Long ▲</button><button class="${!h.L ? "on s" : ""}" onclick="BX.side='SHORT';parcalar()">Short ▼</button></div>
  <div class="bxrow"><span>Emir</span><div class="chips">${ch(["piyasa", "limit"], BX.tip, "BX.tip", v => v == "piyasa" ? "Piyasa" : "Limit")}</div></div>
  ${BX.tip == "limit" ? `<div class="bxrow"><span>Limit fiyat</span><input class="bxin sm" inputmode="decimal" value="${esc(BX.lpx || String(+h.p.toPrecision(5)))}" onchange="BX.lpx=this.value;parcalar()"></div>` : ""}
  <div class="bxrow"><span>Tutar (marjin)</span><input class="bxin sm" inputmode="decimal" value="${h.m}" onchange="BX.m=Math.max(1,+this.value||0);parcalar()"><small class="m">$ · boşta ~$${b.bos.toFixed(2)}</small></div>
  <div class="chips" style="margin:-2px 0 10px 82px">${[10, 25, 50].map(v => `<button class="chip" onclick="BX.m=Math.max(5,Math.floor(bakiye().bos*${v / 100}*10)/10);parcalar()">%${v}</button>`).join("")}</div>
  <div class="bxrow"><span>Kaldıraç</span><div class="chips">${ch(kl, h.k, "BX.k", v => v + "x")}</div></div>
  <div class="bxrow"><span>Stop</span><div class="chips">${ch([0, 1, 2, 3, 5, 8], BX.sl, "BX.sl", v => v ? "%" + v : "yok")}</div></div>
  <div class="bxrow"><span>Kâr al</span><div class="chips">${ch([0, 3, 5, 10, 20], BX.tp, "BX.tp", v => v ? "%" + v : "yok")}</div></div>
  <div class="bxsum"><div><span>Pozisyon</span><b>~$${h.not.toFixed(0)}</b></div><div><span>Giriş</span><b class="num">${px(h.giris)}</b></div>
  <div><span>Stop</span><b class="num r">${h.sl ? px(h.sl) : "yok"}</b></div><div><span>Kâr al</span><b class="num g">${h.tp ? px(h.tp) : "yok"}</b></div>
  <div><span>Tasfiye ~</span><b class="num" style="color:#f08a24">${px(h.liq)}</b></div><div><span>Stop olursa</span><b class="r">−$${h.kayip.toFixed(2)}</b></div></div>
  ${!BX.sl ? `<div class="note" style="color:var(--y);margin:6px 0 0">Stop yok: bot tasfiyeden hemen önceye bir koruma stopu koyar. Fiyat ters giderse marjinin neredeyse tamamını ($${h.m.toFixed(2)}) kaybedebilirsin.</div>` : ""}
  ${h.not < 10 ? `<div class="note" style="color:var(--y);margin:6px 0 0">Borsa en az 10$'lık pozisyon kabul ediyor, tutarı ya da kaldıracı artır.</div>` : ""}
  <button class="bxgo ${h.L ? "l" : "s"}" ${h.not < 10 ? "disabled" : ""} onclick="${key && adres() ? "emirOnay()" : "anahtarAc()"}">${key && adres() ? `${h.L ? "Long aç" : "Short aç"} · ${h.k}x` : "İşlem yapmak için anahtarı ekle"}</button>`;
}

/* ---------- pozisyonlar ve emirler (borsadan) */
function pozHTML(sadece) {
  if (!adres()) return `<div class="card m" style="font-size:13px">Hesap adresin bu cihazda kayıtlı değil. Bot sekmesindeki bakiye kutusundan ekleyebilirsin.</div>`;
  if (!LA) return `<div class="card m" style="font-size:13px">Yükleniyor…</div>`;
  const bp = {}; for (const p of BOT?.books?.gercek?.positions || []) bp[p.coin] = p;
  let P = Object.entries(LA.pos); if (sadece) P = P.filter(([c]) => c == sadece);
  const O = BOO.oo.filter(o => !sadece || o.coin == sadece);
  if (!P.length && !O.length) return `<div class="card m" style="font-size:13px">${sadece ? "Bu piyasada açık pozisyonun yok." : "Açık pozisyonun yok."}</div>`;
  let h = P.map(([c, p]) => { const L = p.szi > 0, cur = live[c] || p.entry, not = Math.abs(p.szi) * cur, r = p.margin ? p.upnl / p.margin * 100 : 0, b = bp[c];
    const kim = b ? (b.mode == "elle" ? "👤 senin" : "🤖 bot") : "👤 panelden";
    return `<div class="card bxpz"><div class="bxpzh" onclick="coinAc('${c}')"><b>${esc(nm(c))}</b> <span class="${L ? "g" : "r"}">${L ? "LONG" : "SHORT"}</span> <span class="tag">${kim}</span>
    <span class="num ${p.upnl >= 0 ? "g" : "r"}" style="margin-left:auto;font-weight:700">${p.upnl >= 0 ? "+" : "−"}$${Math.abs(p.upnl).toFixed(2)} <small>(${yuzde(r)})</small></span></div>
    <div class="bxpzg"><div><span>Büyüklük</span>$${not.toFixed(0)}</div><div><span>Giriş</span>${px(p.entry)}</div><div><span>Şimdi</span>${px(cur)}</div><div><span>Tasfiye</span>${p.liq ? px(p.liq) : "–"}</div></div>
    <div class="acts"><button class="btn" onclick="kapatHemen('${c}',0.5)">%50 kapat</button><button class="btn kill" onclick="kapatHemen('${c}',1)">Hemen kapat</button></div></div>` }).join("");
  if (O.length) h += `<div class="card" style="padding:6px 12px">${O.map(o => `<div class="row"><span class="am">${esc(nm(o.coin))} <small class="m">${o.isTrigger ? (o.orderType || "tetik") + " @ " + px(+o.triggerPx) : "limit @ " + px(+o.limitPx)}</small></span><span class="sd ${o.side == "B" ? "g" : "r"}">${o.side == "B" ? "AL" : "SAT"}</span><span class="pn num" style="width:62px">${(+o.sz).toPrecision(4)}</span><button class="btn sm" onclick="iptal('${o.coin}',${o.oid})">İptal</button></div>`).join("")}</div>`;
  return h;
}

/* ---------- anahtar */
function anahtarKart() {
  const k = anahtar();
  if (k) return `<details class="fold"><summary>🔑 İşlem anahtarı <span>bu cihazda kayıtlı</span></summary><div class="in" style="font-size:13px;line-height:1.6">
  API cüzdanı: <b id="bxApi">…</b><br>Anahtar sadece bu telefonun tarayıcısında duruyor, hiçbir yere gönderilmiyor. Para çekemez, sadece işlem yapabilir.
  <button class="btn kill" style="width:100%;margin-top:10px" onclick="anahtarSil()">Anahtarı bu cihazdan sil</button></div></details>`;
  return "";
}
function anahtarAc() {
  document.getElementById("sheet")?.remove();
  const d = document.createElement("div"); d.id = "sheet"; d.className = "sheet"; d.onclick = e => { if (e.target == d) d.remove() };
  d.innerHTML = `<div class="sh"><div class="shh"><b>🔑 İşlem anahtarı ekle</b></div>
  <div class="note" style="margin:0 0 10px;line-height:1.6">${adres() ? "" : "<b style='color:var(--y)'>Önce Bot sekmesinde hesap adresini ekle.</b><br>"}
  1. app.hyperliquid.xyz → sağ üst menü → <b>API</b><br>2. Bir isim yaz (ör. “telefon”), <b>Generate</b> de, çıkan <b>özel anahtarı (Private Key)</b> kopyala<br>
  3. <b>Authorize API Wallet</b> de ve süreyi seç (en fazla 180 gün)<br>4. Anahtarı aşağıya yapıştır<br><br>
  Anahtar <b>sadece bu cihazda</b> kalır; bana, GitHub'a ya da başka bir yere gitmez. API cüzdanı <b>para çekemez</b>, sadece işlem yapar. Telefonunu kimseye açık bırakma.</div>
  <input id="bxKey" class="bxin" type="password" placeholder="0x ile başlayan 66 karakter" autocomplete="off">
  <button class="bxgo l" style="margin-top:10px" onclick="anahtarKaydet()">Kaydet</button>
  <button class="btn" style="width:100%;margin-top:8px" onclick="document.getElementById('sheet').remove()">Vazgeç</button></div>`;
  document.body.appendChild(d);
}
async function anahtarKaydet() {
  let v = (document.getElementById("bxKey")?.value || "").trim(); if (!v.startsWith("0x")) v = "0x" + v;
  if (!/^0x[0-9a-fA-F]{64}$/.test(v)) { alert("Anahtar 0x ile başlayan 66 karakter olmalı (64 harf/rakam)."); return }
  try { const H = await hlKutu(); const ad = H.address(v); localStorage.setItem("hlAnahtar", v); document.getElementById("sheet")?.remove(); mesaj(true, `Anahtar kaydedildi. API cüzdanı: ${ad.slice(0, 8)}…${ad.slice(-4)}`); apiKontrol() }
  catch (e) { alert("Anahtar okunamadı: " + e.message) }
}
function anahtarSil() { if (!confirm("İşlem anahtarı bu cihazdan silinsin mi? (Hyperliquid'deki API cüzdanı silinmez, oradan ayrıca kaldırabilirsin.)")) return; try { localStorage.removeItem("hlAnahtar") } catch (e) { } borsaCiz(true) }
async function apiKontrol() {
  const k = anahtar(), el = document.getElementById("bxApi"); if (!k) return;
  try { const H = await hlKutu(), ad = H.address(k).toLowerCase(); let durum = "";
    if (adres()) { const ag = await hlPost({ type: "extraAgents", user: adres() }); const f = (ag || []).find(a => (a.address || "").toLowerCase() == ad);
      durum = f ? ` ✓ onaylı${f.validUntil ? " · " + new Date(f.validUntil).toLocaleDateString("tr-TR") + "'e kadar" : ""}` : " ⚠️ bu hesapta onaylı görünmüyor"; }
    if (el) el.textContent = ad.slice(0, 8) + "…" + ad.slice(-4) + durum } catch (e) { }
}

/* ---------- emir gönderme */
function mesaj(ok, t) { BX.mesaj = { ok, t }; BX.mt = Date.now(); parcalar(); if (typeof scrollTo == "function" && document.getElementById("bxMsg")) document.getElementById("bxMsg").scrollIntoView({ block: "nearest" }) }
function hataTR(e) {
  e = String(e || "");
  if (/does not exist/i.test(e)) return "Borsa bu anahtarı tanımadı: API cüzdanı onaylanmamış ya da süresi dolmuş olabilir.";
  if (/Insufficient margin|insufficient/i.test(e)) return "Bakiye yetmiyor (boştaki marjin az).";
  if (/minimum value of \$10/i.test(e)) return "Pozisyon en az 10$ olmalı.";
  if (/could not immediately match/i.test(e)) return "Fiyat çok hızlı hareket etti, emir eşleşmedi. Tekrar dene.";
  if (/Reduce only/i.test(e)) return "Kapatılacak pozisyon bulunamadı.";
  return e;
}
function cevap(j) {
  if (!j || j.status != "ok") return { ok: false, t: hataTR(j?.response || "bilinmeyen hata") };
  const st = j.response?.data?.statuses || [];
  const err = st.find(s => s && s.error); if (err) return { ok: false, t: hataTR(err.error) };
  const f = st.find(s => s && s.filled); return { ok: true, f: f?.filled, st };
}
function emirOnay() {
  const x = MK.by[BX.coin], h = hesap(x);
  document.getElementById("sheet")?.remove();
  const d = document.createElement("div"); d.id = "sheet"; d.className = "sheet"; d.onclick = e => { if (e.target == d) d.remove() };
  d.innerHTML = `<div class="sh"><div class="shh"><b>${esc(nm(x.coin))}</b> <span class="${h.L ? "g" : "r"}">${h.L ? "LONG" : "SHORT"}</span> <span class="m">· ${h.k}x · ${BX.tip == "piyasa" ? "piyasa emri" : "limit @ " + px(h.giris)}</span></div>
  <div class="bxsum"><div><span>Marjin</span><b>$${h.m.toFixed(2)}</b></div><div><span>Pozisyon</span><b>~$${h.not.toFixed(0)}</b></div>
  <div><span>Stop</span><b class="r">${h.sl ? px(h.sl) : "yok"}</b></div><div><span>Kâr al</span><b class="g">${h.tp ? px(h.tp) : "yok"}</b></div>
  <div><span>Stop olursa</span><b class="r">−$${h.kayip.toFixed(2)}</b></div><div><span>Kâr alırsa</span><b class="g">${h.kazanc ? "+$" + h.kazanc.toFixed(2) : "–"}</b></div></div>
  ${typeof taYorum == "function" && taUyum(x.coin, BX.side) != null ? `<div class="note" style="margin:10px 0 0">${taRozet(x.coin, BX.side)} ${taYorum(x.coin, BX.side)}</div>` : ""}
  <button class="bxgo ${h.L ? "l" : "s"}" style="margin-top:12px" id="bxOk" onclick="emirGonder()">Onayla · ${h.L ? "Long" : "Short"} aç</button>
  <button class="btn" style="width:100%;margin-top:8px" onclick="document.getElementById('sheet').remove()">Vazgeç</button></div>`;
  document.body.appendChild(d);
}
async function emirGonder() {
  const b = document.getElementById("bxOk"); if (b) { b.disabled = true; b.textContent = "Gönderiliyor…" }
  const x = MK.by[BX.coin], h = hesap(x), key = anahtar();
  try {
    const H = await hlKutu();
    const lv = await H.send(key, H.act.leverage(x.asset, h.k, false));
    if (lv?.status != "ok") { document.getElementById("sheet")?.remove(); mesaj(false, "Kaldıraç ayarlanamadı: " + hataTR(lv?.response)); return }
    const sz = H.roundSz(h.sz, x.sz); if (sz <= 0) { document.getElementById("sheet")?.remove(); mesaj(false, "Tutar çok küçük."); return }
    const isBuy = h.L, kayma = 0.02;
    const giris = BX.tip == "piyasa" ? H.roundPx(h.p * (isBuy ? 1 + kayma : 1 - kayma), x.sz) : H.roundPx(h.giris, x.sz);
    const ords = [{ asset: x.asset, isBuy, limitPx: giris, sz, reduceOnly: false, orderType: { limit: { tif: BX.tip == "piyasa" ? "Ioc" : "Gtc" } } }];
    if (h.sl) ords.push({ asset: x.asset, isBuy: !isBuy, limitPx: H.roundPx(h.sl * (isBuy ? 0.9 : 1.1), x.sz), sz, reduceOnly: true, orderType: { trigger: { isMarket: true, triggerPx: H.roundPx(h.sl, x.sz), tpsl: "sl" } } });
    if (h.tp) ords.push({ asset: x.asset, isBuy: !isBuy, limitPx: H.roundPx(h.tp * (isBuy ? 0.9 : 1.1), x.sz), sz, reduceOnly: true, orderType: { trigger: { isMarket: true, triggerPx: H.roundPx(h.tp, x.sz), tpsl: "tp" } } });
    const j = await H.send(key, H.act.order(ords, ords.length > 1 ? "normalTpsl" : "na"));
    const c = cevap(j); document.getElementById("sheet")?.remove();
    if (!c.ok) { mesaj(false, "Emir açılamadı: " + c.t); return }
    mesaj(true, c.f ? `✅ ${nm(x.coin)} ${h.L ? "LONG" : "SHORT"} açıldı: ${(+c.f.totalSz)} adet @ ${px(+c.f.avgPx)}${h.sl ? " · stop konuldu" : ""}${h.tp ? " · kâr al konuldu" : ""}` : `✅ Limit emir borsada bekliyor (${px(giris)})`);
    BOO.t = 0; canliHesap(); emirlerGetir();
  } catch (e) { document.getElementById("sheet")?.remove(); mesaj(false, "Gönderilemedi: " + e.message) }
}
async function kapatHemen(c, oran) {
  const p = LA?.pos?.[c], x = MK.by[c]; if (!p || !x) return;
  const bp = (BOT?.books?.gercek?.positions || []).find(q => q.coin == c);
  if (!confirm(`${nm(c)} ${p.szi > 0 ? "LONG" : "SHORT"} ${oran < 1 ? "yarısı" : "tamamı"} piyasa fiyatından şimdi kapatılsın mı?${bp && bp.mode != "elle" ? "\n\nBu botun işlemi; kapatırsan bot da bu işlemi bırakır." : ""}`)) return;
  if (!anahtar()) { anahtarAc(); return }
  try {
    const H = await hlKutu(), key = anahtar(), isBuy = p.szi < 0, cur = live[c] || p.entry;
    const sz = H.roundSz(Math.abs(p.szi) * oran, x.sz) || Math.abs(p.szi);
    const j = await H.send(key, H.act.order([{ asset: x.asset, isBuy, limitPx: H.roundPx(cur * (isBuy ? 1.03 : 0.97), x.sz), sz, reduceOnly: true, orderType: { limit: { tif: "Ioc" } } }]));
    const r = cevap(j); if (!r.ok) { mesaj(false, "Kapatılamadı: " + r.t); return }
    if (oran >= 1) { await emirlerGetir(); const iptl = BOO.oo.filter(o => o.coin == c && o.reduceOnly).map(o => ({ asset: x.asset, oid: o.oid })); if (iptl.length) await H.send(key, H.act.cancel(iptl)) }
    mesaj(true, `✅ ${nm(c)} ${oran < 1 ? "yarısı" : ""} kapatıldı${r.f ? " @ " + px(+r.f.avgPx) : ""}`);
    BOO.t = 0; canliHesap(); emirlerGetir();
  } catch (e) { mesaj(false, "Kapatılamadı: " + e.message) }
}
async function iptal(c, oid) {
  const x = MK.by[c]; if (!x || !anahtar()) { anahtarAc(); return }
  try { const H = await hlKutu(); const j = await H.send(anahtar(), H.act.cancel([{ asset: x.asset, oid }]));
    if (j?.status == "ok" && !(j.response?.data?.statuses || []).some(s => s && s.error)) { mesaj(true, "Emir iptal edildi"); BOO.t = 0; emirlerGetir() } else mesaj(false, "İptal edilemedi: " + hataTR(JSON.stringify(j?.response))) }
  catch (e) { mesaj(false, "İptal edilemedi: " + e.message) }
}

/* ---------- grafik */
async function grafikKur() {
  const el = document.getElementById("bxChart"); if (!el) return;
  try { await grafikKutu() } catch (e) { el.innerHTML = `<div class="m" style="padding:40px 0;text-align:center">Grafik kütüphanesi yüklenemedi.</div>`; return }
  if (!document.getElementById("bxChart")) return;
  el.innerHTML = "";
  CH = LightweightCharts.createChart(el, { height: 300, layout: { background: { color: "transparent" }, textColor: "#848e9c", fontFamily: "Inter, system-ui, sans-serif" },
    grid: { vertLines: { color: "#14171c" }, horzLines: { color: "#14171c" } }, rightPriceScale: { borderColor: "#1c1f24" },
    timeScale: { borderColor: "#1c1f24", timeVisible: true, secondsVisible: false }, crosshair: { mode: 0 }, autoSize: true });
  CHS = CH.addCandlestickSeries({ upColor: "#2ebd85", downColor: "#f6465d", borderVisible: false, wickUpColor: "#2ebd85", wickDownColor: "#f6465d",
    priceFormat: { type: "custom", formatter: v => px(v) } });
  CHL = []; CHC.t = 0; await mumGetir(); grafikCizgiler();
}
async function mumGetir() {
  if (!CHS || !BX.coin) return;
  const iv = IVS.find(v => v[0] == BX.iv), now = Date.now();
  try {
    const cs = await hlPost({ type: "candleSnapshot", req: { coin: BX.coin, interval: iv[0], startTime: now - iv[2] * 1000 * 300, endTime: now } });
    const bars = cs.map(k => ({ time: Math.floor(k.t / 1000) + TZ, open: +k.o, high: +k.h, low: +k.l, close: +k.c }));
    CHC = { coin: BX.coin, iv: BX.iv, t: now, bars };
    CHS.setData(bars); parcalar();
  } catch (e) { }
}
function grafikCizgiler() {
  if (!CHS) return;
  for (const l of CHL) try { CHS.removePriceLine(l) } catch (e) { }
  CHL = [];
  const c = BX.coin, ek = (price, color, title, style = 0, w = 1) => { if (price > 0) CHL.push(CHS.createPriceLine({ price, color, lineWidth: w, lineStyle: style, axisLabelVisible: true, title })) };
  const p = LA?.pos?.[c];
  if (p) { ek(p.entry, "#eaecef", "giriş", 0, 2); if (p.liq) ek(p.liq, "#f08a24", "tasfiye", 2) }
  for (const o of BOO.oo.filter(o => o.coin == c)) {
    if (o.isTrigger) ek(+o.triggerPx, /take|tp/i.test(o.orderType || "") ? "#2ebd85" : "#f6465d", /take|tp/i.test(o.orderType || "") ? "kâr al" : "stop", 0, 1);
    else ek(+o.limitPx, "#6ea8ff", "limit", 2);
  }
  const ws = []; for (const w of D?.whales || []) for (const q of w.pos || []) if (q.coin == c && !q.is_hedge && q.entry) ws.push(q);
  for (const q of ws.sort((a, b) => b.usd - a.usd).slice(0, 4)) ek(q.entry, q.side == "LONG" ? "rgba(46,189,133,.55)" : "rgba(246,70,93,.55)", `🐋 ${q.side == "LONG" ? "L" : "S"} ${usd(q.usd)}`, 1);
}
function grafikTik() {
  if (tab != "borsa" || BX.v != "coin" || !CHS || CHC.coin != BX.coin || !CHC.bars.length) return;
  const p = live[BX.coin]; if (!p) return;
  const iv = IVS.find(v => v[0] == BX.iv)[2], son = CHC.bars[CHC.bars.length - 1], t = Math.floor((Date.now() / 1000 + TZ) / iv) * iv;
  if (BX.iv == "1d") { /* günlük mum UTC'de açılır */ }
  if (t > son.time && BX.iv != "1d") { const nb = { time: t, open: son.close, high: Math.max(son.close, p), low: Math.min(son.close, p), close: p }; CHC.bars.push(nb); CHS.update(nb) }
  else { son.close = p; son.high = Math.max(son.high, p); son.low = Math.min(son.low, p); CHS.update(son) }
  const h = document.getElementById("bxHead"), x = MK.by[BX.coin]; if (h && x) h.innerHTML = basHTML(x);
}

/* ---------- döngü */
function rBorsa() { piyasaGetir(); emirlerGetir(); return null }
setInterval(() => { if (tab == "borsa") { piyasaGetir(); emirlerGetir().then(() => parcalar()); if (BX.v == "coin" && Date.now() - CHC.t > 30e3) mumGetir(); if (BX.v == "liste") parcalar() } }, 5e3);
setInterval(grafikTik, 1000);
setInterval(() => { if (tab == "borsa" && anahtar()) apiKontrol() }, 60e3);
