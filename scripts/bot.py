#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BALİNA BOTU - Hyperliquid
=========================
Her 5 dakikada bir, guncelle.py'den hemen sonra çalışır.

GİRİŞ:  Balinalar TOPLU girdiğinde (2 saatte en az 3 balina, toplam 1,5M$+ aynı yönde),
        coinin genel balina uzlaşısı da aynı yöndeyse ve fiyat balinalardan çok kaçmadıysa girer.
KALDIRAÇ: Skora göre 3x-5x, İZOLE marjin (her işlemin riski kendi marjiniyle sınırlı).
STOP:   Borsada duran bir stop emri. Bir işlemde sermayenin en fazla %6'sı kaybedilir.
        Bot çalışmasa bile stop borsada durur.
ÇIKIŞ (balinalar gibi azar azar):
        - Bizi işleme sokan balinalar pozisyonlarını küçülttükçe biz de aynı oranda küçültürüz
        - Kâr kademeleri: stop mesafesinin 1 katı kârda %30, 2 katında %30 daha kapat
        - İlk kâr alındıktan sonra stop giriş fiyatına çekilir (artık zarar edemez)
        - Kalan kısım için iz süren stop
        - Balinaların çoğu çıkarsa ya da uzlaşı tersine dönerse hepsini kapat

İki defter tutar:
  "sanal"  - her zaman çalışır, gerçek fiyatlarla sanal parayla (stratejinin karnesi)
  "gercek" - sadece bot_ayar.json'da "mod": "gercek" ise ve anahtarlar tanımlıysa
"""
import json, os, time, math, hashlib, traceback, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import guncelle as G  # noqa: E402

DATA_FILE = os.path.join(ROOT, "site", "data.json")
BOT_PUBLIC = os.path.join(ROOT, "site", "bot.json")
BOT_STATE = os.path.join(ROOT, "state", "bot.json")
CFG_FILE = os.path.join(ROOT, "bot_ayar.json")

DEFAULTS = {
    "mod": "kapali",                 # kapali | sanal | gercek | hepsini_kapat
    "sanal_defter": False,           # gerçek modda sanal defter de yan yana çalışsın mı (mod "sanal" ise her zaman çalışır)
    "sermaye": 100,                  # botun kullanacağı en fazla para ($)
    "max_pozisyon": 4,               # aynı anda en fazla kaç işlem
    "marjin_yuzde": 20,              # her işleme sermayenin yüzde kaçı marjin olarak konur
    "min_kaldirac": 3,
    "max_kaldirac": 5,
    "islem_max_kayip_yuzde": 6,      # stop olursa sermayenin en fazla yüzde kaçı gider
    "min_skor": 60,                  # coinin fırsat skoru en az bu olmalı
    "gec_kalma_yuzde": 2,            # fiyat balinaların giriş fiyatından bu kadar kaçtıysa girme
    "giris_gecerlilik_dk": 45,       # toplu giriş görüldükten sonra en geç kaç dakika içinde girilir (0 = sınırsız)
    "kar_al": [[1.0, 30], [2.0, 30]],  # [stop mesafesinin kaç katı, pozisyonun yüzde kaçı]
    "iz_stop_kat": 1.5,              # son kısım: zirveden stop mesafesinin 1,5 katı geri gelirse kapat
    "balina_takip": True,            # balinalar azalttıkça aynı oranda azalt
    "balina_cikis_orani": 0.25,      # balinaların pozisyonu zirvenin %25'ine düşerse hepsini kapat
    "gunluk_max_kayip_yuzde": 15,    # gün içinde bu kadar kayıpta yeni işlem açma
    "toplam_max_dusus_yuzde": 40,    # zirveden bu kadar düşüşte hepsini kapat ve dur
    "stop_sonrasi_bekle_saat": 6,
    "kar_koru_R": 1.5,
    "ta_mod": "yok",                 # teknik analiz: "yok", "macd" (1.3/0.7) ya da "puan" (0/3→0.6x … 3/3→1.4x)
    "ta_kirilim_kat": 0,             # fiyat 20 günlük zirveyi (long) / dibi (short) kırıyorsa işlem büyüklüğü çarpanı (0 = kapalı)
    "ta_adx_kat": 0,                 # 4s ADX ta_adx_esik'ten büyükse (güçlü trend) çarpan (0 = kapalı)
    "ta_adx_esik": 25,
    "ta_oynaklik_hedef": 0,          # saatlik ATR/fiyat hedefi: sakin piyasada büyük, oynakta küçük gir (0 = kapalı)
    "ta_min_uyum": 0,                # en az kaç gösterge (MACD, trend, 24s) balinayla aynı yönde olmalı (0 = filtre yok)
    "elle_max": 5,                   # senin elle açtığın işlemler için yer
    "bot_yedek": 3,                  # bota her zaman bu kadar işlemin parası ayrılır
    "fren_kaldirac": 3,              # otomatik fren devredeyken kaldıraç
    "fren_min_islem": 12,            # fren için en az kaç bot işlemine bakılır (son 20)
    "ozet_saat": 22,                 # Telegram akşam özeti (İstanbul saati)               # kopya işlemde kâr stop mesafesinin bu katına gelince stop girişe (0 = kapalı)
    "tg_oneri_puan": 75,             # Telegram'a bu puan ve üstü öneriler gider    # bir coinde stop olunca o coine bu kadar saat girme
    "max_ayni_yon": 3,               # aynı yönde (hepsi long ya da hepsi short) en fazla kaç işlem
    "trend_teyidi": True,            # fiyat 1 saatlik 50 mumluk ortalamanın ters tarafındaysa girme (skor 80+ hariç)
    "defter_dengesizlik_max": 0.5,   # emir defterinde %1 içinde karşı taraf bu kadar ağırsa girme (0-1)
    "fonlama_max_yillik": 60,        # bizim ödeyeceğimiz fonlama yıllık %60'tan fazlaysa girme
    "sikisma_filtresi": True,        # fiyat balinaların tersine %5+ gitmiş ve açık pozisyon artıyorsa girme
    # --- çoğunluk modu: toplu giriş beklemeden, taze bir çoğunluğa katıl (ör. 4-1, 5-2, 6-1)
    "cogunluk_modu": True,
    "cogunluk_min_balina": 1,        # çoğunluk tarafında en az bu kadar balina (1-0, 2-1, 2-0 de olur)
    "cogunluk_oran": 2,              # çoğunluk / azınlık en az bu oran (2-1 = 2; karşı taraf 0 ise her zaman geçer)
    "cogunluk_min_usd": 300_000,     # çoğunluk tarafında en az bu kadar para (küçük oyuncuları sayma)
    "az_balina_kucult": True,        # 1 balina: %60, 2 balina: %80, 3+: tam büyüklük
    "cogunluk_gec_kalma": 4,         # fiyat çoğunluğun ortalama girişinden bu kadar kârdaysa geç kalınmış say
    # --- dönüş modu: yorgun çoğunluk kâr alırken azınlıkta yeni girenlerle ters yöne gir
    "donus_modu": False,
    "donus_boyut": 0.5,              # dönüş işlemlerinde normal büyüklüğün yarısı
    # --- çıkış: bizim taraftaki çoğunluk yorulursa (kâr alıyorsa) yarısını kapat, dönüş başlarsa hepsini
    "yorgunlukta_azalt": True,
    # --- VIP modu: en iyi balinalar yeni pozisyon açınca hemen kopyala (skor/trend/çoğunluk şartı yok)
    # --- KOPYA MODU (ana mod): takip edilen balinaların YENİ pozisyonları
    #   ilk 20 coin (hacme göre): kısa sürede en az 2 balina, her biri en az 1M$ aynı yöne → gir
    #   21-100. coinler: tek balina en az 100K$, hedge değilse → gir
    #   balinanın kopya karnesi (son 30 gün) eksideyse o balina kopyalanmaz
    "kopya_modu": True,
    "toplu_modu": False,             # eski "toplu giriş" yolu
    "coin_siniri": 100,              # hacme göre ilk kaç coin
    "ust_coin_sayisi": 20,           # "ilk 20" grubu
    "ust_min_usd": 1_000_000,        # ilk 20 coinde balina başına en az
    "ust_min_balina": 2,             # ilk 20 coinde en az kaç balina
    "ust_pencere_saat": 2,           # ilk 20 coinde balinalar en fazla bu kadar saat arayla girmiş olmalı
    "alt_min_usd": 100_000,          # 21-100. coinlerde en az
    "alt_tam_usd": 0,                # bunun altındaki girişlerde (alt_min_usd ile arası) teknik analiz şartı aranır
    "alt_dusuk_uyum": 2,             # o küçük girişler için en az kaç gösterge aynı yönde olmalı
    "ust_tek_uyum": 0,               # ilk 20 coinde tek balinayla girmek için gereken teknik analiz uyumu (0 = kapalı)
    "ta_katlar": [0.6, 0.85, 1.15, 1.4],  # 0/3, 1/3, 2/3, 3/3 uyumda işlem büyüklüğü
    "hisse_modu": True,              # trade[XYZ] hisse/emtia piyasaları (NVDA, SP500, GOLD...)
    "hisse_siniri": 50,              # hacme göre ilk kaç hisse/emtia
    "hisse_min_usd": 250_000,        # tek balina en az bu kadar yeni pozisyon açarsa
    "hisse_haftasonu": True,         # cuma 20:00 - pazartesi 14:30 (UTC) arası yeni hisse işlemi açma (testte hafta sonu açılanlar %23 kazandı)
    "karne_min": 0,                  # balinanın 30 günlük kopya getirisi bundan düşükse kopyalama (0 = eksi olmasın)
    "canli_karne_min_islem": 3,      # canlıda en az bu kadar işlemden sonra kopyası zarardaysa da bırak
    "guven_min": 0,                  # güvenilirlik puanı bundan düşükse girme (0 = puan sadece bilgi; testte filtre işe yaramadı)
    "guven_boyut": False,            # True: puana göre işlem büyüklüğü %60-100 (testte kapalıydı)
    "vip_kaldirac": 3,
    "inanc_boyut": True,             # balina hesabının <%5'i: 0.6x, %5-20: 1x, >%20: 1.4x (testte 261$ → 295$)
    "coin_karnesi": True,
    "inanc_kucuk": 0.5,              # balina hesabının <%5'ini koyduysa
    "inanc_buyuk": 1.6,              # balina hesabının >%20'sini koyduysa
    "ters_balina_orani": 1.0,        # takip edilen başka balinalar ters yönde en az bu kat büyüklükteyse girme (0 = kapalı)
    "buyuk_kripto_usd": 10_000_000,  # tek balina bir kriptoda 10 dk içinde bu kadar açarsa (ilk 20 coin dahil) tek başına yeter
    "buyuk_hisse_usd": 5_000_000,            # balina bir coinde (60 gün, en az 2 kopya) zarar ettiriyorsa o coinde kopyalama
    "vip_boyut": 0.73,               # tam güvende normal marjinin bu kadarı (güvene göre %60'ına kadar küçülür)
    "vip_gec_kalma": 2,              # fiyat balinanın girişinden bu kadar (%) kaçtıysa girme
    "vip_gecerlilik_dk": 30,         # yeni pozisyon görüldükten sonra en geç kaç dakika içinde girilir
}
STOCK_DEXS = ["xyz"]
KOMUT_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot_komut.json")
VIP_SEED = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "vip_karne_baslangic.json")
FEE = 0.00045       # taker komisyonu
SLIP = 0.0008       # sanal kayma
MIN_NOTIONAL = 11   # Hyperliquid en küçük emir ~10$


def now_ms():
    return int(time.time() * 1000)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def sgn(side):
    return 1 if side == "LONG" else -1


# ============================================================ borsa bağlantıları
class Paper:
    """Sanal borsa: gerçek fiyatlar, sanal para."""
    name = "sanal"

    def __init__(self, book, mids):
        self.book, self.mids = book, mids

    def max_lev(self, coin, data_coin):
        return float((data_coin or {}).get("max_lev") or 10)

    def equity(self):
        u = sum(p["sz"] * (self.mids.get(c, p["entry"]) - p["entry"]) * sgn(p["side"])
                for c, p in self.book["positions"].items())
        return self.book["cash"] + u

    def open(self, coin, side, usd, lev, px):
        fill = px * (1 + SLIP * sgn(side))
        sz = usd / fill
        fee = usd * FEE
        self.book["cash"] -= fee
        self.book["fees"] = self.book.get("fees", 0) + fee
        return fill, sz

    def reduce(self, coin, pos, sz, px, at_px=None):
        fill = (at_px or px) * (1 - SLIP * sgn(pos["side"]))
        pnl = sz * (fill - pos["entry"]) * sgn(pos["side"])
        fee = sz * fill * FEE
        self.book["cash"] += pnl - fee
        self.book["fees"] = self.book.get("fees", 0) + fee
        return fill, pnl - fee

    def set_stop(self, coin, pos, stop_px):
        return None

    def exchange_size(self, coin):
        p = self.book["positions"].get(coin)
        return p["sz"] if p else 0.0

    def stop_hit(self, coin, pos, px):
        return (px <= pos["stop"]) if pos["side"] == "LONG" else (px >= pos["stop"])


class Real:
    """Hyperliquid gerçek hesap (API cüzdanı ile; para çekemez, sadece işlem yapar)."""
    name = "gercek"

    def __init__(self, book, mids):
        from hyperliquid.info import Info
        from hyperliquid.exchange import Exchange
        from hyperliquid.utils import constants
        import eth_account
        self.book, self.mids = book, mids
        self.addr = os.environ["HL_ADDRESS"].strip().lower()
        wallet = eth_account.Account.from_key(os.environ["HL_AGENT_KEY"].strip())
        self.dexs = ["", *STOCK_DEXS]
        self.info = Info(constants.MAINNET_API_URL, skip_ws=True, perp_dexs=self.dexs)
        self.ex = Exchange(wallet, constants.MAINNET_API_URL, account_address=self.addr, perp_dexs=self.dexs)
        meta = self.info.meta()
        self.meta = {u["name"]: u for u in meta["universe"]}
        for dx in STOCK_DEXS:
            try:
                self.meta.update({u["name"]: u for u in G.post_info({"type": "meta", "dex": dx})["universe"]})
            except Exception as e:
                print("hisse meta alınamadı", dx, e)
        self._state = None
        self._eq = None
        try:
            self.mode = G.post_info({"type": "userAbstraction", "user": self.addr})
        except Exception:
            self.mode = None
        self.unified = isinstance(self.mode, str) and self.mode != "disabled" and self.mode != "default"

    # ---- yardımcılar
    def _st(self, fresh=False):
        """Ana borsa + hisse alt borsaları birleşik: pozisyonlar tek listede, hesap değeri toplam."""
        if fresh or self._state is None:
            st_ = self.info.user_state(self.addr)
            aps = list(st_.get("assetPositions", []))
            av = float(st_["marginSummary"]["accountValue"])
            for dx in STOCK_DEXS:
                try:
                    x = self.info.user_state(self.addr, dx)
                    aps += x.get("assetPositions", [])
                    av += float(x["marginSummary"]["accountValue"])
                except Exception as e:
                    print("hisse hesabı okunamadı", dx, e)
            st_ = dict(st_); st_["assetPositions"] = aps
            st_["marginSummary"] = dict(st_["marginSummary"], accountValue=str(av))
            self._state = st_
            self._eq = None
        return self._state

    def szd(self, coin):
        return int(self.meta[coin]["szDecimals"])

    def rsz(self, coin, sz):
        f = 10 ** self.szd(coin)
        return math.floor(sz * f + 1e-9) / f

    def rpx(self, coin, px):
        return round(float(f"{px:.5g}"), max(0, 6 - self.szd(coin)))

    @staticmethod
    def _ok(r):
        if not isinstance(r, dict) or r.get("status") != "ok":
            raise RuntimeError(f"borsa reddetti: {r}")
        sts = (r.get("response") or {}).get("data", {}).get("statuses", [])
        for s in sts:
            if isinstance(s, dict) and "error" in s:
                raise RuntimeError(s["error"])
        return sts

    def max_lev(self, coin, data_coin):
        m = self.meta.get(coin)
        return float(m.get("maxLeverage", 0)) if m and not m.get("isDelisted") else 0

    def equity(self):
        """Toplam hesap değeri. Birleşik hesapta USDC spot tarafında durur, perps alanı 0 görünür."""
        if self._eq is not None and self._state is not None:
            return self._eq
        st = self._st()
        perp = float(st["marginSummary"]["accountValue"])
        if not self.unified:
            self._eq = perp
            return perp
        usdc = 0.0
        try:
            sp = G.post_info({"type": "spotClearinghouseState", "user": self.addr})
            usdc = sum(float(b["total"]) for b in sp.get("balances", []) if b["coin"] == "USDC")
        except Exception:
            pass
        upnl = sum(float(ap["position"].get("unrealizedPnl") or 0) for ap in st.get("assetPositions", []))
        iso = sum(float(ap["position"].get("marginUsed") or 0) for ap in st.get("assetPositions", [])
                  if (ap["position"].get("leverage") or {}).get("type") == "isolated")
        # İzole marjin USDC'den düşülüp pozisyona ayrılıyorsa: usdc + izole marjin (k/z dahil).
        # Düşülmüyorsa: usdc + k/z. İkisinden büyüğünü değil, mantıklı olanı seçmek için kayıt tutuyoruz.
        a = usdc + perp
        b = usdc + upnl
        c = usdc + iso
        self.raw = {"usdc": round(usdc, 4), "perp_av": round(perp, 4), "upnl": round(upnl, 4), "iso_margin": round(iso, 4),
                    "a": round(a, 4), "b": round(b, 4), "c": round(c, 4)}
        print("    hesap ham:", self.raw)
        # pozisyon yoksa hepsi aynı; pozisyon varken en tutarlı olanı: portföy geçmişinin son değeri
        val = a
        try:
            pf = G.post_info({"type": "portfolio", "user": self.addr})
            per = {k: v for k, v in pf} if isinstance(pf, list) else {}
            h = (per.get("day") or {}).get("accountValueHistory") or []
            if h and now_ms() - int(h[-1][0]) < 20 * 60_000:
                pv = float(h[-1][1])
                self.raw["portfolio"] = pv
                # anlık k/z farkını ekle (portföy değeri birkaç dakika gecikebilir)
                val = pv if abs(pv - a) > 0.5 and abs(pv - b) > 0.5 and abs(pv - c) > 0.5 else \
                    min((a, b, c), key=lambda x: abs(x - pv))
        except Exception:
            pass
        self._eq = val
        return val

    def exchange_size(self, coin):
        for ap in self._st().get("assetPositions", []):
            p = ap["position"]
            if p["coin"] == coin:
                return abs(float(p["szi"]))
        return 0.0

    def liq_of(self, coin):
        for ap in self._st(fresh=True).get("assetPositions", []):
            p = ap["position"]
            if p["coin"] == coin and p.get("liquidationPx"):
                return float(p["liquidationPx"])
        return None

    def entry_of(self, coin):
        for ap in self._st().get("assetPositions", []):
            p = ap["position"]
            if p["coin"] == coin:
                return float(p.get("entryPx") or 0)
        return None

    def open(self, coin, side, usd, lev, px):
        L = int(max(1, min(lev, self.max_lev(coin, None))))
        self._ok(self.ex.update_leverage(L, coin, False))            # izole marjin
        sz = self.rsz(coin, usd / px)
        if sz <= 0:
            raise RuntimeError("emir çok küçük")
        sts = self._ok(self.ex.market_open(coin, side == "LONG", sz, None, 0.01))
        fill = None
        for s in sts:
            if isinstance(s, dict) and "filled" in s:
                fill = float(s["filled"]["avgPx"]); sz = float(s["filled"]["totalSz"])
        if fill is None:
            raise RuntimeError(f"emir dolmadı: {sts}")
        self._state = None; self._eq = None
        return fill, sz

    def reduce(self, coin, pos, sz, px, at_px=None):
        sz = min(self.rsz(coin, sz), self.exchange_size(coin))
        if sz <= 0:
            return px, 0.0
        sts = self._ok(self.ex.market_close(coin, sz, None, 0.01))
        fill = px
        for s in sts:
            if isinstance(s, dict) and "filled" in s:
                fill = float(s["filled"]["avgPx"]); sz = float(s["filled"]["totalSz"])
        self._state = None; self._eq = None
        pnl = sz * (fill - pos["entry"]) * sgn(pos["side"]) - sz * fill * FEE
        return fill, pnl

    def cancel(self, coin, oid):
        if oid:
            try:
                self.ex.cancel(coin, int(oid))
            except Exception:
                pass

    def set_stop(self, coin, pos, stop_px):
        """Borsada duran stop emri (bot kapansa bile çalışır)."""
        self.cancel(coin, pos.get("sl_oid"))
        sz = self.rsz(coin, self.exchange_size(coin))
        if sz <= 0:
            return None
        is_buy = pos["side"] == "SHORT"                               # short'u kapatmak için al
        trig = self.rpx(coin, stop_px)
        lim = self.rpx(coin, stop_px * (1.08 if is_buy else 0.92))    # kayma payı
        sts = self._ok(self.ex.order(coin, is_buy, sz, lim,
                                     {"trigger": {"triggerPx": trig, "isMarket": True, "tpsl": "sl"}},
                                     reduce_only=True))
        for s in sts:
            if isinstance(s, dict):
                for v in s.values():
                    if isinstance(v, dict) and "oid" in v:
                        return v["oid"]
        return None

    def open_trigger_oids(self):
        try:
            out = set()
            for dx in self.dexs:
                out |= {o["oid"] for o in self.info.frontend_open_orders(self.addr, dx)}
            return out
        except Exception:
            return None

    def stop_hit(self, coin, pos, px):
        return self.exchange_size(coin) <= 0                         # borsadaki stop çalışmış (ya da panelden kapatıldı)

    def acik_emirler(self):
        try:
            out = []
            for dx in self.dexs:
                out += self.info.frontend_open_orders(self.addr, dx)
            return out
        except Exception:
            return None

    def kapanis(self, coin, since):
        """Bu coinde since'ten beri kapanış dolumları: (ortalama fiyat, adet, net kâr/zarar)."""
        try:
            fs = [f for f in self.info.user_fills_by_time(self.addr, int(since)) if f["coin"] == coin and "Close" in f.get("dir", "")]
        except Exception as e:
            print("dolumlar okunamadı", e)
            return None
        if not fs:
            return None
        sz = sum(float(f["sz"]) for f in fs)
        pxs = sum(float(f["px"]) * float(f["sz"]) for f in fs) / sz
        pnl = sum(float(f["closedPnl"]) - float(f["fee"]) for f in fs)
        return pxs, sz, pnl, max(int(f["time"]) for f in fs)


