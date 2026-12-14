/* ================= ANINDA İŞLEM (GitHub onayı olmadan) =================
   Anahtar ekliysen "Aç", "Kapat" ve elle işlem formu emri bu cihazda imzalayıp saniyesinde Hyperliquid'e gönderir.
   Anahtar sadece bu cihazın tarayıcısında (localStorage) durur; hiçbir sunucuya gönderilmez.
   Anahtar yoksa eski yol (GitHub isteği) çalışmaya devam eder.                                   */
let MK = { list: [], by: {}, t: 0 }, HLlib = null;

function anahtar() { try { return localStorage.getItem("hlAnahtar") || "" } catch (e) { return "" } }
function anlikHazir() { return !!(anahtar() && adres()) }

async function hlKutu() {
  if (HLlib) return HLlib;
  const [eth, mp, hl] = await Promise.all([
    import("https://cdn.jsdelivr.net/npm/ethers@6.13.4/+esm"),
    import("https://cdn.jsdelivr.net/npm/@msgpack/msgpack@3.0.0-beta2/+esm"),
    import("./hl.js?v=" + SURUM)]);
  HLlib = hl.makeHL({ Wallet: eth.Wallet, keccak256: eth.keccak256, getBytes: eth.getBytes, Signature: eth.Signature, encode: mp.encode });
  return HLlib;
}

/* ---------- bütün piyasalar (varlık numarası, ondalık, en yüksek kaldıraç) */
async function piyasaGetir(zorla) {
  if (!zorla && Date.now() - MK.t < 60e3 && MK.list.length) return MK;
  try {
    const [a, b] = await Promise.all([hlPost({ type: "metaAndAssetCtxs" }), hlPost({ type: "metaAndAssetCtxs", dex: "xyz" })]);
    const list = [];
    const ekle = (meta, ctx, dex) => meta.universe.forEach((u, i) => {
      if (u.isDelisted) return; const c = ctx[i] || {};
      list.push({ coin: u.name, dex, asset: dex ? 110000 + i : i, sz: u.szDecimals, mx: u.maxLeverage, px: +(c.midPx || c.markPx || 0), vol: +c.dayNtlVlm || 0 });
    });
    ekle(a[0], a[1], ""); ekle(b[0], b[1], "xyz");
    MK = { list, by: Object.fromEntries(list.map(x => [x.coin, x])), t: Date.now() };
  } catch (e) { }
  return MK;
}

/* ---------- bildirim (ekranın üstünde) */
function bildir(ok, t) {
  document.getElementById("toast")?.remove();
  const d = document.createElement("div"); d.id = "toast"; d.className = "toast " + (ok ? "ok" : "no"); d.innerHTML = t;
  d.onclick = () => d.remove(); document.body.appendChild(d);
  setTimeout(() => d.remove(), ok ? 7000 : 12000);
}
function hataTR(e) {
  e = typeof e == "string" ? e : JSON.stringify(e || "");
  if (/does not exist/i.test(e)) return "Borsa bu anahtarı tanımadı: API cüzdanı onaylanmamış ya da süresi dolmuş olabilir.";
  if (/Insufficient margin|insufficient/i.test(e)) return "Bakiye yetmiyor (boştaki marjin az).";
  if (/minimum value of \$10/i.test(e)) return "Pozisyon en az 10$ olmalı.";
  if (/could not immediately match/i.test(e)) return "Fiyat çok hızlı hareket etti, emir eşleşmedi. Tekrar dene.";
  if (/Reduce only/i.test(e)) return "Kapatılacak pozisyon bulunamadı.";
  if (/leverage/i.test(e)) return "Bu kaldıraç bu piyasada kullanılamıyor.";
  return esc(e);
}
function cevap(j) {
  if (!j || j.status != "ok") return { ok: false, t: hataTR(j?.response || "bilinmeyen hata") };
  const st = j.response?.data?.statuses || [];
  const err = st.find(s => s && s.error); if (err) return { ok: false, t: hataTR(err.error) };
  const f = st.find(s => s && s.filled); return { ok: true, f: f?.filled, st };
}

