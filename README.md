# Güneş Enerjisi (PV) Günlük Üretim Tahmin Modeli

Bu proje, çevresel faktörleri (güneş ışınımı, sıcaklık, nem, rüzgar hızı vb.) kullanarak 10 kWp kurulu güce sahip bir Fotovoltaik (PV) güneş enerjisi sisteminin bir sonraki günkü enerji üretimini (kWh) tahmin etmeyi amaçlayan makine öğrenmesi modellerini içermektedir.

Geliştirilen modeller; akıllı şebeke sistemleri, enerji optimizasyonu, şebeke yük dengelemesi (YEKDEM) ve bakım planlaması gibi gerçek dünya problemlerine çözüm sunmak üzere tasarlanmıştır.

## 📋 İçindekiler

- [Problem Tanımı](#problem-tanımı)
- [Veri Seti ve Özellikler](#veri-seti-ve-özellikler)
- [Fiziksel Model ve Veri Ön İşleme](#fiziksel-model-ve-veri-ön-i̇şleme)
- [Keşifsel Veri Analizi (EDA)](#keşifsel-veri-analizi-eda)
- [Modelleme ve Performans Karşılaştırması](#modelleme-ve-performans-karşılaştırması)
- [Sonuçlar ve Gelecek Çalışmalar](#sonuçlar-ve-gelecek-çalışmalar)
- [Referanslar](#referanslar)

---

## 🎯 Problem Tanımı

Güneş paneli sistemlerinde enerji üretimi; bulutluluk oranı, hava sıcaklığı, nem ve rüzgar gibi meteorolojik koşullara yüksek oranda bağlıdır. Üretimin günden güne değişkenlik göstermesi, şebeke yönetimi ve enerji depolama maliyetleri açısından zorluklar yaratır.

Bu projenin temel hedefi, tarihsel hava durumu verilerini kullanarak günlük PV üretimini yüksek doğrulukla önceden tahmin etmek ve şebeke entegrasyonu süreçlerine analitik bir altyapı sağlamaktır.

---

## 📊 Veri Seti ve Özellikler

Kullanılan veri seti **NASA POWER API (MERRA-2 Yeniden Analiz Verisi)** üzerinden elde edilmiştir. Türkiye'nin en yüksek güneş enerjisi potansiyeline sahip illerinden olan İzmir (38.42°K, 27.14°D) lokasyonu için çekilmiştir.

- **Dönem:** 1 Ocak 2020 – 31 Aralık 2023 (4 Yıl)
- **Gözlem Sayısı:** 1.461 gün
- **Ortalama Üretim:** 39.56 kWh/gün (Min: 3.44 | Max: 71.69)

### Veri Sözlüğü

| Değişken                         | Açıklama                                               | Birim      |
| :------------------------------- | :----------------------------------------------------- | :--------- |
| **Güneş Işınımı (Tüm Gökyüzü)**  | Yüzeye ulaşan toplam günlük güneş enerjisi             | kWh/m²/gün |
| **Güneş Işınımı (Açık Gökyüzü)** | Bulutsuz koşullardaki referans teorik değer            | kWh/m²/gün |
| **Ortalama Sıcaklık**            | Günlük ortalama hava sıcaklığı                         | °C         |
| **Maksimum Sıcaklık**            | Günlük en yüksek hava sıcaklığı                        | °C         |
| **Bağıl Nem**                    | Havadaki nem oranı                                     | %          |
| **Rüzgar Hızı**                  | 10 metre yükseklikteki günlük ortalama rüzgar hızı     | m/s        |
| **Yağış**                        | Günlük toplam yağış miktarı                            | mm         |
| **Ay**                           | Mevsimselliği modellemek için kategorik döngüsel değer | 1–12       |

---

## ⚙️ Fiziksel Model ve Veri Ön İşleme

Makine öğrenmesi modellerinin hedef değişkeni (Günlük PV Üretimi), doğrudan ham veri setinde bulunmadığından, hava verileri kullanılarak **IEC 61724** standartlarına uygun bir fiziksel modelle sentetik olarak hesaplanmıştır.

Hesaplama adımları aşağıdaki denklemlerle gerçekleştirilmiştir:

1. **Hücre Sıcaklığının ($T_{cell}$) Hesaplanması:**
   $$T_{cell} = T_{air} + \left( \frac{Irradiance}{1000} \right) \times (T_{NOCT} - 20)$$

2. **Sıcaklık Katsayısına Bağlı Performans Oranı ($PR$):**
   $$PR = 0.80 \times (1 - 0.004 \times (T_{cell} - 25))$$

3. **Günlük Enerji Üretimi ($P$):**
   $$P = Irradiance \times 10 \text{ kWp} \times PR$$

**Ön İşleme Adımları:**

- NASA POWER API'den gelen eksik/hatalı veriler (`-999`) `NaN` değerlerine dönüştürülerek temizlenmiştir.
- Zaman serisindeki mevsimsel etkileri yakalamak için "Ay" bilgisi özellik matrisine eklenmiştir.
- Özelliklerin ölçek farklılıklarının modelleri manipüle etmesini engellemek amacıyla `StandardScaler` ile normalizasyon uygulanmıştır.
- Veri seti **%80 Eğitim (1.168 gün)** ve **%20 Test (293 gün)** olarak bölünmüştür.

---

## 🔍 Keşifsel Veri Analizi (EDA)

Gerçekleştirilen analizler sonucunda elde edilen temel bulgular:

- **Mevsimsellik:** Yaz aylarında (Haziran–Ağustos) günlük ortalama üretim **60+ kWh** seviyelerine çıkarken, kış aylarında (Aralık–Ocak) **15–20 kWh** bandına gerilemektedir.
- **Korelasyon:** Güneş ışınımı ile enerji üretimi arasında neredeyse mükemmel bir doğrusal ilişki (Pearson **$r \approx 0.99$**) tespit edilmiştir.
- **Sıcaklık Etkisi:** Termal kayıplar nedeniyle, yüksek ortam sıcaklığının panel verimliliğini düşürdüğü doğrulanmıştır (Sıcaklık katsayısı: $-0.004/°C$).
- **Atmosferik Engeller:** Bağıl nem ve yağışın, güneş ışınımını kırarak/engelleyerek üretimi negatif yönde etkilediği görülmüştür.

_(Not: Proje içerisindeki `/images` dizininde zaman serisi, özellik dağılımı ve korelasyon ısı haritası grafiklerini inceleyebilirsiniz. Dosya yollarını projenize göre güncellemeyi unutmayın.)_

---

## 🧠 Modelleme ve Performans Karşılaştırması

Tahmin problemi için, yorumlanabilirliği yüksek bir parametrik model (Lineer Regresyon) ile doğrusal olmayan ilişkileri yakalayabilen ağaç tabanlı bir topluluk modeli (Random Forest) karşılaştırılmıştır.

Random Forest modeli, hiperparametre optimizasyonu ile **200 karar ağacı** (estimators) kullanılarak eğitilmiştir.

### Test Seti Sonuçları (293 Gün)

| Metrik                        | Lineer Regresyon    | Random Forest   | Değerlendirme                                  |
| :---------------------------- | :------------------ | :-------------- | :--------------------------------------------- |
| **MAE** (Ort. Mutlak Hata)    | 0.581 kWh           | **0.549 kWh**   | RF daha düşük sapma gösterdi.                  |
| **RMSE** (Kök Ort. Kare Hata) | 0.743 kWh           | **0.740 kWh**   | RF aşırı uç hatalarda hafif avantajlı.         |
| **MAPE** (Ort. Mutlak % Hata) | % 1.93              | **% 1.47**      | RF oransal hatada açık ara önde.               |
| **R²** (Belirlilik Katsayısı) | 0.9982              | **0.9983**      | Her iki model de varyansın %99.8'ini açıkladı. |
| **5-Fold CV R²**              | **0.9983 ± 0.0004** | 0.9980 ± 0.0003 | LR çapraz doğrulamada çok hafif daha kararlı.  |

**Özellik Önemi (Feature Importance):**
Random Forest modeline göre tahmin gücü en yüksek olan 3 özellik sırasıyla:

1. Tüm Gökyüzü Güneş Işınımı _(Dominant Özellik)_
2. Açık Gökyüzü Güneş Işınımı
3. Ortalama Sıcaklık

---

## 🚀 Sonuçlar ve Gelecek Çalışmalar

Güneş ışınımı ile üretim arasındaki güçlü fiziksel bağ sayesinde her iki model de endüstriyel standartlarda (R² > 0.99) başarı göstermiştir. Ancak **Random Forest**, doğrusal olmayan atmosferik etkileşimleri öğrenebildiği için hata payını (MAPE) **%1.47** seviyesine kadar düşürerek "Kazanan Model" olmuştur. Ortalama 39.56 kWh'lik günlük üretimde ~0.55 kWh'lik bir hata payı, gerçek dünyadaki EPDK lisanslı santraller ve akıllı şebekeler için oldukça güvenilir bir marjdır.

**Gelecek Geliştirmeler (Future Work):**

- Günlük tahminin ötesine geçilerek **saatlik (hourly)** çözünürlükte tahmin modellerinin kurulması.
- Radyasyon verisinin yanında doğrudan **bulut örtüsü (cloud cover)** ve albedo (yansıma) verilerinin entegrasyonu.
- Panel degradasyonunu (yıllık yaşlanma ve verim kaybı) simüle edecek zamansal zayıflama faktörlerinin modele dahil edilmesi.

---

## 📚 Referanslar

- [NASA POWER Data Access Viewer](https://power.larc.nasa.gov)
- Scharmer, K. & Greif, J. — _European Solar Radiation Atlas (ESRA)_
- [IEC 61724-1:2017 — Photovoltaic System Performance Monitoring](https://webstore.iec.ch/publication/33622)
- [Scikit-learn Documentation](https://scikit-learn.org)
- Breiman, L. (2001). "Random Forests", _Machine Learning_, 45(1), 5–32.