# ============================================================ defter işlemleri
def new_book(cfg):
    return {"cash": float(cfg["sermaye"]), "start": float(cfg["sermaye"]), "peak": float(cfg["sermaye"]),
            "positions": {}, "history": [], "fees": 0.0, "halted": False, "halt_reason": "",
            "day": {"date": "", "start": float(cfg["sermaye"])}, "events": []}


def log(book, text):
    book["events"].insert(0, {"t": now_ms(), "text": text})
    del book["events"][200:]
    print(f"  [{book.get('_name')}] {text}")


def close_part(book, be, coin, frac_of_now, px, reason, at_px=None):
    pos = book["positions"][coin]
    sz = pos["sz"] * frac_of_now
    full = frac_of_now >= 0.999 or (pos["sz"] - sz) * px < MIN_NOTIONAL
    if full:
        sz = pos["sz"]
    elif sz * px < MIN_NOTIONAL:
        return False
    fill, pnl = be.reduce(coin, pos, sz, px, at_px)
    pos["realized"] = pos.get("realized", 0) + pnl
    pos["sz"] -= sz
    pos["son_dolum"] = now_ms()                                       # bu kapanış dolumları sayıldı
    pos["exits"].append({"t": now_ms(), "px": fill, "sz": sz, "pnl": round(pnl, 4), "reason": reason})
    if full or pos["sz"] * px < 1:
        if hasattr(be, "cancel"):
            be.cancel(coin, pos.get("sl_oid"))
        res = pos["realized"] - pos.get("giris_ucret", 0)
        book["history"].insert(0, {"coin": coin, "side": pos["side"], "lev": pos["lev"], "entry": pos["entry"],
                                   "t_open": pos["t"], "t_close": now_ms(), "exit_px": fill,
                                   "pnl": round(res, 2), "margin": pos["margin"],
                                   "pct": round(res / pos["margin"] * 100, 1) if pos["margin"] else 0,
                                   "reason": reason, "score": pos.get("score"), "exits": pos["exits"],
                                   "mode": pos.get("mode"), "kim": "sen" if pos.get("mode") == "elle" else "bot",
                                   "takip": bool(pos.get("takip"))})
        del book["history"][300:]
        vip_record(book, pos, res, coin)
        del book["positions"][coin]
        log(book, f"{coin} {pos['side']} KAPANDI ({reason}) → {'+' if res >= 0 else ''}{res:.2f}$")
    else:
        log(book, f"{coin} %{frac_of_now*100:.0f} azaltıldı ({reason}) → {'+' if pnl >= 0 else ''}{pnl:.2f}$")
    return True


def sinif(coin):
    return "hisse" if ":" in (coin or "") else "kripto"


def vip_record(book, pos, res, coin=None):
    """Kopya işlemi kapandı: o balinanın o sınıftaki (kripto/hisse) canlı karnesine yaz."""
    if not pos.get("follow_only") and pos.get("mode") != "vip" or not pos.get("cohort") or pos.get("elle") \
            or pos.get("mode") == "elle":
        return
    for a in pos["cohort"]:
        k = book.setdefault("vip_karne", {}).setdefault(f"{sinif(coin or pos.get('coin'))}:{a}", {"n": 0, "ret": 0.0, "pnl": 0.0})
        k["n"] += 1
        k["ret"] = round(k["ret"] + (res / pos["margin"] if pos.get("margin") else 0), 4)
        k["pnl"] = round(k["pnl"] + res / len(pos["cohort"]), 2)


def seed_of(seed, addr, cls):
    x = seed.get(addr) or {}
    if "n" in x:                                               # eski biçim (tek karne) = kripto
        return x if cls == "kripto" else {"n": 0, "ret": 0.0}
    return x.get(cls) or {"n": 0, "ret": 0.0}


def vip_status(book, addr, cfg, seed, cls="kripto"):
    """(30 günlük kopya işlem sayısı, toplam getiri, engelli mi) — kripto ve hisse için AYRI.
    Karne 6 saatte bir son 30 günden yeniden hesaplanır; canlı kopyalar zarardaysa da balina o sınıfta bırakılır."""
    a = seed_of(seed, addr, cls)
    b = book.get("vip_karne", {}).get(f"{cls}:{addr}", {"n": 0, "ret": 0.0})
    blocked = (a["n"] > 0 and a["ret"] < cfg.get("karne_min", 0)) or \
              (b["n"] >= cfg.get("canli_karne_min_islem", 3) and b["ret"] < 0)
    return a["n"], a["ret"], blocked


def cohort_usd(coin, side, addrs, whale_pos):
    tot = 0.0
    for a in addrs:
        for p in whale_pos.get(a, []):
            if p["coin"] == coin and p["side"] == side:
                tot += p["usd"]
    return tot