/* ---------- açma: kaldıraç + piyasa emri + stop (botun formülüyle) tek seferde */
async function anlikAc(coin, side, m, k, takip) {
  bildir(true, `⏳ ${esc(nm(coin))} ${side} gönderiliyor…`);
  try {
    const [H, P] = await Promise.all([hlKutu(), piyasaGetir()]);
    const x = P.by[coin]; if (!x) { bildir(false, `${esc(nm(coin))} borsada bulunamadı.`); return false }
    k = Math.max(1, Math.min(k, x.mx));
    const key = anahtar(), L = side == "LONG", s = L ? 1 : -1, p = live[coin] || x.px;
    if (!p) { bildir(false, "Fiyat alınamadı, tekrar dene."); return false }
    const eq = LA?.eq ?? BOT?.books?.gercek?.equity ?? 100;
    const d = Math.min(0.75 / k, (BOT?.cfg?.islem_max_kayip_yuzde || 6) / 100 * eq / (m * k));   // stop: en fazla bakiyenin %6'sı
    const sz = H.roundSz(m * k / p, x.sz); if (sz * p < 10) { bildir(false, "Pozisyon en az 10$ olmalı: tutarı ya da kaldıracı artır."); return false }
    const lv = await H.send(key, H.act.leverage(x.asset, k, false));
    if (lv?.status != "ok") { bildir(false, "Kaldıraç ayarlanamadı: " + hataTR(lv?.response)); return false }
    const stop = p * (1 - s * d);
    const rnd = Array.from(crypto.getRandomValues(new Uint8Array(13)), b => b.toString(16).padStart(2, "0")).join("");
    const ords = [
      { asset: x.asset, isBuy: L, limitPx: H.roundPx(p * (L ? 1.02 : 0.98), x.sz), sz, reduceOnly: false, orderType: { limit: { tif: "Ioc" } }, cloid: "0xba1e" + (takip ? "01" : "00") + rnd },
      { asset: x.asset, isBuy: !L, limitPx: H.roundPx(stop * (L ? 0.92 : 1.08), x.sz), sz, reduceOnly: true, orderType: { trigger: { isMarket: true, triggerPx: H.roundPx(stop, x.sz), tpsl: "sl" } } }];
    const c = cevap(await H.send(key, H.act.order(ords, "normalTpsl")));
    if (!c.ok) { bildir(false, `${esc(nm(coin))} açılamadı: ${c.t}`); return false }
    if (!c.f) { bildir(false, `${esc(nm(coin))}: emir eşleşmedi (fiyat kaçtı), tekrar dene.`); return false }
    bildir(true, `✅ <b>${esc(nm(coin))} ${side}</b> açıldı · ${k}x · ${(+c.f.totalSz)} adet @ ${px(+c.f.avgPx)}<br>Stop ${px(stop)} (stop olursa en fazla ~$${(sz * p * d).toFixed(2)})${takip ? " · balinayla birlikte çıkacak" : ""}<br><small>Bot birkaç saniye içinde deftere ekler.</small>`);
    canliHesap(); return true;
  } catch (e) { bildir(false, "Gönderilemedi: " + esc(e.message)); return false }
}

