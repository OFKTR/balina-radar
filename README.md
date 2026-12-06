# 🐋 Balina Radarı

Hyperliquid'deki en istikrarlı 20 büyük hesabın ("balina") pozisyonlarını gösteren ücretsiz bir site.
İşlem açmaz, sadece gösterir. GitHub her 10 dakikada bir veriyi kendisi günceller.

**Sekmeler**
- **Coinler:** balinaların en çok para koyduğu 20 coin. Her coinde long/short yüzdesi, kaç balina hangi tarafta, ne kadar para, 1 ve 24 saatlik değişim
- **Haberler:** 250 bin $ ve üstü balina işlemleri (ne zaman, hangi coin, kaç milyon, kâr/zarar). 🚨 = 5M $ üstü
- **Balinalar:** 20 balinanın hesabı, getirisi ve bütün pozisyonları
- **Nasıl okunur?:** sayfanın açıklaması

## Kurulum (bir kere, yaklaşık 5 dakika)

1. GitHub'da **New repository** → isim ver (ör. `balina-radar`) → **Public** seç → Create.
2. Bu klasördeki dosyaları aynı klasör düzeniyle depoya yükle:
   ```
   README.md
   site/index.html
   scripts/guncelle.py
   .github/workflows/guncelle.yml
   ```
   `.github` klasörü sürükle-bırak ile yüklenmezse: **Add file → Create new file**, isim kutusuna
   `.github/workflows/guncelle.yml` yaz ve dosyanın içeriğini yapıştır.
3. Depoda **Settings → Pages → Source: GitHub Actions** seç.
4. **Actions** sekmesi → "Balina verisini güncelle" → **Run workflow**. İlk çalışma 1-2 dakika sürer.
5. Site adresin: `https://KULLANICI_ADIN.github.io/balina-radar/`
   Telefonda açıp **Ana ekrana ekle** dersen uygulama gibi açılır.

## Ayar değiştirmek

Depoya `ayarlar.json` adında bir dosya ekle, örneğin:
```json
{ "WHALE_COUNT": 20, "COIN_COUNT": 20, "MIN_NEWS_USD": 500000, "BIG_NEWS_USD": 10000000,
  "ALWAYS_COINS": ["BTC", "ETH", "SOL", "XRP"] }
```

## Bilmen gerekenler
- GitHub zamanlanmış işleri bazen 5-20 dakika geciktirir. Sağ üstteki saat son güncellemeyi gösterir.
- Haberlerin birikmesi için birkaç saat çalışması gerekir. 24 saatlik değişim de bir gün sonra dolar.
- Bu site yatırım tavsiyesi değildir.