def manage(book, be, coins, mids, whale_pos, cfg):
    levels = cfg["kar_al"]
    for coin in list(book["positions"]):
        pos = book["positions"][coin]
        px = mids.get(coin)
        if not px:
            continue
        s = sgn(pos["side"])
        # fonlama (sanal defter): long'lar pozitif fonlamada öder, short'lar alır
        if be.name == "sanal":
            apr = (coins.get(coin) or {}).get("funding_apr") or 0
            last = pos.get("fund_t", pos["t"])
            hrs = (now_ms() - last) / 3600_000
            cost = pos["sz"] * px * (apr / 100 / (24 * 365)) * hrs * s
            book["cash"] -= cost
            pos["fund_paid"] = pos.get("fund_paid", 0) + cost
            pos["fund_t"] = now_ms()
        # 1) stop çalıştı mı
        if be.stop_hit(coin, pos, px):
            if (pos["stop"] - pos["entry"]) * s < 0:                  # zararla kapanan stop → bekleme
                book.setdefault("cooldown", {})[coin] = now_ms()
            if be.name == "sanal":
                close_part(book, be, coin, 1.0, px, "stop", at_px=pos["stop"])
            else:
                res = (pos["stop"] - pos["entry"]) * pos["sz"] * s - pos["sz"] * pos["stop"] * FEE
                cik_px, neden_ = pos["stop"], "borsadaki stop"
                kp = be.kapanis(coin, pos.get("son_dolum", pos["t"]) + 1) if hasattr(be, "kapanis") else None
                if kp:
                    cik_px, _, res, _ = kp
                    if abs(cik_px / pos["stop"] - 1) > 0.006:
                        neden_ = "borsada kapatıldı (panelden ya da kâr al emri)"
                pos["exits"].append({"t": now_ms(), "px": cik_px, "sz": pos["sz"], "pnl": round(res, 4),
                                     "reason": neden_})
                pos["realized"] = pos.get("realized", 0) + res - pos.get("giris_ucret", 0)
                pos["sz"] = 0
                book["history"].insert(0, {"coin": coin, "side": pos["side"], "lev": pos["lev"],
                                           "entry": pos["entry"], "t_open": pos["t"], "t_close": now_ms(),
                                           "exit_px": cik_px, "pnl": round(pos["realized"], 2),
                                           "margin": pos["margin"],
                                           "pct": round(pos["realized"] / pos["margin"] * 100, 1),
                                           "reason": neden_, "score": pos.get("score"),
                                           "exits": pos["exits"], "mode": pos.get("mode"),
                                           "kim": "sen" if pos.get("mode") == "elle" else "bot", "takip": bool(pos.get("takip"))})
                vip_record(book, pos, pos["realized"], coin)
                del book["positions"][coin]
                log(book, f"{coin} {neden_} ile kapandı ({pos['realized']:+.2f}$)")
            continue
        pos["best"] = max(pos["best"], px) if s > 0 else min(pos["best"], px)
        c = coins.get(coin)
        vip = pos.get("follow_only") or pos.get("mode") == "vip"
        # 2) uzlaşı bozuldu mu (VIP işlemlerde bakılmaz: sadece kendi balinasını takip eder)
        if not vip and c and ((c.get("sig_side") and c["sig_side"] != pos["side"] and c.get("score", 0) >= 50)
                  or c.get("score", 0) < 30):
            close_part(book, be, coin, 1.0, px, "balina uzlaşısı bozuldu")
            continue
        # 2b) çoğunluğun evresi: bizim taraf yoruldu mu, dönüş mü başladı
        ev = (c or {}).get("evre")
        if not vip and cfg["yorgunlukta_azalt"] and ev and ev["side"] == pos["side"]:
            if ev["phase"] == "dönüş başlıyor":
                close_part(book, be, coin, 1.0, px, "çoğunluk kâr alıyor, ters yönde yeni girişler var")
                continue
            if ev["phase"] == "yorgun çoğunluk" and not pos.get("tired_cut"):
                pos["tired_cut"] = True
                close_part(book, be, coin, 0.5, px, "çoğunluk kâr almaya başladı (yarısı kapatıldı)")
                if coin not in book["positions"]:
                    continue
        # 3) bizi sokan balinalar ne yapıyor
        if cfg["balina_takip"] and pos.get("cohort"):
            cur = cohort_usd(coin, pos["side"], pos["cohort"], whale_pos)
            pos["cohort_peak"] = max(pos.get("cohort_peak", 0), cur)
            if pos["cohort_peak"] > 0:
                ratio = cur / pos["cohort_peak"]
                pos["cohort_ratio"] = round(ratio, 3)
                frac_now = pos["sz"] / pos["sz0"]
                if ratio <= cfg["balina_cikis_orani"]:
                    close_part(book, be, coin, 1.0, px, "balinalar çıktı")
                    continue
                if ratio < frac_now - 0.15:
                    if close_part(book, be, coin, 1 - ratio / frac_now, px,
                                  f"balinalar %{(1-ratio)*100:.0f} azalttı"):
                        if coin not in book["positions"]:
                            continue
        # 4) kâr kademeleri (VIP'te yok: balina kapatınca kapatırız)
        R = (px - pos["entry"]) / pos["entry"] * s / pos["d"]
        pos["R"] = round(R, 2)
        if vip:
            # kârı koruyan stop: kâr stop mesafesinin kar_koru_R katına ulaşınca stop girişe (+ücret payı) çekilir.
            # 6 ay testi: 1.5x ile iki dönemde de daha iyi, düşüş artmadı.
            kk = cfg.get("kar_koru_R", 0)
            if kk and (pos.get("mode") != "elle" or pos.get("takip")) and not pos.get("korundu") and R >= kk:
                ns = pos["entry"] * (1 + 0.003 * s)
                if (ns - pos["stop"]) * s > 0 and (px - ns) * s > 0:
                    pos["stop"] = ns
                    pos["sl_oid"] = be.set_stop(coin, pos, ns)
                    pos["korundu"] = True
                    log(book, f"{coin} kâr {R:.1f}R oldu, stop girişe çekildi, artık zarar edemez")
            continue
        while pos["tp_done"] < len(levels) and R >= levels[pos["tp_done"]][0]:
            k, pct = levels[pos["tp_done"]]
            pos["tp_done"] += 1
            # kademe hedefi: o ana kadar toplam ne kadar satılmış olmalı. Balinalarla birlikte zaten
            # o kadar satıldıysa ekstra satma.
            keep = 1 - sum(x[1] for x in levels[:pos["tp_done"]]) / 100
            frac_now = pos["sz"] / pos["sz0"]
            if frac_now > keep + 0.02:
                close_part(book, be, coin, 1 - keep / frac_now, px, f"kâr kademesi {pos['tp_done']} ({k:g}R)")
            else:
                log(book, f"{coin} kâr kademesi {pos['tp_done']} geçildi (balinalarla birlikte zaten satılmıştı)")
            if coin not in book["positions"]:
                break
            if pos["tp_done"] == 1:                                   # stop'u girişe çek
                pos["stop"] = pos["entry"] * (1 + 0.001 * s)
                pos["sl_oid"] = be.set_stop(coin, pos, pos["stop"])
                log(book, f"{coin} stop girişe çekildi, artık zarar edemez")
        if coin not in book["positions"]:
            continue
        # 5) iz süren stop (son kısım)
        if pos["tp_done"] >= len(levels):
            trail = pos["best"] * (1 - cfg["iz_stop_kat"] * pos["d"] * s)
            better = (trail > pos["stop"] * 1.002) if s > 0 else (trail < pos["stop"] * 0.998)
            if better:
                pos["stop"] = trail
                pos["sl_oid"] = be.set_stop(coin, pos, trail)


def skip(st, coin, why):
    st.setdefault("skips", {})[coin] = {"t": now_ms(), "why": why}


def ema(vals, n):
    k = 2 / (n + 1)
    e = vals[0]
    for v in vals[1:]:
        e = v * k + e * (1 - k)
    return e


def market_checks(coin, side, px, score, cfg, st):
    """Trend ve emir defteri teyidi. (geçti_mi, not)"""
    s = sgn(side)
    if cfg["trend_teyidi"]:
        try:
            cs = G.post_info({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1h",
                                                                  "startTime": now_ms() - 4 * 24 * 3600_000,
                                                                  "endTime": now_ms()}})
            closes = [float(x["c"]) for x in cs][-80:]
            if len(closes) >= 50:
                e50 = ema(closes, 50)
                if (px - e50) * s < 0 and score < 80:
                    skip(st, coin, f"trend tersine: fiyat 1s/50 ortalamanın {'altında' if s > 0 else 'üstünde'}")
                    return False
        except Exception:
            pass
    try:
        book = G.post_info({"type": "l2Book", "coin": coin})
        bids, asks = book["levels"]
        bid = sum(float(x["px"]) * float(x["sz"]) for x in bids if float(x["px"]) >= px * 0.99)
        ask = sum(float(x["px"]) * float(x["sz"]) for x in asks if float(x["px"]) <= px * 1.01)
        if bid + ask > 0:
            imb = (bid - ask) / (bid + ask)
            st.setdefault("book_imb", {})[coin] = round(imb, 2)
            if imb * s < -cfg["defter_dengesizlik_max"]:
                skip(st, coin, f"emir defteri ters: %1 içinde {'satış' if s > 0 else 'alış'} tarafı çok ağır ({imb:+.2f})")
                return False
    except Exception:
        pass
    return True


def nm_(c):
    return (c or "").split(":")[-1]


def usd_s(x):
    return f"{x/1e6:.1f}M$" if x >= 1e6 else f"{x/1e3:.0f}K$"


def coin_ok(e, cfg):
    """Coin ilk 100'de mi ve pozisyon o grubun eşiğini geçiyor mu."""
    if e.get("srank"):
        return cfg.get("hisse_modu", False) and e["srank"] <= cfg["hisse_siniri"] and e["usd"] >= cfg["hisse_min_usd"]
    r = e.get("crank")
    if not r or r > cfg["coin_siniri"]:
        return False
    return e["usd"] >= (cfg["ust_min_usd"] if r <= cfg["ust_coin_sayisi"] else cfg["alt_min_usd"])


def guven(use, late, seed, wmap, cfg):
    """Güvenilirlik puanı 0-100 ve parçaları.
    balina kalitesi 25 · kopya karnesi 30 · inanç (pozisyon/hesap) 20 · balina sayısı 10 · fiyat yakınlığı 15"""
    q = sum(min(1, max(0, ((wmap.get(e["addr"], {}).get("puan") or 50) - 45) / 45)) for e in use) / len(use)
    ks = []
    for e in use:
        k = seed.get(e["addr"])
        if not k or not k.get("n"):
            ks.append(0.3)                                   # karnesi yok: orta-altı
        else:
            ks.append(min(1, max(0, k["ret"] / 1.0)) * 0.8 + (0.2 if (k.get("win") or 0) >= 0.5 else 0))
    kq = sum(ks) / len(ks)
    conv = []
    for e in use:
        av = wmap.get(e["addr"], {}).get("av") or 0
        conv.append(min(1, max(0, (e["usd"] / av - 0.03) / 0.3)) if av else 0.3)
    cv = sum(conv) / len(conv)
    nn = 1.0 if len(use) >= 2 else 0.4
    lt = min(1, max(0, 1 - max(late, 0) / max(cfg["vip_gec_kalma"], 0.1)))
    parts = {"balina": round(q * 25), "karne": round(kq * 30), "inanc": round(cv * 20),
             "sayi": round(nn * 10), "fiyat": round(lt * 15)}
    return sum(parts.values()), parts