/* ---------- kapatma: piyasa fiyatından, kalan stop/kâr al emirleri iptal */
async function anlikKapat(coin, oran = 1, sor = true) {
  const p = LA?.pos?.[coin];
  if (!p) { bildir(false, `${esc(nm(coin))}: borsada açık pozisyon görünmüyor (bakiye kutusundaki hesap adresi doğru mu?).`); return false }
  const bp = (BOT?.books?.gercek?.positions || []).find(q => q.coin == coin);
  if (sor && !confirm(`${nm(coin)} ${p.szi > 0 ? "LONG" : "SHORT"} ${oran < 1 ? "yarısı" : ""} şimdi piyasa fiyatından kapatılsın mı?${bp && bp.mode != "elle" ? "\n\nBu botun işlemi; kapatırsan bot da bu işlemi bırakır." : ""}`)) return false;
  try {
    const [H, P] = await Promise.all([hlKutu(), piyasaGetir()]), x = P.by[coin], key = anahtar();
    const isBuy = p.szi < 0, cur = live[coin] || p.entry;
    const sz = oran < 1 ? H.roundSz(Math.abs(p.szi) * oran, x.sz) : Math.abs(p.szi);
    const c = cevap(await H.send(key, H.act.order([{ asset: x.asset, isBuy, limitPx: H.roundPx(cur * (isBuy ? 1.03 : 0.97), x.sz), sz, reduceOnly: true, orderType: { limit: { tif: "Ioc" } } }])));
    if (!c.ok) { bildir(false, `${esc(nm(coin))} kapatılamadı: ${c.t}`); return false }
    if (oran >= 1) {
      try { const a = adres(), dex = x.dex || undefined; const oo = await hlPost(dex ? { type: "frontendOpenOrders", user: a, dex } : { type: "frontendOpenOrders", user: a });
        const ip = (oo || []).filter(o => o.coin == coin && o.reduceOnly).map(o => ({ asset: x.asset, oid: o.oid })); if (ip.length) await H.send(key, H.act.cancel(ip)) } catch (e) { }
    }
    const kz = c.f ? (+c.f.avgPx - p.entry) * Math.abs(p.szi) * oran * (p.szi > 0 ? 1 : -1) : null;
    bildir(true, `✅ <b>${esc(nm(coin))}</b> ${oran < 1 ? "yarısı " : ""}kapatıldı${c.f ? " @ " + px(+c.f.avgPx) : ""}${kz != null ? ` · ${kz >= 0 ? "kâr" : "zarar"} ~$${Math.abs(kz).toFixed(2)}` : ""}`);
    canliHesap(); return true;
  } catch (e) { bildir(false, "Kapatılamadı: " + esc(e.message)); return false }
}
/* ---------- stopu taşı (ör. girişe çek): eski stopu iptal et, yenisini koy. Bot yeni stopu kendisi görür. */
async function anlikStop(coin, yeni) {
  const p = LA?.pos?.[coin]; if (!p) { bildir(false, "Pozisyon bulunamadı."); return }
  const L = p.szi > 0, cur = live[coin] || p.entry;
  if ((L && yeni >= cur) || (!L && yeni <= cur)) { bildir(false, "Yeni stop şu anki fiyatın " + (L ? "altında" : "üstünde") + " olmalı."); return }
  if (!confirm(`${nm(coin)} stopu ${px(yeni)} fiyatına taşınsın mı?`)) return;
  try {
    const [H, P] = await Promise.all([hlKutu(), piyasaGetir()]), x = P.by[coin], key = anahtar();
    const oo = await hlPost(x.dex ? { type: "frontendOpenOrders", user: adres(), dex: x.dex } : { type: "frontendOpenOrders", user: adres() });
    const eski = (oo || []).filter(o => o.coin == coin && o.isTrigger && o.reduceOnly && /stop/i.test(o.orderType || ""));
    const sz = Math.abs(p.szi), tp = H.roundPx(yeni, x.sz);
    const c = cevap(await H.send(key, H.act.order([{ asset: x.asset, isBuy: !L, limitPx: H.roundPx(yeni * (L ? 0.92 : 1.08), x.sz), sz, reduceOnly: true, orderType: { trigger: { isMarket: true, triggerPx: tp, tpsl: "sl" } } }])));
    if (!c.ok) { bildir(false, "Yeni stop konamadı: " + c.t); return }
    if (eski.length) await H.send(key, H.act.cancel(eski.map(o => ({ asset: x.asset, oid: o.oid }))));
    bildir(true, `🛡 ${esc(nm(coin))} stopu ${px(tp)} fiyatına taşındı.`);
  } catch (e) { bildir(false, "Stop taşınamadı: " + esc(e.message)) }
}
async function anlikHepsi() {
  const cs = Object.keys(LA?.pos || {}); if (!cs.length) { bildir(false, "Açık pozisyon yok."); return }
  if (!confirm(`Bütün açık işlemler (${cs.length} tane: ${cs.map(nm).join(", ")}) şimdi kapatılsın mı?`)) return;
  let n = 0; for (const c of cs) if (await anlikKapat(c, 1, false)) n++;
  bildir(n == cs.length, `${n}/${cs.length} işlem kapatıldı.`);
}

