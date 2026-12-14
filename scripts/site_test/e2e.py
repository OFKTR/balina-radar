"""Borsa ekranını gerçek bağlantılarla dener: grafik kütüphanesi, Hyperliquid verisi, imza kütüphaneleri.
Emir testi SAHTE bir anahtarla yapılır: borsa 'cüzdan yok' diye reddeder → imza zinciri çalışıyor demektir. Gerçek hesaba dokunmaz."""
import asyncio
from playwright.async_api import async_playwright
SAHTE_ANAHTAR = "0x" + "4" * 64
SAHTE_ADRES = "0x000000000000000000000000000000000000dead"
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); pg = await b.new_page(viewport={"width": 390, "height": 844})
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto("http://localhost:8000/index.html"); await pg.wait_for_timeout(4000)
        await pg.evaluate(f"localStorage.setItem('hlAdres','{SAHTE_ADRES}');localStorage.setItem('hlAnahtar','{SAHTE_ANAHTAR}');go('borsa')")
        await pg.wait_for_timeout(5000)
        print("piyasa sayısı:", await pg.evaluate("MK.list.length"), "| hisse:", await pg.evaluate("MK.list.filter(x=>x.dex).length"))
        print("NVDA varlık no:", await pg.evaluate("MK.by['xyz:NVDA']?.asset"), "| BTC:", await pg.evaluate("MK.by['BTC']?.asset"))
        await pg.screenshot(path="liste.png", full_page=True)
        await pg.evaluate("coinAc('BTC')"); await pg.wait_for_timeout(6000)
        print("mum sayısı:", await pg.evaluate("CHC.bars.length"), "| grafik:", await pg.evaluate("!!CH"))
        await pg.screenshot(path="btc.png", full_page=True)
        await pg.evaluate("coinAc('xyz:NVDA')"); await pg.wait_for_timeout(6000)
        print("NVDA mum sayısı:", await pg.evaluate("CHC.bars.length"))
        await pg.screenshot(path="nvda.png", full_page=True)
        await pg.evaluate("coinAc('BTC')"); await pg.wait_for_timeout(3000)
        await pg.evaluate("BX.m=11;BX.k=3;emirOnay()"); await pg.wait_for_timeout(500)
        await pg.screenshot(path="onay.png")
        await pg.evaluate("emirGonder()"); await pg.wait_for_timeout(6000)
        print("emir sonucu (sahte anahtar, reddedilmesi beklenir):", await pg.evaluate("BX.mesaj"))
        await pg.screenshot(path="sonuc.png")
        print("JS hataları:", errs)
        await b.close()
asyncio.run(main())