def find_entries(book, coins, mids, cfg, st, t0):
    out = []
    for coin, c in coins.items():
        fr = c.get("fresh") or {}
        if not fr.get("trigger") or not cfg.get("toplu_modu", True):
            continue
        key = coin + fr["side"]
        first = st["seen"].setdefault(key, t0)
        lim = cfg.get("giris_gecerlilik_dk") or 0                    # 0 = süre sınırı yok
        if lim > 0 and t0 - first > lim * 60_000:
            continue                                                  # geç kaldık
        if book.setdefault("used", {}).get(key) == first:
            continue                                                  # bu toplu girişi zaten kullandık
        if t0 - book.setdefault("cooldown", {}).get(coin, 0) < cfg.get("stop_sonrasi_bekle_saat", 6) * 3600_000:
            continue                                                  # bu coinde yakın zamanda stop olduk
        if coin in book["positions"] or c.get("sig_side") != fr["side"] or c.get("score", 0) < cfg["min_skor"]:
            continue
        px = mids.get(coin) or c.get("price")
        if not px or not fr.get("avg_px"):
            continue
        s = sgn(fr["side"])
        away = (px / fr["avg_px"] - 1) * 100 * s
        if away > cfg["gec_kalma_yuzde"]:
            skip(st, coin, f"geç kalındı: fiyat balinaların girişinden %{away:.1f} uzakta")
            continue
        # ters işlem / sıkışma: fiyat balinaların tersine gidiyor ve açık pozisyon şişiyor
        if cfg["sikisma_filtresi"] and c.get("chg24") is not None and c.get("oi_chg24") is not None:
            if c["chg24"] * s < -5 and c["oi_chg24"] > 5:
                skip(st, coin, f"sıkışma riski: fiyat 24s'te %{c['chg24']:+.1f}, açık pozisyon %{c['oi_chg24']:+.0f}")
                continue
        # fonlama maliyeti
        apr = c.get("funding_apr")
        if apr is not None and apr * s > cfg["fonlama_max_yillik"]:
            skip(st, coin, f"fonlama çok pahalı (yıllık %{apr:.0f})")
            continue
        fr = dict(fr, mode="toplu giriş", boyut=1.0, key=key, first=first)
        out.append((c["score"], coin, c, fr, px))
    # ---- çoğunluk ve dönüş modları
    active = set()
    for coin, c in coins.items():
        ev = c.get("evre")
        if not ev or coin in book["positions"]:
            continue
        cand = None
        if cfg["cogunluk_modu"] and ev["phase"] == "taze çoğunluk" and c.get("sig_side") == ev["side"] \
                and ev["n"] >= cfg["cogunluk_min_balina"] and ev["n"] >= cfg["cogunluk_oran"] * max(ev["against"], 0.4) \
                and c.get("score", 0) >= cfg["min_skor"] \
                and (c["long_usd"] if ev["side"] == "LONG" else c["short_usd"]) >= cfg.get("cogunluk_min_usd", 0):
            boy = min(1.0, 0.4 + 0.2 * ev["n"]) if cfg.get("az_balina_kucult", True) else 1.0
            cand = {"side": ev["side"], "whales": ev["n"], "against": ev["against"], "addrs": ev["addrs"],
                    "usd": round(c["long_usd"] if ev["side"] == "LONG" else c["short_usd"]),
                    "avg_px": ev.get("entry"), "mode": "çoğunluk", "boyut": boy}
        elif cfg["donus_modu"] and ev["phase"] == "dönüş başlıyor" and ev.get("min_addrs"):
            opp = "SHORT" if ev["side"] == "LONG" else "LONG"
            cand = {"side": opp, "whales": ev["new_min"], "against": ev["n"], "addrs": ev["min_addrs"],
                    "usd": ev["new_min_usd"], "avg_px": None, "mode": "dönüş", "boyut": cfg["donus_boyut"]}
        if not cand:
            continue
        key = f"{coin}|{cand['side']}|{cand['mode']}"
        active.add(key)
        first = st.setdefault("seen2", {}).setdefault(key, t0)
        if book.setdefault("used", {}).get(key) == first:
            continue
        if t0 - book.setdefault("cooldown", {}).get(coin, 0) < cfg.get("stop_sonrasi_bekle_saat", 6) * 3600_000:
            continue
        if any(x[1] == coin for x in out):
            continue
        px = mids.get(coin) or c.get("price")
        if not px:
            continue
        s = sgn(cand["side"])
        if cand["mode"] == "çoğunluk" and cand["avg_px"]:
            gain = (px / cand["avg_px"] - 1) * 100 * s
            if gain > cfg["cogunluk_gec_kalma"]:
                skip(st, coin, f"çoğunluk zaten %{gain:.1f} kârda, geç kalınmış")
                continue
        if cfg["sikisma_filtresi"] and c.get("chg24") is not None and c.get("oi_chg24") is not None \
                and c["chg24"] * s < -5 and c["oi_chg24"] > 5:
            skip(st, coin, f"sıkışma riski: fiyat 24s'te %{c['chg24']:+.1f}, açık pozisyon %{c['oi_chg24']:+.0f}")
            continue
        apr = c.get("funding_apr")
        if apr is not None and apr * s > cfg["fonlama_max_yillik"]:
            skip(st, coin, f"fonlama çok pahalı (yıllık %{apr:.0f})")
            continue
        cand["key"], cand["first"] = key, first
        out.append((c.get("score", 0), coin, c, cand, px))
    for k in [k for k in st.get("seen2", {}) if k not in active]:
        del st["seen2"][k]
    # ---- KOPYA MODU
    if cfg.get("kopya_modu"):
        seed = st.get("_vip_seed", {})
        wmap = st.get("_wmap", {})
        evs = [e for e in st.get("vip_new", []) if coin_ok(e, cfg)]
        groups = {}
        for e in evs:
            groups.setdefault((e["coin"], e["side"]), []).append(e)
        for (coin, side), es in groups.items():
            es.sort(key=lambda e: e["t"])
            last = es[-1]
            if t0 - last["t"] > cfg["vip_gecerlilik_dk"] * 60_000 or coin in book["positions"]:
                continue
            ust = bool(last.get("crank")) and last["crank"] <= cfg["ust_coin_sayisi"]
            if ust:
                win = [e for e in es if last["t"] - e["t"] <= cfg["ust_pencere_saat"] * 3600_000]
                addrs = []
                for e in win:
                    if e["addr"] not in addrs:
                        addrs.append(e["addr"])
                big1 = last["usd"] >= cfg.get("buyuk_kripto_usd", 1e18) and last.get("hizli")
                if len(addrs) < cfg["ust_min_balina"] and big1:
                    addrs = [last["addr"]]
                    win = [last]
                elif len(addrs) < cfg["ust_min_balina"]:
                    tu = cfg.get("ust_tek_uyum", 0)
                    uy_ = ta_uyum(coin, side) if tu and len(addrs) == 1 else None
                    if uy_ is not None and uy_ >= tu:
                        addrs, win = [last["addr"]], [last]       # tek balina ama trend tamamen aynı yönde
                    else:
                        if len(addrs) == 1:
                            skip(st, coin, f"ilk 20 coin: 1 balina girdi ({usd_s(last['usd'])}), ikinci balina bekleniyor"
                                 + (f" (teknik analiz {uy_}/3, tek balinayla girmek için {tu}/3 lazım)" if uy_ is not None else ""))
                        continue
                use = [next(e for e in reversed(win) if e["addr"] == a) for a in addrs]
            else:
                use = [last]
                if not last.get("srank") and last["usd"] < cfg.get("alt_tam_usd", 0):
                    uy_ = ta_uyum(coin, side)
                    if uy_ is None or uy_ < cfg.get("alt_dusuk_uyum", 2):
                        skip(st, coin, f"küçük giriş ({usd_s(last['usd'])}): teknik analiz {uy_ if uy_ is not None else '?'}/3, "
                                       f"{usd_s(cfg['alt_tam_usd'])} altı için en az {cfg.get('alt_dusuk_uyum', 2)}/3 lazım")
                        continue
            key = f"{coin}|{side}|kopya|{last['addr']}|{last['t']}"
            if key in book.setdefault("used", {}):
                continue
            cls = sinif(coin)
            if cls == "hisse" and cfg.get("hisse_haftasonu", True):
                g_ = time.gmtime(t0 / 1000); hm_ = g_.tm_hour + g_.tm_min / 60
                if (g_.tm_wday == 4 and hm_ >= 20) or g_.tm_wday in (5, 6) or (g_.tm_wday == 0 and hm_ < 14.5):
                    skip(st, coin, "hafta sonu: hisse piyasası kapalı, yeni hisse işlemi açılmıyor (pazartesi 17:30'da açılır)")
                    continue
            bad = [(e["addr"], vip_status(book, e["addr"], cfg, seed, cls)) for e in use]
            bad = [(a, st_) for a, st_ in bad if st_[2]]
            if bad:
                a, (n_, r_, _) = bad[0]
                skip(st, coin, f"balina {a[:8]} {cls} karnesi ekside ({n_} işlem, %{r_*100:+.0f}), kopyalanmadı")
                continue
            if t0 - book.setdefault("cooldown", {}).get(coin, 0) < cfg.get("stop_sonrasi_bekle_saat", 6) * 3600_000:
                continue
            tb = cfg.get("ters_balina_orani", 0)
            if tb:
                ua = {e["addr"] for e in use}
                ters = sum(u for a, sd, u in st.get("_coinpos", {}).get(coin, []) if a not in ua and sd != side)
                if ters >= tb * max(e["usd"] for e in use):
                    skip(st, coin, f"takip edilen başka balinalar ters yönde {usd_s(ters)} pozisyonda, girilmedi")
                    continue
            if cfg.get("coin_karnesi", True):
                kotu = [e["addr"] for e in use
                        if ((seed.get(e["addr"]) or {}).get("coin") or {}).get(coin, {}).get("n", 0) >= 2
                        and seed[e["addr"]]["coin"][coin]["ret"] < 0]
                if kotu:
                    ck = seed[kotu[0]]["coin"][coin]
                    skip(st, coin, f"balina {kotu[0][:8]} {nm_(coin)} coininde zarar ettiriyor ({ck['n']} kopya, %{ck['ret']*100:+.0f}), kopyalanmadı")
                    continue
            px = mids.get(coin)
            if not px:
                continue
            s_ = sgn(side)
            ent = [e["entry"] for e in use if e.get("entry")]
            late = max(((px / x - 1) * 100 * s_ for x in ent), default=0)
            if late > cfg["vip_gec_kalma"]:
                skip(st, coin, f"fiyat balinanın girişinden %{late:.1f} kaçmış, geç kalındı")
                continue
            score, parts = guven(use, late, {e["addr"]: seed_of(seed, e["addr"], cls) for e in use}, wmap, cfg)
            if score < cfg["guven_min"]:
                skip(st, coin, f"güvenilirlik düşük ({score}/100)")
                continue
            boy = cfg["vip_boyut"] * ((0.6 + 0.4 * min(1, max(0, (score - 45) / 45))) if cfg.get("guven_boyut") else 1.0)
            inanc, oran = 1.0, None
            if cfg.get("inanc_boyut", True):
                oranlar = [e["usd"] / wmap[e["addr"]]["av"] for e in use if (wmap.get(e["addr"]) or {}).get("av")]
                if oranlar:
                    oran = max(oranlar)
                    inanc = cfg.get("inanc_kucuk", 0.6) if oran < 0.05 else 1.0 if oran < 0.2 else cfg.get("inanc_buyuk", 1.4)
            boy *= inanc
            if any(x[1] == coin for x in out):
                out = [x for x in out if x[1] != coin]
            c = coins.get(coin) or {"coin": coin}
            mode = "çift balina" if len(use) > 1 else "tek balina"
            cand = {"side": side, "whales": len(use), "against": None, "addrs": [e["addr"] for e in use],
                    "usd": sum(e["usd"] for e in use), "avg_px": (sum(ent) / len(ent)) if ent else None,
                    "mode": mode, "boyut": round(boy, 3), "key": key, "first": es[0]["t"], "last_t": last["t"],
                    "follow_only": True, "guven": score, "guven_parts": parts, "crank": last.get("crank"),
                    "inanc": inanc, "inanc_oran": round(oran, 3) if oran is not None else None,
                    "srank": last.get("srank")}
            if last.get("srank"):
                cand["mode"] = "hisse"
            out.append((50 + score, coin, c, cand, px))
    out.sort(key=lambda x: -x[0])
    return out


def kim_doldur(book):
    """Eski geçmiş kayıtlarında kimin açtığı yok: olay kaydındaki '[elle] COIN ... AÇILDI' satırından bul."""
    for h in book.get("history", []):
        if h.get("kim"):
            continue
        sen = any(e["text"].startswith(f"[elle] {h['coin']} ") and "AÇILDI" in e["text"]
                  and abs(e["t"] - h["t_open"]) < 5 * 60_000 for e in book.get("events", []))
        h["kim"] = "sen" if sen or h.get("mode") == "elle" else "bot"


def karne(book):
    out = {}
    for kim in ("bot", "sen"):
        hs = [h for h in book.get("history", []) if h.get("kim") == kim]
        out[kim] = {"n": len(hs), "kazanan": sum(1 for h in hs if h["pnl"] > 0), "net": round(sum(h["pnl"] for h in hs), 2),
                    "en_iyi": round(max([h["pnl"] for h in hs] or [0]), 2), "en_kotu": round(min([h["pnl"] for h in hs] or [0]), 2)}
    return out


def fren_kontrol(book, cfg):
    """Otomatik fren: botun son 20 işleminin (en az fren_min_islem) toplamı zarardaysa kaldıraç fren_kaldirac'a iner.
    Toplam tekrar artıya geçince normale döner. Senin elle işlemlerin hesaba katılmaz."""
    hs = [h for h in book.get("history", []) if h.get("kim") == "bot" and h.get("t_close", 0) >= book.get("fren_baslangic", 0)][:20]
    eski = bool(book.get("fren"))
    if len(hs) >= cfg.get("fren_min_islem", 12):
        top = sum(h["pnl"] for h in hs)
        book["fren"] = top < 0
        book["fren_bilgi"] = {"n": len(hs), "toplam": round(top, 2)}
    else:
        book["fren"] = False
        book["fren_bilgi"] = {"n": len(hs), "toplam": round(sum(h["pnl"] for h in hs), 2)}
    if book["fren"] != eski:
        log(book, ("FREN DEVREDE: botun son {n} işlemi toplam {t:.2f}$ zararda, yeni işlemler {k}x açılacak"
                   if book["fren"] else "Fren kalktı: botun son {n} işlemi toplam {t:+.2f}$, kaldıraç normale döndü {k}x")
            .format(n=len(hs), t=book["fren_bilgi"]["toplam"], k=cfg["fren_kaldirac"] if book["fren"] else cfg["vip_kaldirac"]))


def _acilis_kimligi(be, coin):
    """Bu coinde son 30 dk'daki açılış dolumunun emir kimliği (sitenin koyduğu 0xba1e… işareti)."""
    try:
        fs = be.info.user_fills_by_time(be.addr, now_ms() - 30 * 60_000)
    except Exception:
        return None
    for f in sorted(fs, key=lambda f: -int(f["time"])):
        if f["coin"] == coin and "Open" in f.get("dir", "") and str(f.get("cloid") or "").startswith("0xba1e"):
            return f["cloid"]
    return None


def sahiplen(book, be, oo, cfg, whale_pos=None, st=None):
    """Borsada olup defterde olmayan pozisyonlar (panelden açılan) → 'senin işlemin' olarak deftere al.
    Defterdeki pozisyon borsada küçüldüyse (panelden kısmen kapatıldı) → gerçek dolumlarla işle."""
    try:
        aps = be._st(fresh=True).get("assetPositions", [])
    except Exception:
        return
    for ap in aps:
        p = ap["position"]
        c, szi = p["coin"], float(p["szi"])
        if not szi:
            continue
        pos = book["positions"].get(c)
        if pos:
            ex = abs(szi)
            if 0 < ex < pos["sz"] * 0.98:
                kp = be.kapanis(c, pos.get("son_dolum", pos["t"]) + 1)
                pnl = kp[2] if kp else (float(p.get("entryPx") or pos["entry"]) - pos["entry"]) * 0
                pos["exits"].append({"t": now_ms(), "px": kp[0] if kp else None, "sz": round(pos["sz"] - ex, 8),
                                     "pnl": round(pnl, 4), "reason": "borsada kısmen kapatıldı"})
                pos["realized"] = pos.get("realized", 0) + pnl
                if kp:
                    pos["son_dolum"] = kp[3]
                pos["sz"] = ex
                pos["margin"] = round(float(p.get("marginUsed") or pos["margin"]), 2)
                log(book, f"{c} borsada kısmen kapatıldı ({pnl:+.2f}$), kalan {ex}")
            continue
        if c not in be.meta:
            continue
        side = "LONG" if szi > 0 else "SHORT"
        s = sgn(side)
        ent = float(p["entryPx"])
        lev = int((p.get("leverage") or {}).get("value") or 1)
        sl = [o for o in oo if o["coin"] == c and o.get("isTrigger") and o.get("reduceOnly") and "stop" in (o.get("orderType") or "").lower()]
        if sl:
            stop, sl_oid = float(sl[0]["triggerPx"]), sl[0]["oid"]
        else:
            stop, sl_oid = ent * (1 - s * 0.85 / max(1, lev)), None     # stop yoksa tasfiyeden hemen önce koruma stopu
        sz = abs(szi)
        kim_ = _acilis_kimligi(be, c)
        takip_, cohort_ = bool(kim_ and kim_[6:8] == "01"), []
        if takip_ and whale_pos is not None:                          # "balinayla birlikte çık": şu an aynı yönde olan güvenilir balinalar
            seed = (st or {}).get("_vip_seed", {})
            for a, ps in whale_pos.items():
                if any(q["coin"] == c and q["side"] == side and not q.get("hedge") for q in ps) \
                        and not vip_status(book, a, cfg, seed, sinif(c))[2]:
                    cohort_.append(a)
            takip_ = bool(cohort_)
        book["positions"][c] = {
            "coin": c, "side": side, "entry": ent, "sz": sz, "sz0": sz, "lev": lev,
            "margin": round(float(p.get("marginUsed") or sz * ent / max(1, lev)), 2), "d": abs(ent - stop) / ent, "stop": stop,
            "sl_oid": sl_oid, "t": now_ms(), "best": ent, "tp_done": 0, "realized": 0.0, "exits": [], "score": None,
            "cohort": cohort_, "cohort_peak": cohort_usd(c, side, cohort_, whale_pos or {}) if cohort_ else 0,
            "follow_only": True, "takip": takip_, "giris_ucret": round(sz * ent * FEE, 4),
            "mode": "elle", "kaynak": "panel", "trigger": {"mode": "elle", "kaynak": "panel"}}
        log(book, f"[elle] {c} {side} AÇILDI {lev}x · {book['positions'][c]['margin']}$ · giriş {ent:.6g} · stop {stop:.6g} · "
                  f"anında açıldı{f' · {len(cohort_)} balinayla birlikte çıkacak' if takip_ else ''}{'' if sl else ' (stop yoktu, tasfiyeden önce koruma stopu konacak)'}")