/* ---------- anahtar ayarı (Bot sekmesinde) */
function anahtarKutu() {
  const k = anahtar();
  return `<details class="fold"><summary>⚡ Anında işlem <span>${k ? (adres() ? "açık" : "hesap adresi eksik") : "kapalı · GitHub ile çalışıyor"}</span></summary><div class="in" style="font-size:13px;line-height:1.6">
  ${k ? `Aç ve Kapat düğmeleri emri <b>saniyesinde</b> borsaya gönderiyor.<br>API cüzdanı: <b id="apiDurum">…</b><br><small class="m">Anahtar sadece bu cihazda duruyor, hiçbir yere gönderilmiyor. Para çekemez, sadece işlem yapabilir.</small>
  <button class="btn kill" style="width:100%;margin-top:10px" onclick="anahtarSil()">Anahtarı bu cihazdan sil</button>`
    : `Şu an Aç/Kapat düğmeleri GitHub isteği açıyor (1-2 dk). Anahtar eklersen saniyesinde olur.
  <button class="btn" style="width:100%;margin-top:10px;border-color:var(--y);color:var(--y)" onclick="anahtarAc()">Anahtar ekle</button>`}</div></details>`;
}
function anahtarAc() {
  document.getElementById("sheet")?.remove();
  const d = document.createElement("div"); d.id = "sheet"; d.className = "sheet"; d.onclick = e => { if (e.target == d) d.remove() };
  d.innerHTML = `<div class="sh"><div class="shh"><b>⚡ Anında işlem anahtarı</b></div>
  <div class="note" style="margin:0 0 10px;line-height:1.6">${adres() ? "" : "<b style='color:var(--y)'>Önce bakiye kutusundan hesap adresini ekle.</b><br>"}
  1. app.hyperliquid.xyz → menü → <b>API</b><br>2. Bir isim yaz (ör. “telefon”), <b>Generate</b> de, çıkan <b>Private Key</b>'i kopyala<br>
  3. <b>Authorize API Wallet</b> de, süreyi seç (en fazla 180 gün)<br>4. Anahtarı aşağıya yapıştır<br><br>
  Anahtar <b>sadece bu cihazda</b> kalır; bana, GitHub'a ya da başka bir yere gitmez. API cüzdanı <b>para çekemez</b>, sadece işlem yapar.</div>
  <input id="hlKey" class="bxin" type="password" placeholder="0x ile başlayan 66 karakter" autocomplete="off">
  <button class="bxgo l" style="margin-top:10px" onclick="anahtarKaydet()">Kaydet</button>
  <button class="btn" style="width:100%;margin-top:8px" onclick="document.getElementById('sheet').remove()">Vazgeç</button></div>`;
  document.body.appendChild(d);
}
async function anahtarKaydet() {
  let v = (document.getElementById("hlKey")?.value || "").trim(); if (!v.startsWith("0x")) v = "0x" + v;
  if (!/^0x[0-9a-fA-F]{64}$/.test(v)) { alert("Anahtar 0x ile başlayan 66 karakter olmalı (64 harf/rakam)."); return }
  try { const H = await hlKutu(), ad = H.address(v); localStorage.setItem("hlAnahtar", v); document.getElementById("sheet")?.remove();
    bildir(true, `⚡ Anında işlem açıldı. API cüzdanı ${ad.slice(0, 8)}…${ad.slice(-4)}`); render() }
  catch (e) { alert("Anahtar okunamadı: " + e.message) }
}
function anahtarSil() { if (!confirm("Anahtar bu cihazdan silinsin mi? (Hyperliquid'deki API cüzdanı silinmez, oradan ayrıca kaldırabilirsin.)")) return; try { localStorage.removeItem("hlAnahtar") } catch (e) { } render() }
let apiD = { t: 0, s: "" };
async function apiKontrol() {
  const k = anahtar(); if (!k) return;
  if (Date.now() - apiD.t > 60e3) {
    apiD.t = Date.now();
    try { const H = await hlKutu(), ad = H.address(k).toLowerCase(); let s = ad.slice(0, 8) + "…" + ad.slice(-4);
      if (adres()) { const ag = await hlPost({ type: "extraAgents", user: adres() }); const f = (ag || []).find(a => (a.address || "").toLowerCase() == ad);
        s += f ? ` ✓ onaylı${f.validUntil ? " · " + new Date(f.validUntil).toLocaleDateString("tr-TR") + "'e kadar" : ""}` : " ⚠️ bu hesapta onaylı görünmüyor"; }
      apiD.s = s } catch (e) { }
  }
  const el = document.getElementById("apiDurum"); if (el && apiD.s) el.textContent = apiD.s;
}
setInterval(() => { if (tab == "bot") apiKontrol() }, 3e3);
