"""Anında işlemi gerçek bağlantılarla dener. Emir SAHTE bir anahtarla gönderilir: borsa 'cüzdan yok' diye reddeder
→ imza zinciri çalışıyor demektir. Gerçek hesaba dokunmaz."""
import asyncio
from playwright.async_api import async_playwright
SAHTE_ANAHTAR = "0x" + "4" * 64
SAHTE_ADRES = "0x000000000000000000000000000000000000dead"
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); pg = await b.new_page(viewport={"width": 390, "height": 844})
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto("http://localhost:8000/index.html"); await pg.wait_for_timeout(5000)
        print("sekmeler:", await pg.evaluate("TABS.map(t=>t[1]).join(', ')"))
        await pg.evaluate(f"localStorage.setItem('hlAdres','{SAHTE_ADRES}');localStorage.setItem('hlAnahtar','{SAHTE_ANAHTAR}');render()")
        await pg.wait_for_timeout(1500)
        await pg.evaluate("piyasaGetir(true)"); await pg.wait_for_timeout(2500)
        print("piyasa:", await pg.evaluate("MK.list.length"), "| anında hazır:", await pg.evaluate("anlikHazir()"))
        print("bot sekmesinde anahtar kutusu:", await pg.evaluate("document.body.innerText.includes('Anında işlem')"))
        await pg.evaluate("anlikAc('BTC','LONG',11,3,true)"); await pg.wait_for_timeout(6000)
        print("BTC açma (sahte anahtar → red beklenir):", await pg.evaluate("document.getElementById('toast')?.innerText"))
        await pg.evaluate("anlikAc('xyz:NVDA','SHORT',11,3,false)"); await pg.wait_for_timeout(6000)
        print("NVDA açma:", await pg.evaluate("document.getElementById('toast')?.innerText"))
        await pg.evaluate("go('coin')"); await pg.wait_for_timeout(1500)
        await pg.evaluate("acHazir(oneriler('kripto')[0]?.coin||'BTC',oneriler('kripto')[0]?.side||'LONG')"); await pg.wait_for_timeout(800)
        print("Aç ekranı notu:", await pg.evaluate("document.querySelector('#sheet .note:last-of-type')?.innerText?.slice(0,90)"))
        await pg.screenshot(path="ac.png")
        await pg.evaluate("for(const k in TA)delete TA[k];taGetir('BTC');taGetir('xyz:NVDA')"); await pg.wait_for_timeout(5000)
        print("BTC fiyat/direnç/destek:", await pg.evaluate("[TA.BTC?.px, TA.BTC?.dir, TA.BTC?.dest, taUyum('BTC','LONG')]"))
        print("NVDA fiyat/direnç/destek:", await pg.evaluate("[TA['xyz:NVDA']?.px, TA['xyz:NVDA']?.dir, TA['xyz:NVDA']?.dest]"))
        print("BTC LONG planı:", await pg.evaluate("(()=>{live.BTC=live.BTC||TA.BTC.px;const P=plan('BTC','LONG',11,4);return P&&{karar:P.karar,giris:P.p,stop:P.stop,koru:P.koru,hedef:P.hedef,destek:P.destek,neden:P.neden}})()"))
        print("JS hataları:", errs)
        await b.close()
asyncio.run(main())