def elle_limit(book, cfg):
    """Senin işlem yerin: kendi elle_max yerin + botun boş duran yerleri (bota her zaman bot_yedek yer kalır)."""
    return cfg.get("elle_max", 5)


def bot_yedek_para(book, cfg, eq):
    """Botun yedekteki yerleri için ayrılan marjin (normal büyüklükte işlem başına)."""
    return cfg.get("bot_yedek", 2) * eq * cfg["marjin_yuzde"] / 100 * cfg.get("vip_boyut", 1)


# ---------------- TEKNİK ANALİZ (1 saatlik mumlar; testtekiyle aynı hesap) ----------------
_TA = {}


def _ema_list(xs, n):
    k, out, e = 2 / (n + 1), [], None
    for x in xs:
        e = x if e is None else e + k * (x - e)
        out.append(e)
    return out


def ta_bilgi(coin):
    """MACD(4s), trend (50/200 1s ortalama), 24s hareket. 10 dk önbellek. Hata olursa None."""
    c = _TA.get(coin)
    if c and time.time() - c["t"] < 600:
        return c
    try:
        now = now_ms()
        cs = G.post_info({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1h",
                                                              "startTime": now - 34 * 24 * 3600_000, "endTime": now}})
        kap = [x for x in cs if int(x["t"]) + 3600_000 <= now]
        cl = [float(x["c"]) for x in kap]
        hh = [float(x["h"]) for x in kap]
        ll = [float(x["l"]) for x in kap]
        if len(cl) < 250:
            _TA[coin] = {"t": time.time(), "yok": True}
            return _TA[coin]
        i = len(cl) - 1
        h4 = [cl[k] for k in range(len(cl)) if (i - k) % 4 == 0]
        m12, m26 = _ema_list(h4, 12), _ema_list(h4, 26)
        mac = [a - b for a, b in zip(m12, m26)]
        sg = _ema_list(mac, 9)
        e50, e200 = _ema_list(cl, 50)[i], _ema_list(cl, 200)[i]
        # kırılım: son kapanış 20 günlük zirveye/dibe %0.5 yakın ya da ötesinde
        zirve, dip = max(hh[max(0, i - 480):i]), min(ll[max(0, i - 480):i])
        # oynaklık: 14 saatlik ATR / fiyat
        a_ = None
        for k in range(max(1, i - 200), i + 1):
            tr = max(hh[k] - ll[k], abs(hh[k] - cl[k - 1]), abs(ll[k] - cl[k - 1]))
            a_ = tr if a_ is None else (a_ * 13 + tr) / 14
        # 4 saatlik ADX(14)
        g = len(cl) // 4
        H4 = [max(hh[4 * k:4 * k + 4]) for k in range(g)]
        L4 = [min(ll[4 * k:4 * k + 4]) for k in range(g)]
        C4 = [cl[4 * k + 3] for k in range(g)]
        sp = sm = st_ = dx_ = None
        for k in range(1, g):
            up, dn = H4[k] - H4[k - 1], L4[k - 1] - L4[k]
            pdm, mdm = (up if up > dn and up > 0 else 0), (dn if dn > up and dn > 0 else 0)
            t4 = max(H4[k] - L4[k], abs(H4[k] - C4[k - 1]), abs(L4[k] - C4[k - 1]))
            sp = pdm if sp is None else sp - sp / 14 + pdm
            sm = mdm if sm is None else sm - sm / 14 + mdm
            st_ = t4 if st_ is None else st_ - st_ / 14 + t4
            if st_:
                pdi, mdi = 100 * sp / st_, 100 * sm / st_
                dx = 100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0
                dx_ = dx if dx_ is None else (dx_ * 13 + dx) / 14
        _TA[coin] = {"t": time.time(), "macd": 1 if mac[-1] - sg[-1] > 0 else -1, "trend": 1 if e50 > e200 else -1,
                     "mom": 1 if cl[i] / cl[i - 24] > 1 else -1, "m24": cl[i] / cl[i - 24] - 1,
                     "kir_l": cl[i] >= zirve * 0.995, "kir_s": cl[i] <= dip * 1.005, "atr": a_ / cl[i], "adx": dx_}
    except Exception as e:
        print("ta hatası", coin, e)
        _TA[coin] = {"t": time.time() - 540, "yok": True}            # 1 dk sonra tekrar dene
    return _TA[coin]


def ta_uyum(coin, side):
    x = ta_bilgi(coin)
    if not x or x.get("yok"):
        return None
    s = sgn(side)
    return int(x["macd"] == s) + int(x["trend"] == s) + int(x["mom"] == s)


TA_KAT = {0: 0.6, 1: 0.85, 2: 1.15, 3: 1.4}


def run_book(name, book, be, coins, mids, whale_pos, cfg, st, t0):
    book["_name"] = name
    eq = be.equity()
    if name == "gercek":
        base = min(eq, float(cfg["sermaye"]))
    else:
        base = eq
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if book["day"]["date"] != today:
        book["day"] = {"date": today, "start": eq}
    book["peak"] = max(book.get("peak", eq), eq)
    kim_doldur(book)
    fren_kontrol(book, cfg)

    # elle kapatma istekleri (sitedeki buton → GitHub isteği → bot_komut.json)
    done = st.setdefault("komut_done", [])
    for k in load_json(KOMUT_FILE, {}).get("kapat", []):
        if k.get("id") in done or (k.get("defter") or "gercek") != name:
            continue
        done.append(k.get("id")); del done[:-200]
        hedef = [c for c in list(book["positions"]) if k.get("coin") in ("hepsi", c)]
        for coin in hedef:
            try:
                book["positions"][coin]["elle"] = True
                close_part(book, be, coin, 1.0, mids.get(coin, book["positions"][coin]["entry"]), "elle kapatıldı")
            except Exception as e:
                log(book, f"{coin} elle kapatılamadı: {e}")
        st.setdefault("komut_log", []).insert(0, {"t": t0, "id": k.get("id"), "coin": k.get("coin"), "kapanan": hedef})
        del st["komut_log"][20:]
        if not hedef:
            log(book, f"elle kapatma isteği: {k.get('coin')} için açık işlem yok")

    # acil kapatma
    if name == "gercek" and cfg["mod"] == "hepsini_kapat":
        for coin in list(book["positions"]):
            close_part(book, be, coin, 1.0, mids.get(coin, book["positions"][coin]["entry"]), "ACİL KAPAT")
        book["equity"] = be.equity() if name == "gercek" else eq
        return

    manage(book, be, coins, mids, whale_pos, cfg)

    # toplam düşüş koruması
    eq = be.equity()
    if not book["halted"] and eq < book["peak"] * (1 - cfg["toplam_max_dusus_yuzde"] / 100):
        for coin in list(book["positions"]):
            close_part(book, be, coin, 1.0, mids.get(coin, book["positions"][coin]["entry"]), "zirveden düşüş koruması")
        book["halted"], book["halt_reason"] = True, f"Bakiye zirveden %{cfg['toplam_max_dusus_yuzde']} düştü"
        book["halt_cfg"] = st["cfg_hash"]
        log(book, "!!! " + book["halt_reason"] + " → bot durdu. bot_ayar.json'ı değiştirince yeniden başlar.")
    if book["halted"] and book.get("halt_cfg") != st["cfg_hash"]:
        book["halted"], book["halt_reason"] = False, ""
        book["peak"] = eq
        log(book, "Ayarlar değişti, bot yeniden başladı")
    day_loss = (book["day"]["start"] - eq) / book["day"]["start"] * 100 if book["day"]["start"] else 0
    day_block = day_loss >= cfg["gunluk_max_kayip_yuzde"]

    # stop emirleri borsada duruyor mu (gerçek hesap güvenlik kontrolü)
    if name == "gercek":
        oo = be.acik_emirler()
        if oo is not None:
            sahiplen(book, be, oo, cfg, whale_pos, st)
            oids = {o["oid"] for o in oo}
            for coin, pos in book["positions"].items():
                if pos.get("sl_oid") not in oids:
                    sl = [o for o in oo if o["coin"] == coin and o.get("isTrigger") and o.get("reduceOnly")
                          and "stop" in (o.get("orderType") or "").lower()]
                    if sl:                                            # stop borsada (panelden) değiştirilmiş: onu kullan
                        pos["sl_oid"], pos["stop"] = sl[0]["oid"], float(sl[0]["triggerPx"])
                        log(book, f"{coin} stopu borsada değiştirilmiş, yeni stop {pos['stop']:.6g}")
                        continue
                    try:
                        pos["sl_oid"] = be.set_stop(coin, pos, pos["stop"])
                        log(book, f"{coin} stop emri yeniden kondu")
                    except Exception as e:
                        log(book, f"{coin} stop emri konamadı: {e}")

    # elle işlem açma istekleri (sitedeki form → GitHub isteği → bot_komut.json)
    manual = []
    for k in load_json(KOMUT_FILE, {}).get("ac", []):
        if k.get("id") in done or (k.get("defter") or "gercek") != name:
            continue
        done.append(k.get("id")); del done[:-200]
        coin, side = k.get("coin"), str(k.get("side") or "").upper()
        try:
            mg_ = float(k.get("marjin") or 0); lv_ = int(k.get("lev") or cfg["vip_kaldirac"])
        except Exception:
            mg_, lv_ = 0, 0
        why = None
        if side not in ("LONG", "SHORT"):
            why = "yön LONG ya da SHORT olmalı"
        elif coin not in mids:
            why = f"{coin} Hyperliquid'de bulunamadı"
        elif coin in book["positions"]:
            why = "bu coinde zaten botun açık işlemi var"
        elif book["halted"]:
            why = "bot durmuş durumda (zirveden düşüş koruması)"
        elif sum(1 for p_ in book["positions"].values() if p_.get("mode") == "elle") + len(manual) >= elle_limit(book, cfg):
            why = f"senin {elle_limit(book, cfg)} işlem yerin dolu"
        elif sum(p_.get("margin") or 0 for p_ in book["positions"].values()) + sum(m[3].get("_mg", 0) for m in manual) + mg_ \
                + bot_yedek_para(book, cfg, base) > base * 0.95:
            why = (f"bakiye yetmiyor: açık işlemlerin marjini + bu işlem + botun {cfg.get('bot_yedek', 2)} işlemi için ayrılan "
                   f"~{bot_yedek_para(book, cfg, base):.0f}$ bakiyeyi aşıyor")
        elif not (5 <= mg_ <= 0.5 * base):
            why = f"tutar 5$ ile bakiyenin yarısı ({0.5 * base:.0f}$) arasında olmalı"
        elif not (1 <= lv_ <= 10):
            why = "kaldıraç 1x ile 10x arasında olmalı"
        st.setdefault("komut_log", []).insert(0, {"t": t0, "id": k.get("id"), "coin": coin, "ac": side, "red": why})
        del st["komut_log"][20:]
        if why:
            log(book, f"elle açma isteği reddedildi ({coin} {side}): {why}")
            continue
        addrs = []
        if k.get("takip"):                                       # balinayla birlikte çık: şu an bu işlemde olan balinalar
            seed = st.get("_vip_seed", {})
            for a, ps in whale_pos.items():
                if any(p_["coin"] == coin and p_["side"] == side and not p_.get("hedge") for p_ in ps) \
                        and not vip_status(book, a, cfg, seed, sinif(coin))[2]:
                    addrs.append(a)
            if not addrs:
                log(book, f"elle açma ({coin} {side}): şu an bu işlemde güvenilir balina yok, balina takibi olmadan açılıyor")
        manual.append((1000, coin, coins.get(coin) or {"coin": coin},
                       {"side": side, "whales": len(addrs), "against": None, "addrs": addrs, "usd": 0, "avg_px": None,
                        "takip": bool(addrs), "_mg": mg_,
                        "mode": "elle", "follow_only": True, "marjin_usd": mg_, "lev": lv_,
                        "key": f"elle|{k.get('id')}", "first": t0}, mids[coin]))

    # yeni işlemler
    entries = find_entries(book, coins, mids, cfg, st, t0) if not book["halted"] and not day_block else []
    if True:
        for score, coin, c, fr, px in manual + entries:
            elle = fr.get("mode") == "elle"
            n_bot = sum(1 for p_ in book["positions"].values() if p_.get("mode") != "elle")
            if not elle and n_bot >= cfg["max_pozisyon"]:
                continue
            if elle and sum(1 for p_ in book["positions"].values() if p_.get("mode") == "elle") >= elle_limit(book, cfg):
                log(book, f"elle açma: {coin} için senin işlem yerin dolu")
                continue
            if name == "gercek" and coin not in book["positions"] and be.exchange_size(coin) > 0:
                skip(st, coin, "bu coinde borsada senin elle açtığın bir pozisyon var, bot karışmıyor")
                if elle:
                    log(book, f"elle açma: {coin} borsada zaten açık pozisyon var")
                continue
            same = sum(1 for p_ in book["positions"].values() if p_["side"] == fr["side"] and p_.get("mode") != "elle")
            if same >= cfg["max_ayni_yon"] and not elle:
                skip(st, coin, f"aynı yönde zaten {same} işlem var")
                continue
            is_vip = fr.get("follow_only") or fr.get("mode") == "vip"
            if not is_vip:
                ck = st.setdefault("mcheck", {}).get(coin + fr["side"])
                if ck is None or t0 - ck[0] > 4 * 60_000:
                    ck = [t0, market_checks(coin, fr["side"], px, score, cfg, st)]
                    st["mcheck"][coin + fr["side"]] = ck
                if not ck[1]:
                    continue
            mx = be.max_lev(coin, c)
            if mx <= 0:
                continue
            if fr.get("lev"):
                lev = int(max(1, min(fr["lev"], mx)))
            elif is_vip:
                lev = int(max(1, min(cfg["fren_kaldirac"] if book.get("fren") else cfg["vip_kaldirac"], mx)))
            else:
                span = max(1, 90 - cfg["min_skor"])
                lev = cfg["min_kaldirac"] + (cfg["max_kaldirac"] - cfg["min_kaldirac"]) * min(1, max(0, (score - cfg["min_skor"]) / span))
                lev = int(max(1, min(round(lev), mx, cfg["max_kaldirac"])))
            ta_kat, uy = 1.0, None
            if cfg.get("ta_mod", "yok") != "yok" and not elle and fr.get("follow_only"):
                uy = ta_uyum(coin, fr["side"])
                if uy is not None:
                    if uy < cfg.get("ta_min_uyum", 0):
                        log(book, f"{coin} {fr['side']}: teknik analiz uyumu {uy}/3, en az {cfg.get('ta_min_uyum', 0)} gerekiyor → girilmedi")
                        book.setdefault("used", {})[fr.get("key", coin + fr["side"])] = fr.get("first", t0)
                        continue
                    if cfg["ta_mod"] == "puan":
                        ta_kat = (cfg.get("ta_katlar") or [TA_KAT[k] for k in range(4)])[uy]
                    elif cfg["ta_mod"] == "macd":
                        ta_kat = 1.3 if ta_bilgi(coin)["macd"] == sgn(fr["side"]) else 0.7
                    tb = ta_bilgi(coin) or {}
                    ek_ = []
                    if cfg.get("ta_kirilim_kat") and tb.get("kir_l" if fr["side"] == "LONG" else "kir_s"):
                        ta_kat *= cfg["ta_kirilim_kat"]; ek_.append(f"kırılım x{cfg['ta_kirilim_kat']}")
                    if cfg.get("ta_adx_kat") and (tb.get("adx") or 0) > cfg.get("ta_adx_esik", 25):
                        ta_kat *= cfg["ta_adx_kat"]; ek_.append(f"güçlü trend (ADX {tb['adx']:.0f}) x{cfg['ta_adx_kat']}")
                    if cfg.get("ta_oynaklik_hedef") and tb.get("atr"):
                        ok_ = max(0.5, min(1.5, cfg["ta_oynaklik_hedef"] / tb["atr"]))
                        ta_kat *= ok_; ek_.append(f"oynaklık x{ok_:.2f}")
                    fr["ta_ek"] = ek_
            fr["ta_uyum"], fr["ta_kat"] = uy, ta_kat
            margin = fr["marjin_usd"] if fr.get("marjin_usd") else base * cfg["marjin_yuzde"] / 100 * fr.get("boyut", 1.0) * ta_kat
            kullanilan = sum(p_.get("margin") or 0 for p_ in book["positions"].values())
            if not elle and kullanilan + margin > base * 0.97:
                bos_ = base * 0.97 - kullanilan
                if bos_ * lev < MIN_NOTIONAL * 1.2:
                    log(book, f"{coin}: bakiye dolu (açık işlemlerin marjini {kullanilan:.0f}$), atlandı")
                    continue
                log(book, f"{coin}: bakiye yetmediği için marjin {margin:.1f}$ → {bos_:.1f}$ küçültüldü")
                margin = bos_
            usd = margin * lev
            if usd < MIN_NOTIONAL:
                log(book, f"{coin}: emir çok küçük ({usd:.1f}$), atlandı")
                continue
            d = (cfg["islem_max_kayip_yuzde"] / 100) * fr.get("inanc", 1.0) * ta_kat * base / usd   # stop mesafesi (fiyat oranı)
            d = max(0.012, min(d, 0.75 / lev))                          # likidasyondan önce dursun
            try:
                fill, sz = be.open(coin, fr["side"], usd, lev, px)
            except Exception as e:
                log(book, f"{coin} {fr['side']} açılamadı: {e}")
                continue
            if name == "gercek":
                ent = be.entry_of(coin)
                fill = ent or fill
                sz = be.exchange_size(coin) or sz
            s = sgn(fr["side"])
            pos = {"coin": coin, "side": fr["side"], "entry": fill, "sz": sz, "sz0": sz, "lev": lev,
                   "margin": round(sz * fill / lev, 2), "d": d, "stop": fill * (1 - d * s), "t": now_ms(),
                   "best": fill, "tp_done": 0, "realized": 0.0, "exits": [], "score": score,
                   "cohort": fr.get("addrs", []),
                   "cohort_peak": cohort_usd(coin, fr["side"], fr.get("addrs", []), whale_pos),
                   "follow_only": bool(fr.get("follow_only")), "takip": bool(fr.get("takip")),
                   "giris_ucret": round(sz * fill * FEE, 4) if name == "gercek" else 0,
                   "mode": fr.get("mode"), "trigger": {
                       "mode": fr.get("mode"), "against": fr.get("against"),
                       "whales": fr["whales"], "usd": fr["usd"], "avg_px": fr["avg_px"],
                       "gecikme_dk": round((now_ms() - fr["last_t"]) / 60_000, 1) if fr.get("last_t") else None,
                       "ilk_balina_dk": round((now_ms() - fr["first_t"]) / 60_000, 1) if fr.get("first_t") else None,
                       "sapma_yuzde": round((fill / fr["avg_px"] - 1) * 100 * s, 2) if fr.get("avg_px") else None,
                       "evre": (c.get("evre") or {}).get("phase"), "guven": fr.get("guven"),
                       "guven_parts": fr.get("guven_parts"), "coin_sira": fr.get("crank"),
                       "inanc": fr.get("inanc"), "inanc_oran": fr.get("inanc_oran"), "addrs": fr.get("addrs"),
                       "ta_uyum": fr.get("ta_uyum"), "ta_kat": fr.get("ta_kat"), "ta_ek": fr.get("ta_ek"),
                       "defter": st.get("book_imb", {}).get(coin)}}
            book["positions"][coin] = pos
            book.setdefault("used", {})[fr.get("key", coin + fr["side"])] = fr.get("first", st["seen"].get(coin + fr["side"]))
            if is_vip:
                for k_ in [k_ for k_, v_ in book["used"].items() if ("|vip|" in k_ or "|kopya|" in k_) and t0 - (v_ or 0) > 2 * 86400_000]:
                    del book["used"][k_]
            if name == "gercek":                                        # stop likidasyondan önce mi
                liq = be.liq_of(coin)
                if liq and ((s > 0 and pos["stop"] <= liq * 1.005) or (s < 0 and pos["stop"] >= liq * 0.995)):
                    pos["stop"] = fill - (fill - liq) * 0.7
                    log(book, f"{coin} stop likidasyona çok yakındı, {pos['stop']:.6g}'e çekildi (likidasyon {liq:.6g})")
                pos["liq"] = liq
            try:
                pos["sl_oid"] = be.set_stop(coin, pos, pos["stop"])
            except Exception as e:
                log(book, f"!!! {coin} stop emri konamadı: {e} → güvenlik için kapatılıyor")
                close_part(book, be, coin, 1.0, px, "stop konamadı")
                continue
            log(book, f"[{fr.get('mode')}] {coin} {fr['side']} AÇILDI {lev}x · {sz*fill:.0f}$ · giriş {fill:.6g} · "
                      f"stop {pos['stop']:.6g} (%{d*100:.1f}) · "
                      + (("ELLE AÇILDI (senin isteğin)" + (f" · {len(fr['addrs'])} balinayla birlikte çıkacak" if fr.get("takip") else ""))
                         if fr.get("mode") == "elle" else
                         f"{fr['whales']} balina {usd_s(fr['usd'])} · {('hisse #' + str(fr.get('srank'))) if fr.get('srank') else ('coin #' + str(fr.get('crank')))} · güven {fr.get('guven')}" if is_vip else
                         f"{fr['whales']} balina {fr['usd']/1e6:.1f}M$ · skor {score}"))
    book["equity"] = be.equity()
    book["day_blocked"] = day_block


# ---------------- TELEGRAM BİLDİRİMLERİ ----------------
# GitHub Secrets'a TG_TOKEN (BotFather'ın verdiği anahtar) eklenince çalışır. Sohbet kimliği, botuna ilk
# mesajı attığında otomatik bulunur. Anahtar yoksa hiçbir şey yapmaz.
def _tg_api(method, payload):
    import urllib.request
    tok = os.environ.get("TG_TOKEN", "").strip()
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/{method}", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read())


def tg_chat(st):
    if os.environ.get("TG_CHAT", "").strip():
        return os.environ["TG_CHAT"].strip()
    if st.get("tg_chat"):
        return st["tg_chat"]
    if time.time() - st.get("tg_ara", 0) < 60:
        return None
    st["tg_ara"] = time.time()
    try:
        for u in _tg_api("getUpdates", {"limit": 20}).get("result", []):
            ch = (u.get("message") or {}).get("chat") or {}
            if ch.get("type") == "private":
                st["tg_chat"] = str(ch["id"])
                _tg_api("sendMessage", {"chat_id": st["tg_chat"], "text":
                        "🐋 ORKA · by OFK bağlandı. İşlem açınca, kapatınca ve güçlü bir öneri çıkınca buraya yazacağım."})
                return st["tg_chat"]
    except Exception as e:
        print("telegram: sohbet bulunamadı", e)
    return None


def tg_send(st, text):
    if not os.environ.get("TG_TOKEN", "").strip():
        return
    q = st.setdefault("tg_kuyruk", [])
    rb = st.get("books", {}).get("gercek") or {}
    eq = rb.get("equity")
    if eq:
        bas = rb.get("start") or eq
        fark = eq - bas
        text += f"\n\n💰 Bakiye: {eq:.2f}$ (başlangıçtan beri {'kâr' if fark >= 0 else 'zarar'} {abs(fark):.2f}$)"
    q.append(text)
    del q[:-20]
    ch = tg_chat(st)
    if not ch:
        return
    while q:
        try:
            _tg_api("sendMessage", {"chat_id": ch, "text": q[0], "disable_web_page_preview": True})
            q.pop(0)
        except Exception as e:
            print("telegram gönderilemedi", e)
            break


def _px_s(x):
    return f"{x:,.2f}" if x >= 100 else f"{x:.4g}"


def tg_islemler(st, book):
    """Gerçek defterdeki açılış/kapanış/durma değişikliklerini Telegram'a yaz."""
    if not os.environ.get("TG_TOKEN", "").strip():
        return
    seen = st.setdefault("tg_seen", None)
    cur_pos = {f"{c}|{p['t']}": p for c, p in book.get("positions", {}).items()}
    last_close = max([h.get("t_close", 0) for h in book.get("history", [])] or [0])
    if seen is None:                                       # ilk çalışma: eskileri bildirme
        st["tg_seen"] = {"pos": list(cur_pos), "close": last_close, "halt": book.get("halted"), "day": book.get("day_blocked")}
        return
    for k, p in cur_pos.items():
        if k in seen["pos"]:
            continue
        lev, m = p.get("lev"), p.get("margin") or 0
        tr = p.get("trigger") or {}
        if p.get("kaynak") == "panel":
            neden = "sitede anında açtın" + (" · balinayla birlikte çıkacak" if p.get("takip") else "")
        elif p.get("mode") == "elle":
            neden = "senin isteğin"
        elif isinstance(tr, dict) and tr.get("usd"):
            wn = tr.get("whales"); wn = len(wn) if isinstance(wn, list) else wn
            neden = f"{wn} balina {usd_s(tr['usd'])} açtı" + (f" · inanç x{tr['inanc']}" if tr.get("inanc") else "") \
                + (f" · teknik analiz {tr['ta_uyum']}/3" if tr.get("ta_uyum") is not None else "") \
                + (" · " + ", ".join(tr["ta_ek"]) if tr.get("ta_ek") else "")
        else:
            neden = "balina kopyası"
        tg_send(st, f"🟢 İşlem açıldı: {nm_(p['coin'])} {p['side']} · {lev}x\n"
                    f"Marjin {m:.2f}$ (pozisyon ~{m*(lev or 1):.0f}$)\nGiriş {_px_s(p['entry'])} · stop {_px_s(p['stop'])}\n"
                    f"Neden: {neden}")
    for h in sorted([h for h in book.get("history", []) if h.get("t_close", 0) > seen["close"]], key=lambda x: x["t_close"]):
        kz = h.get("pnl", 0)
        tg_send(st, f"{'✅' if kz >= 0 else '🔻'} İşlem kapandı: {nm_(h['coin'])} {h['side']}\n"
                    f"{'Kâr' if kz >= 0 else 'Zarar'}: {abs(kz):.2f}$ ({'%'}{abs(h.get('pct', 0)):.0f})\nNeden: {h.get('reason')}")
    if book.get("halted") and not seen.get("halt"):
        tg_send(st, f"⛔ Bot durdu: {book.get('halt_reason')}")
    if book.get("day_blocked") and not seen.get("day"):
        tg_send(st, "⏸ Günlük kayıp sınırına gelindi, yarına kadar yeni işlem açılmayacak.")
    if book.get("fren") != seen.get("fren", book.get("fren")):
        fb = book.get("fren_bilgi") or {}
        tg_send(st, (f"🧯 Otomatik fren devrede: botun son {fb.get('n')} işlemi toplam {abs(fb.get('toplam', 0)):.2f}$ zararda. "
                     f"Yeni işlemler daha düşük kaldıraçla açılacak, işler düzelince kendiliğinden kalkar.") if book.get("fren") else
                    f"🟢 Fren kalktı: botun son {fb.get('n')} işlemi tekrar kârda, kaldıraç normale döndü.")
    for e in book.get("events", [])[:10]:
        if e["t"] > seen.get("ev", 0) and "girişe çekildi" in e["text"]:
            tg_send(st, f"🛡 {e['text']}")
    st["tg_seen"] = {"pos": list(cur_pos), "close": max(last_close, seen["close"]), "halt": book.get("halted"),
                     "day": book.get("day_blocked"), "fren": book.get("fren"), "ev": max([e["t"] for e in book.get("events", [])[:1]] or [seen.get("ev", 0)])}


def tg_ozet(st, book, cfg, mids):
    """Her akşam (İstanbul ozet_saat) günün özeti."""
    if not os.environ.get("TG_TOKEN", "").strip() or not book:
        return
    lt = time.gmtime(time.time() + 3 * 3600)                 # İstanbul = UTC+3
    gun = time.strftime("%Y-%m-%d", lt)
    eq = book.get("equity") or 0
    if "ozet_gun" not in st:                                 # ilk çalışma: bugünün başlangıcı olarak kaydet
        st["ozet_gun"] = gun if lt.tm_hour >= cfg.get("ozet_saat", 22) else ""
        st["ozet_bakiye"] = eq
        return
    if lt.tm_hour < cfg.get("ozet_saat", 22) or st["ozet_gun"] == gun:
        return
    gun_bas = int(time.time() * 1000) - 24 * 3600_000
    hs = [h for h in book.get("history", []) if h.get("t_close", 0) >= gun_bas]
    once = st.get("ozet_bakiye") or eq
    fark = eq - once
    sat = []
    for kim, ad in (("bot", "Bot"), ("sen", "Sen")):
        k = [h for h in hs if h.get("kim") == kim]
        if k:
            t = sum(h["pnl"] for h in k)
            sat.append(f"{ad}: {len(k)} işlem kapandı, {'kâr' if t >= 0 else 'zarar'} {abs(t):.2f}$ "
                       f"({sum(1 for h in k if h['pnl'] > 0)} kazanan)")
        else:
            sat.append(f"{ad}: bugün kapanan işlem yok")
    acik = []
    for c, p in book.get("positions", {}).items():
        px = mids.get(c) or p["entry"]
        u = p["sz"] * (px - p["entry"]) * sgn(p["side"])
        acik.append(f"  {'👤' if p.get('mode') == 'elle' else '🤖'} {nm_(c)} {p['side']}: {'kâr' if u >= 0 else 'zarar'} {abs(u):.2f}$")
    kr = karne(book)
    msg = (f"🌙 ORKA · günün özeti ({gun})\n\nBakiye: {eq:.2f}$ · son 24 saatte {'kâr' if fark >= 0 else 'zarar'} {abs(fark):.2f}$\n\n"
           + "\n".join(sat)
           + (f"\n\nAçık işlemler ({len(acik)}):\n" + "\n".join(acik) if acik else "\n\nAçık işlem yok.")
           + f"\n\nBaşından beri karne:\n🤖 Bot: {kr['bot']['n']} işlem, net {'+' if kr['bot']['net'] >= 0 else '−'}{abs(kr['bot']['net']):.2f}$"
           + f"\n👤 Sen: {kr['sen']['n']} işlem, net {'+' if kr['sen']['net'] >= 0 else '−'}{abs(kr['sen']['net']):.2f}$"
           + ("\n\n🧯 Otomatik fren devrede." if book.get("fren") else ""))
    st["ozet_gun"] = gun
    st["ozet_bakiye"] = eq
    ch = tg_chat(st)
    if ch:
        try:
            _tg_api("sendMessage", {"chat_id": ch, "text": msg})
        except Exception as e:
            print("özet gönderilemedi", e)


# ---------------- ASİSTAN: açık işlemlere yorum ----------------
DURUM_AD = {"guclu": "🟢 Balinalar seninle", "zayif": "🟡 Zayıf destek", "desteksiz": "⚪ Arkasında balina yok",
            "cikti": "🟠 Balinalar çıktı", "ters": "🔴 Balinalar ters yönde"}


def hafta_sonu():
    t = time.gmtime()
    return t.tm_wday in (5, 6) or (t.tm_wday == 4 and t.tm_hour >= 20) or (t.tm_wday == 0 and (t.tm_hour, t.tm_min) < (14, 30))


def asistan(st, book, data, vip, mids):
    """Her açık işlem için: balina desteği + kısa tavsiye. Kural tabanlı, anlık."""
    vm = {v["addr"]: v for v in vip or []}
    gordu = st.setdefault("destek_gordu", {})
    out = {}
    for c, p in book.get("positions", {}).items():
        cls = "hisse" if ":" in c else "kripto"
        key = f"{c}|{p['t']}"
        ay, te = [], []
        for w in data.get("whales", []):
            for q in w.get("pos", []):
                if q["coin"] != c or q.get("is_hedge"):
                    continue
                g = guven_py(vm[w["addr"]], cls)[0] if w["addr"] in vm else None
                (ay if q["side"] == p["side"] else te).append((q["usd"], g or 0))
        ay_usd, te_usd = sum(x[0] for x in ay), sum(x[0] for x in te)
        en_g = max([x[1] for x in ay] or [0])
        if ay:
            gordu[key] = True
        if te_usd >= 100_000 and te_usd > ay_usd:
            durum = "ters"
        elif not ay:
            durum = "cikti" if gordu.get(key) else "desteksiz"
        elif en_g >= 55 and ay_usd >= 100_000:
            durum = "guclu"
        else:
            durum = "zayif"
        px = mids.get(c) or p["entry"]
        s_ = sgn(p["side"])
        u = p["sz"] * (px - p["entry"]) * s_
        stop_uz = abs(px - p["stop"]) / px * 100 if px else 99
        risk = p["sz"] * abs(px - p["stop"])
        elle = p.get("mode") == "elle"
        kar = u > 0.05 * (p.get("margin") or 1)
        zarar = u < -0.05 * (p.get("margin") or 1)
        t = []
        if not elle:
            t.append("Bu botun işlemi: balinalar azaltınca azaltır, çıkınca çıkar. Bir şey yapmana gerek yok.")
            if durum in ("cikti", "ters"):
                t.append("Balinalar çıktığı için bot bu işlemi birazdan kapatır.")
        else:
            if durum == "guclu":
                t.append(f"{len(ay)} balina ({usd_s(ay_usd)}) aynı yönde, en güvenilirinin puanı {en_g}. Beklemek mantıklı görünüyor.")
                if not p.get("takip"):
                    t.append("“Balinayla birlikte çık” açık değil; balinalar çıkarsa sana Telegram'dan haber vereceğim.")
            elif durum == "zayif":
                t.append(f"Arkasında sadece {usd_s(ay_usd)}'lık, güven puanı {en_g} olan balina var. Destek zayıf.")
            elif durum == "ters":
                t.append(f"Takip ettiğimiz balinalardan {usd_s(te_usd)} ters yönde, seninle aynı yönde {usd_s(ay_usd)}.")
                t.append("Zarardasın, çıkmayı düşünebilirsin." if zarar else "Kârdayken kârı almayı düşünebilirsin." if kar else "Dikkatli ol.")
            else:
                if durum == "cikti":
                    t.append("Bu işlemde olan balinalar pozisyonlarını kapattı.")
                else:
                    t.append("Takip ettiğimiz hiçbir balina bu işlemde değil, tamamen senin tahminin.")
                if kar:
                    t.append(f"Şu an {u:.2f}$ kârdasın; arkasında kimse yokken kârı almayı düşünebilirsin.")
                elif zarar:
                    t.append(f"Şu an {abs(u):.2f}$ zarardasın. Stop yerinde; stop olursa yaklaşık {risk:.2f}$ daha kaybedersin.")
                else:
                    t.append(f"Başa baş. Stop olursa en fazla yaklaşık {risk:.2f}$ kaybedersin.")
        if stop_uz < 2.5:
            t.append(f"⚠️ Stopa çok yakın (%{stop_uz:.1f}).")
        if cls == "hisse" and hafta_sonu():
            t.append("Hafta sonu hisse piyasası kapalı; pazartesi açılışta fiyat sert sıçrayabilir.")
        out[c] = {"durum": durum, "ad": DURUM_AD[durum], "ayni_usd": round(ay_usd), "ayni_n": len(ay),
                  "en_guven": en_g, "ters_usd": round(te_usd), "stop_uz": round(stop_uz, 1), "risk": round(risk, 2),
                  "tavsiye": " ".join(t)}
    for k in [k for k in gordu if k.split("|")[0] not in book.get("positions", {})]:
        del gordu[k]
    return out


def tg_asistan(st, book, ast):
    """Elle işlemlerin desteği bozulunca ya da stopa çok yaklaşınca haber ver."""
    if not os.environ.get("TG_TOKEN", "").strip():
        return
    son = st.setdefault("destek_son", {})
    for c, a in ast.items():
        p = book["positions"].get(c)
        if not p or p.get("mode") != "elle":
            continue
        key = f"{c}|{p['t']}"
        eski = son.get(key)
        if eski is not None and eski != a["durum"] and a["durum"] in ("cikti", "ters", "guclu"):
            tg_send(st, f"🧠 {nm_(c)} {p['side']}: {a['ad']}\n{a['tavsiye']}")
        if a["stop_uz"] < 2.5 and not son.get(key + "|stop"):
            son[key + "|stop"] = True
            tg_send(st, f"⚠️ {nm_(c)} {p['side']} stopa çok yakın (%{a['stop_uz']}). Stop olursa yaklaşık {a['risk']:.2f}$ kayıp.")
        son[key] = a["durum"]
    for k in [k for k in son if k.split("|")[0] not in book.get("positions", {})]:
        del son[k]


def guven_py(v, cls):
    k = v.get(cls) or {}
    if k.get("engelli"):
        return None, k
    pu = min(1, max(0, ((v.get("puan") or 50) - 45) / 45))
    kq = min(1, max(0, .5 + k["ret"] / 2)) * math.sqrt(min(1, k["n"] / 5)) if k.get("n") else .3
    return round(100 * (.35 * pu + .65 * kq)), k


def oneriler_py(vip, data, mids, cls):
    """Sitedeki 'Önerilen işlemler' ile aynı hesap."""
    rk = (data.get("stock_rank") if cls == "hisse" else data.get("coin_rank")) or {}
    W = {w["addr"]: w for w in data.get("whales", [])}
    top = []
    for v in vip:
        g, k = guven_py(v, cls)
        if g is not None and k.get("n") and k.get("ret", 0) >= 0:
            top.append((g, v))
    top = sorted(top, key=lambda x: -x[0])[:10]
    grp = {}
    for g, v in top:
        w = W.get(v["addr"])
        for p in (w or {}).get("pos", []):
            if ((":" in p["coin"]) != (cls == "hisse")) or p.get("is_hedge") or p["coin"] not in rk:
                continue
            o = grp.setdefault((p["coin"], p["side"]), {"coin": p["coin"], "side": p["side"], "who": [], "usd": 0})
            o["who"].append((g, p, w)); o["usd"] += p["usd"]
    out = []
    for o in grp.values():
        ent = sum(p["entry"] * p["usd"] for _, p, _ in o["who"]) / o["usd"]
        px = mids.get(o["coin"]) or ent
        kacti = (px / ent - 1) * 100 * (1 if o["side"] == "LONG" else -1)
        mine = {w["addr"] for _, _, w in o["who"]}
        ters = sum(p["usd"] for w in data.get("whales", []) if w["addr"] not in mine for p in w.get("pos", [])
                   if p["coin"] == o["coin"] and p["side"] != o["side"] and not p.get("is_hedge"))
        best = max(g for g, _, _ in o["who"])
        inanc = max((p["usd"] / w["av"]) if w.get("av") else 0 for _, p, w in o["who"])
        sc = best + min(15, (len(o["who"]) - 1) * 8) + (6 if inanc >= .2 else -8 if inanc < .05 else 0) \
            - max(0, kacti - 1) * 4 - (15 if ters > o["usd"] else 6 if ters > o["usd"] * .5 else 0)
        o.update(sc=round(max(0, min(100, sc))), px=px, ent=ent, kacti=kacti, ters=ters, ok=kacti <= 3 and ters <= o["usd"])
        out.append(o)
    out.sort(key=lambda o: (-o["ok"], -o["sc"]))
    gor = set()
    return [o for o in out if not (o["coin"] in gor or gor.add(o["coin"]))]           # her coinde sadece en güçlü taraf


def tg_oneriler(st, vip, data, mids, cfg):
    if not os.environ.get("TG_TOKEN", "").strip() or not vip:
        return
    esik = cfg.get("tg_oneri_puan", 75)
    sent = {k: t for k, t in st.get("tg_oneri", {}).items() if time.time() - t < 12 * 3600}
    ilk = "tg_oneri" not in st
    for cls in ("kripto", "hisse"):
        for o in oneriler_py(vip, data, mids, cls):
            if not o["ok"] or o["sc"] < esik:
                continue
            key = f"{o['coin']}|{o['side']}"
            if key in sent:
                continue
            sent[key] = time.time()
            if ilk:
                continue                                  # ilk çalışmada mevcutları sessizce kaydet
            tg_send(st, f"⭐ Güçlü öneri (puan {o['sc']}): {nm_(o['coin'])} {o['side']}\n"
                        f"{len(o['who'])} güvenilir balina · toplam {usd_s(o['usd'])}\n"
                        f"Balinaların girişi {_px_s(o['ent'])} · şimdi {_px_s(o['px'])}"
                        f"{' · tersinde ' + usd_s(o['ters']) if o['ters'] else ''}\n"
                        f"Bot bunu otomatik açmaz. Girmek istersen sitede Kripto/Hisseler sekmesinden “Aç”.")
    st["tg_oneri"] = sent


def eq_curve(book, eq):
    h = sorted([x for x in book.get("history", []) if x.get("t_close")], key=lambda x: x["t_close"])
    if not h or not book.get("start"):
        return []
    e = book["start"]
    pts = [[h[0].get("t_open") or h[0]["t_close"], round(e, 2)]]
    for x in h:
        e += x.get("pnl", 0)
        pts.append([x["t_close"], round(e, 2)])
    return pts


def summarize(book, mids):
    h = book["history"]
    wins = [x for x in h if x["pnl"] > 0]
    eq = book.get("equity", book["cash"])
    pos = []
    for c, p in book["positions"].items():
        px = mids.get(c, p["entry"])
        u = p["sz"] * (px - p["entry"]) * sgn(p["side"])
        pos.append({**{k: p.get(k) for k in ("coin", "side", "entry", "lev", "margin", "stop", "t", "tp_done",
                                             "score", "trigger", "cohort_ratio", "R", "realized", "exits",
                                             "fund_paid", "liq", "mode", "takip")},
                    "px": px, "usd": round(p["sz"] * px, 2), "upnl": round(u, 2), "left_pct": round(p["sz"] / p["sz0"] * 100),
                    "cohort_n": len(p.get("cohort", []))})
    return {"equity": round(eq, 2), "start": book["start"], "pnl": round(eq - book["start"], 2),
            "pnl_pct": round((eq / book["start"] - 1) * 100, 2) if book["start"] else 0,
            "peak": round(book.get("peak", eq), 2), "fees": round(book.get("fees", 0), 2),
            "karne": karne(book), "fren": bool(book.get("fren")), "fren_bilgi": book.get("fren_bilgi"),
            "trades": len(h), "win_rate": round(len(wins) / len(h) * 100) if h else None,
            "avg_pnl": round(sum(x["pnl"] for x in h) / len(h), 2) if h else None,
            "best": max((x["pnl"] for x in h), default=None), "worst": min((x["pnl"] for x in h), default=None),
            "halted": book["halted"], "halt_reason": book["halt_reason"], "day_blocked": book.get("day_blocked"),
            "positions": pos, "history": h[:60], "events": book["events"][:60], "eq_curve": eq_curve(book, eq)}


def main():
    t0 = now_ms()
    st = load_json(BOT_STATE, {})
    cfg = dict(DEFAULTS)
    cfg_err = None
    try:
        with open(CFG_FILE, encoding="utf-8") as f:
            raw = f.read()
        user_cfg = json.loads(raw)
        st["last_good_cfg"] = user_cfg
    except FileNotFoundError:
        user_cfg = st.get("last_good_cfg", {})
    except Exception as e:
        # bozuk ayar dosyası botu sessizce kapatmasın: son çalışan ayarlarla devam et
        user_cfg = st.get("last_good_cfg", {})
        cfg_err = (f"bot_ayar.json bozuk, son çalışan ayarlarla devam ediliyor. Hata: {e}. "
                   f"Sayılarda $ ya da % işareti, metinlerde tırnak eksikliği olmamalı.")
    cfg.update(user_cfg)
    data = load_json(DATA_FILE, None)
    st.setdefault("books", {})
    st.setdefault("seen", {})
    st["seen"] = {k: v for k, v in st["seen"].items() if t0 - v < 24 * 3600_000}
    st["skips"] = {k: v for k, v in st.get("skips", {}).items() if t0 - v["t"] < 3 * 3600_000}
    st["cfg_hash"] = hashlib.md5(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:10]
    errors = [cfg_err] if cfg_err else []
    if not data or not data.get("coins"):
        print("bot: veri yok, atlandı")
        return
    coins = {c["coin"]: c for c in data["coins"]}
    for key in list(st["seen"]):
        c = coins.get(key[:-4] if key.endswith("LONG") else key[:-5])
        side = "LONG" if key.endswith("LONG") else "SHORT"
        fr = (c or {}).get("fresh") or {}
        if not (fr.get("trigger") and fr.get("side") == side):
            del st["seen"][key]
    try:
        mids = {k: float(v) for k, v in G.post_info({"type": "allMids"}).items() if not k.startswith("@")}
        for dx in STOCK_DEXS:
            try:
                mids.update({k: float(v) for k, v in G.post_info({"type": "allMids", "dex": dx}).items()})
            except Exception as e:
                print("bot: hisse fiyatları alınamadı", e)
    except Exception as e:
        print("bot: fiyatlar alınamadı", e)
        return
    whale_pos = {}
    for w in data.get("whales", []):
        whale_pos[w["addr"]] = [{"coin": p["coin"], "side": p["side"], "usd": p["usd"], "hedge": bool(p.get("is_hedge"))}
                                for p in w["pos"]]
    # KOPYA: takip edilen bütün balinaların YENİ açtığı pozisyonlar (bir önceki tura göre)
    st["_vip_seed"] = load_json(VIP_SEED, {})
    rank = data.get("coin_rank") or {}
    srank = data.get("stock_rank") or {}
    vips = sorted(data.get("whales", []), key=lambda w: -(w.get("puan") or 0))
    st["_wmap"] = {w["addr"]: {"puan": w.get("puan"), "av": w.get("av")} for w in vips}
    prev = st.setdefault("vip_prev", {})
    keep_ms = max(3600_000, int(cfg.get("ust_pencere_saat", 2) * 3600_000) + 1800_000)
    st["vip_new"] = [e for e in st.get("vip_new", []) if t0 - e["t"] < keep_ms]
    cp = {}
    for w in vips:
        for p in w["pos"]:
            cp.setdefault(p["coin"], []).append((w["addr"], p["side"], p["usd"]))
    st["_coinpos"] = cp
    for rk, w in enumerate(vips, 1):
        a = w["addr"]
        first_look = a not in prev
        old = prev.get(a, {})
        seen_now = {}
        for p in w["pos"]:
            c_, s_ = p["coin"], p["side"]
            if first_look or old.get(c_) == s_:
                seen_now[c_] = s_                              # zaten biliyorduk (ya da ilk kez bakıyoruz)
                continue
            if "since" in p and (not p["since"] or t0 - p["since"] > cfg["vip_gecerlilik_dk"] * 60_000):
                seen_now[c_] = s_                              # eski pozisyon (yeni açılmamış): kopyalama
                continue
            cr = rank.get(c_)
            sr = srank.get(c_) if ":" in c_ else None
            thr = (cfg["hisse_min_usd"] if sr else
                   cfg["ust_min_usd"] if cr and cr <= cfg["ust_coin_sayisi"] else cfg["alt_min_usd"])
            if p["usd"] < thr:
                continue                                       # henüz küçük: büyüyünce yakalanır
            seen_now[c_] = s_
            if p.get("is_hedge") or (s_ == "SHORT" and (p.get("spot_hedge") or 0) >= 0.5 * p["usd"]):
                continue                                       # hedge: yön tahmini değil
            hizli = bool(p.get("since")) and t0 - p["since"] <= 10 * 60_000
            st["vip_new"].append({"t": t0, "addr": a, "rank": rk, "coin": c_, "side": s_, "crank": cr, "srank": sr, "hizli": hizli,
                                  "usd": round(p["usd"]), "entry": p.get("entry")})
            print(f"KOPYA: {a[:8]} yeni {c_} (#{cr or ('hisse '+str(sr))}) {s_} {p['usd']/1e3:.0f}k$")
        prev[a] = seen_now
    for a in [a for a in prev if a not in {w["addr"] for w in vips}]:
        del prev[a]
    # pozisyondaki ama listede olmayan balinaları da sor (sürü takibi kesilmesin)
    need = set()
    for b in st["books"].values():
        for p in b.get("positions", {}).values():
            need.update(a for a in p.get("cohort", []) if a not in whale_pos)
    for a in list(need)[:15]:
        try:
            aps_ = G.post_info({"type": "clearinghouseState", "user": a}).get("assetPositions", [])
            for dx in STOCK_DEXS:
                aps_ = aps_ + G.post_info({"type": "clearinghouseState", "user": a, "dex": dx}).get("assetPositions", [])
            whale_pos[a] = [{"coin": x["position"]["coin"],
                             "side": "LONG" if float(x["position"]["szi"]) > 0 else "SHORT",
                             "usd": abs(float(x["position"]["szi"])) * mids.get(x["position"]["coin"], 0)}
                            for x in aps_ if float(x["position"]["szi"] or 0)]
        except Exception:
            pass

    # sanal defter: mod "sanal" ise ya da ayarda açıksa
    sanal_on = cfg["mod"] == "sanal" or cfg.get("sanal_defter")
    if sanal_on:
        book = st["books"].setdefault("sanal", new_book(cfg))
        try:
            run_book("sanal", book, Paper(book, mids), coins, mids, whale_pos, cfg, st, t0)
        except Exception as e:
            traceback.print_exc(); errors.append(f"sanal: {e}")

    # gerçek defter
    real_status = "kapali"
    if cfg["mod"] in ("gercek", "hepsini_kapat") or st["books"].get("gercek", {}).get("positions"):
        if os.environ.get("HL_AGENT_KEY") and os.environ.get("HL_ADDRESS"):
            rb = st["books"].setdefault("gercek", new_book(cfg))
            try:
                be = Real(rb, mids)
                if rb.get("start_set") is None:
                    rb["start"] = min(be.equity(), float(cfg["sermaye"])) or float(cfg["sermaye"])
                    rb["peak"] = rb["start"]; rb["start_set"] = True
                if cfg["mod"] in ("gercek", "hepsini_kapat"):
                    run_book("gercek", rb, be, coins, mids, whale_pos, cfg, st, t0)
                else:                                                    # mod kapalı ama açık pozisyon var: sadece yönet
                    rb["_name"] = "gercek"
                    manage(rb, be, coins, mids, whale_pos, cfg)
                    rb["equity"] = be.equity()
                real_status = "aktif" if cfg["mod"] == "gercek" else cfg["mod"]
                if be.equity() < 1:
                    errors.append("Hyperliquid hesap bakiyesi 0 görünüyor. USDC yatırıldı mı?")
                pub_raw = getattr(be, "raw", None)
                if pub_raw:
                    st["real_raw"] = pub_raw
                st["real_mode"] = be.mode
            except Exception as e:
                traceback.print_exc(); errors.append(f"gerçek hesap: {e}"); real_status = "hata"
        else:
            real_status = "anahtar_yok"
            if cfg["mod"] == "gercek":
                errors.append("Gerçek mod açık ama GitHub'a HL_ADDRESS / HL_AGENT_KEY eklenmemiş.")
    elif os.environ.get("HL_AGENT_KEY") and os.environ.get("HL_ADDRESS"):
        # gerçek mod kapalı: sadece bağlantıyı ve bakiyeyi oku, işlem yok
        try:
            be = Real({"positions": {}}, mids)
            st["real_equity"] = round(be.equity(), 2)
            st["real_raw"], st["real_mode"] = getattr(be, "raw", None), be.mode
            real_status = "bagli_bekliyor"
        except Exception as e:
            traceback.print_exc(); errors.append(f"gerçek hesaba bağlanılamadı: {e}"); real_status = "hata"

    os.makedirs(os.path.dirname(BOT_STATE), exist_ok=True)
    with open(BOT_STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    pub = {"updated": t0, "mod": cfg["mod"], "real_status": real_status, "errors": errors,
           "real_account": {"mode": st.get("real_mode"), "raw": st.get("real_raw"), "equity": st.get("real_equity")},
           "cfg": {k: cfg[k] for k in DEFAULTS},
           "books": {n: summarize(b, mids) for n, b in st["books"].items() if n != "sanal" or sanal_on},
           "vip": [{"rank": rk, "addr": w["addr"], "puan": w.get("puan"), "name": w.get("name"),
                    **{cl: dict(zip(("n", "ret", "engelli"), vip_status(st["books"].get("gercek", {}), w["addr"], cfg,
                                                                        st.get("_vip_seed", {}), cl)),
                                canli=st["books"].get("gercek", {}).get("vip_karne", {}).get(f"{cl}:{w['addr']}"))
                       for cl in ("kripto", "hisse")}}
                   for rk, w in enumerate(vips, 1)] if cfg.get("kopya_modu") else [],
           "komut": {"bekleyen": [k for k in load_json(KOMUT_FILE, {}).get("kapat", []) if k.get("id") not in st.get("komut_done", [])],
                     "son": st.get("komut_log", [])[:10]},
           "vip_new": st.get("vip_new", [])[-20:],
           "skips": {k: v for k, v in st.get("skips", {}).items() if t0 - v.get("t", 0) < 6 * 3600_000},
           "watch": [{"coin": c["coin"], "fresh": c.get("fresh"), "score": c.get("score"), "evre": c.get("evre"),
                      "sig_side": c.get("sig_side"), "skip": st.get("skips", {}).get(c["coin"])}
                     for c in data["coins"] if c.get("fresh") or c.get("evre")]}
    try:
        gb = st["books"].get("gercek")
        if gb:
            ast = asistan(st, gb, data, pub["vip"], mids)
            for p_ in (pub.get("books", {}).get("gercek") or {}).get("positions", []):
                p_["asistan"] = ast.get(p_["coin"])
            tg_asistan(st, gb, ast)
    except Exception as e:
        traceback.print_exc(); print("asistan hatası", e)
    try:
        if os.environ.get("TG_TOKEN", "").strip() and not st.get("tg_chat"):
            tg_chat(st)                                   # sohbeti her turda ara (dakikada bir), bulunca hoş geldin mesajı
        if st["books"].get("gercek"):
            tg_islemler(st, st["books"]["gercek"])
        tg_oneriler(st, pub["vip"], data, mids, cfg)
        tg_ozet(st, st["books"].get("gercek"), cfg, mids)
    except Exception as e:
        traceback.print_exc(); print("telegram hatası", e)
    with open(BOT_STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    pub["telegram"] = {"anahtar": bool(os.environ.get("TG_TOKEN", "").strip()), "bagli": bool(st.get("tg_chat") or os.environ.get("TG_CHAT"))}
    with open(BOT_PUBLIC, "w", encoding="utf-8") as f:
        json.dump(pub, f, ensure_ascii=False, separators=(",", ":"))
    sb = pub["books"].get("sanal", {})
    print(f"bot: mod={cfg['mod']} gerçek={real_status} sanal bakiye {sb.get('equity')} "
          f"açık {len(sb.get('positions', []))} işlem {sb.get('trades')} hata {errors}")


if __name__ == "__main__":
    main()
