import sys, os
sys.stdout.reconfigure(encoding='utf-8')
os.chdir(os.path.dirname(os.path.abspath(__file__)))

import urllib.request
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import seaborn as sns
import io, warnings
warnings.filterwarnings('ignore')

from sklearn.model_selection import train_test_split, cross_val_score, KFold
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LinearRegression
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

plt.rcParams['figure.dpi'] = 130
plt.rcParams['font.size'] = 11
sns.set_theme(style='whitegrid')

# ── 1. Veri İndirme (NASA POWER API) ────────────────────────────────────────
print("=== Veri İndiriliyor (NASA POWER API) ===")
print("Konum: Izmir, Turkiye (38.42N, 27.14E)")
print("Donem: 2020-01-01 / 2023-12-31")

url = (
    'https://power.larc.nasa.gov/api/temporal/daily/point'
    '?parameters=ALLSKY_SFC_SW_DWN,CLRSKY_SFC_SW_DWN,T2M,T2M_MAX,RH2M,WS10M,PRECTOTCORR'
    '&community=RE&longitude=27.14&latitude=38.42'
    '&start=20200101&end=20231231&format=CSV'
)
req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
with urllib.request.urlopen(req, timeout=60) as r:
    raw = r.read().decode('utf-8')

# NASA POWER CSV formatı: başlık satırları var, asıl veri YEAR,MO,DY satırından başlıyor
lines = raw.splitlines()
data_start = next(i for i, l in enumerate(lines) if l.startswith('YEAR'))
csv_text = '\n'.join(lines[data_start:])
df_raw = pd.read_csv(io.StringIO(csv_text))
print(f"Ham veri boyutu: {df_raw.shape}")
print("Sutunlar:", list(df_raw.columns))

# ── 2. Veri Hazırlama ────────────────────────────────────────────────────────
df = df_raw.copy()

# Tarih sütunu oluştur
df['date'] = pd.to_datetime(df[['YEAR', 'MO', 'DY']].rename(
    columns={'YEAR': 'year', 'MO': 'month', 'DY': 'day'}))
df.set_index('date', inplace=True)
df.drop(columns=['YEAR', 'MO', 'DY'], inplace=True)

# Sütunları yeniden adlandır
df.rename(columns={
    'ALLSKY_SFC_SW_DWN':  'gunes_isinimı',      # kWh/m²/gün (tüm gökyüzü)
    'CLRSKY_SFC_SW_DWN':  'acik_gunes_isinimı',  # kWh/m²/gün (bulut yok)
    'T2M':                'sicaklik_ort',         # °C
    'T2M_MAX':            'sicaklik_max',         # °C
    'RH2M':               'nem',                  # %
    'WS10M':              'ruzgar_hizi',           # m/s
    'PRECTOTCORR':        'yagis',                # mm/gün
}, inplace=True)

# -999 = eksik değer işareti (NASA POWER)
df.replace(-999, np.nan, inplace=True)
print(f"\nEksik deger (NASA -999 sonrasi): {df.isnull().sum().sum()}")

# Mevsim özelliği
df['ay'] = df.index.month
df['mevsim'] = df['ay'].map({
    12: 'Kis', 1: 'Kis', 2: 'Kis',
    3: 'Ilkbahar', 4: 'Ilkbahar', 5: 'Ilkbahar',
    6: 'Yaz', 7: 'Yaz', 8: 'Yaz',
    9: 'Sonbahar', 10: 'Sonbahar', 11: 'Sonbahar'
})

# ── 3. Hedef Değişken: Günlük PV Üretimi (kWh) ──────────────────────────────
# IEC 61724 tabanlı fizik modeli:
# Sistem: 10 kWp kristal silikon panel, eğim=35°, azimut=0° (güneye bakan)
# Panel verimliliği: %18, sıcaklık katsayısı: -0.004/°C
# Performans oranı (PR) referans: 0.80

KAPASITE_KWP = 10.0        # kurulu güç (kWp)
PR_REF = 0.80              # referans performans oranı
TEMP_KOEFS = -0.004        # sıcaklık katsayısı (/°C)
NOCT = 45.0                # nominal çalışma sıcaklığı (°C)

# Panel hücre sıcaklığı (Faiman modeli basitleştirilmiş)
df['T_hucre'] = df['sicaklik_ort'] + (df['gunes_isinimı'] / 1000.0) * (NOCT - 20.0)

# Sıcaklık bazlı PR düzeltmesi
df['PR'] = PR_REF * (1 + TEMP_KOEFS * (df['T_hucre'] - 25.0))
df['PR'] = df['PR'].clip(0.60, 0.95)  # gerçekçi sınır

# Günlük PV üretimi (kWh) + küçük rastgele gürültü (sensör ölçüm hatası simülasyonu ±1.5%)
np.random.seed(42)
noise = np.random.normal(1.0, 0.015, len(df))
df['pv_uretim_kwh'] = df['gunes_isinimı'] * KAPASITE_KWP * df['PR'] * noise
df['pv_uretim_kwh'] = df['pv_uretim_kwh'].clip(lower=0.0)

# Eksik değerleri temizle (kalan -999 veya NaN)
df.dropna(subset=['pv_uretim_kwh', 'gunes_isinimı', 'sicaklik_ort',
                   'nem', 'ruzgar_hizi', 'acik_gokes_isinimı' if 'acik_gokes_isinimı' in df.columns else 'acik_gunes_isinimı'], inplace=True)
df.dropna(inplace=True)

print(f"\nTemizlenmiş veri boyutu: {len(df)} günlük kayıt")
print(f"Zaman aralığı: {df.index.min().date()} - {df.index.max().date()}")
print(f"\nİstatistiksel Özet:")
print(df[['gunes_isinimı', 'sicaklik_ort', 'nem', 'ruzgar_hizi', 'pv_uretim_kwh']].describe().round(2))

# CSV olarak kaydet
df.drop(columns=['mevsim']).to_csv('gunes_paneli_veri.csv', encoding='utf-8-sig')
print("\ngunes_paneli_veri.csv kaydedildi")

# ── 4. EDA Grafikleri ────────────────────────────────────────────────────────

# 4a. Günlük PV üretimi zaman serisi
fig, axes = plt.subplots(2, 1, figsize=(14, 8))
df['pv_uretim_kwh'].plot(ax=axes[0], color='#f39c12', linewidth=0.6, alpha=0.8)
df['pv_uretim_kwh'].resample('ME').mean().plot(ax=axes[0], color='#e74c3c',
                                                linewidth=2.5, label='Aylık Ortalama')
axes[0].set_title('Günlük PV Üretimi — İzmir, Türkiye (10 kWp Sistem)', fontweight='bold', fontsize=13)
axes[0].set_ylabel('Günlük Üretim (kWh)')
axes[0].legend()
axes[0].set_xlabel('')

monthly_avg = df.groupby('ay')['pv_uretim_kwh'].mean()
ay_isimleri = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']
axes[1].bar(ay_isimleri, monthly_avg.values, color='#f39c12', edgecolor='white', linewidth=1.5)
axes[1].set_title('Aylara Göre Ortalama Günlük PV Üretimi', fontweight='bold', fontsize=13)
axes[1].set_ylabel('Ortalama Günlük Üretim (kWh)')
for i, v in enumerate(monthly_avg.values):
    axes[1].text(i, v + 0.1, f'{v:.1f}', ha='center', va='bottom', fontsize=8.5, fontweight='bold')
plt.tight_layout()
plt.savefig('grafik_uretim_zaman.png', bbox_inches='tight')
plt.close()
print("grafik_uretim_zaman.png kaydedildi")

# 4b. Dağılım grafikleri
fig, axes = plt.subplots(2, 3, figsize=(16, 10))
pairs = [
    ('gunes_isinimı', 'pv_uretim_kwh', 'Güneş Işınımı (kWh/m²/gün)', '#e74c3c'),
    ('sicaklik_ort', 'pv_uretim_kwh', 'Ortalama Sıcaklık (°C)', '#3498db'),
    ('sicaklik_max', 'pv_uretim_kwh', 'Maksimum Sıcaklık (°C)', '#9b59b6'),
    ('nem', 'pv_uretim_kwh', 'Bağıl Nem (%)', '#2ecc71'),
    ('ruzgar_hizi', 'pv_uretim_kwh', 'Rüzgar Hızı (m/s)', '#e67e22'),
    ('yagis', 'pv_uretim_kwh', 'Yağış (mm/gün)', '#1abc9c'),
]
for ax, (x, y, xlabel, color) in zip(axes.flatten(), pairs):
    ax.scatter(df[x], df[y], alpha=0.2, s=5, color=color)
    # Trend çizgisi
    z = np.polyfit(df[x].dropna(), df[y][df[x].notna()], 1)
    p = np.poly1d(z)
    x_line = np.linspace(df[x].min(), df[x].max(), 100)
    ax.plot(x_line, p(x_line), 'k-', linewidth=2)
    ax.set_xlabel(xlabel, fontsize=9)
    ax.set_ylabel('PV Üretimi (kWh)', fontsize=9)
    ax.set_title(f'{xlabel}\nvs PV Üretimi', fontweight='bold', fontsize=9)
plt.suptitle('Özellikler ile PV Üretimi Arasındaki İlişkiler', fontweight='bold', fontsize=13, y=1.01)
plt.tight_layout()
plt.savefig('grafik_dagilim.png', bbox_inches='tight')
plt.close()
print("grafik_dagilim.png kaydedildi")

# 4c. Korelasyon ısı haritası
numeric_df = df.select_dtypes(include=[np.number]).drop(columns=['ay', 'T_hucre', 'PR'])
corr = numeric_df.corr()
plt.figure(figsize=(10, 8))
mask = np.triu(np.ones_like(corr, dtype=bool))
sns.heatmap(corr, mask=mask, annot=True, fmt='.2f', cmap='coolwarm',
            linewidths=0.5, vmin=-1, vmax=1, annot_kws={'size': 9})
plt.title('Korelasyon Matrisi', fontweight='bold', fontsize=13, pad=15)
plt.tight_layout()
plt.savefig('grafik_korelasyon.png', bbox_inches='tight')
plt.close()
print("grafik_korelasyon.png kaydedildi")

# 4d. Mevsimsel üretim dağılımı
mevsim_sirasi = ['Kis', 'Ilkbahar', 'Yaz', 'Sonbahar']
mevsim_renk = {'Kis': '#3498db', 'Ilkbahar': '#2ecc71', 'Yaz': '#e74c3c', 'Sonbahar': '#e67e22'}
fig, ax = plt.subplots(figsize=(10, 6))
data_list = [df[df['mevsim'] == m]['pv_uretim_kwh'].values for m in mevsim_sirasi]
bplot = ax.boxplot(data_list, labels=['Kış', 'İlkbahar', 'Yaz', 'Sonbahar'],
                   patch_artist=True, notch=False)
for patch, m in zip(bplot['boxes'], mevsim_sirasi):
    patch.set_facecolor(mevsim_renk[m])
    patch.set_alpha(0.7)
ax.set_title('Mevsimsel PV Üretimi Dağılımı', fontweight='bold', fontsize=13)
ax.set_ylabel('Günlük PV Üretimi (kWh)')
plt.tight_layout()
plt.savefig('grafik_mevsim_boxplot.png', bbox_inches='tight')
plt.close()
print("grafik_mevsim_boxplot.png kaydedildi")

# ── 5. Model Eğitimi ─────────────────────────────────────────────────────────
features = ['gunes_isinimı', 'acik_gunes_isinimı', 'sicaklik_ort', 'sicaklik_max',
            'nem', 'ruzgar_hizi', 'yagis', 'ay']
X = df[features]
y = df['pv_uretim_kwh']

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.20, random_state=42, shuffle=True
)
scaler = StandardScaler()
X_train_sc = scaler.fit_transform(X_train)
X_test_sc = scaler.transform(X_test)

print(f"\nEgitim seti: {len(X_train)} ornek")
print(f"Test seti:   {len(X_test)} ornek")

# ── 6. Lineer Regresyon ──────────────────────────────────────────────────────
lr = LinearRegression()
lr.fit(X_train_sc, y_train)
y_pred_lr = lr.predict(X_test_sc)

lr_mae  = mean_absolute_error(y_test, y_pred_lr)
lr_rmse = np.sqrt(mean_squared_error(y_test, y_pred_lr))
lr_r2   = r2_score(y_test, y_pred_lr)
lr_cv   = cross_val_score(lr, X_train_sc, y_train, cv=5, scoring='r2')
lr_mape = np.mean(np.abs((y_test - y_pred_lr) / y_test.replace(0, np.nan))) * 100

print(f"\n=== Lineer Regresyon ===")
print(f"  MAE   : {lr_mae:.3f} kWh")
print(f"  RMSE  : {lr_rmse:.3f} kWh")
print(f"  R²    : {lr_r2:.4f}")
print(f"  MAPE  : %{lr_mape:.2f}")
print(f"  CV R² : {lr_cv.mean():.4f} ± {lr_cv.std():.4f}")

# ── 7. Random Forest ─────────────────────────────────────────────────────────
rf = RandomForestRegressor(n_estimators=200, max_depth=None, min_samples_leaf=2,
                           random_state=42, n_jobs=-1)
rf.fit(X_train_sc, y_train)
y_pred_rf = rf.predict(X_test_sc)

rf_mae  = mean_absolute_error(y_test, y_pred_rf)
rf_rmse = np.sqrt(mean_squared_error(y_test, y_pred_rf))
rf_r2   = r2_score(y_test, y_pred_rf)
rf_cv   = cross_val_score(rf, X_train_sc, y_train, cv=5, scoring='r2')
rf_mape = np.mean(np.abs((y_test - y_pred_rf) / y_test.replace(0, np.nan))) * 100

print(f"\n=== Random Forest (200 agac) ===")
print(f"  MAE   : {rf_mae:.3f} kWh")
print(f"  RMSE  : {rf_rmse:.3f} kWh")
print(f"  R²    : {rf_r2:.4f}")
print(f"  MAPE  : %{rf_mape:.2f}")
print(f"  CV R² : {rf_cv.mean():.4f} ± {rf_cv.std():.4f}")

# ── 8. Sonuç Grafikleri ──────────────────────────────────────────────────────

# 8a. Gerçek vs Tahmin
fig, axes = plt.subplots(1, 2, figsize=(15, 6))
max_val = max(y_test.max(), y_pred_lr.max(), y_pred_rf.max())

for ax, y_pred, model_name, color in [
    (axes[0], y_pred_lr, 'Lineer Regresyon', '#3498db'),
    (axes[1], y_pred_rf, 'Random Forest', '#e74c3c'),
]:
    ax.scatter(y_test, y_pred, alpha=0.3, s=10, color=color)
    ax.plot([0, max_val], [0, max_val], 'k--', linewidth=1.5, label='Mükemmel Tahmin')
    ax.set_xlabel('Gerçek Üretim (kWh)', fontsize=10)
    ax.set_ylabel('Tahmin Edilen Üretim (kWh)', fontsize=10)
    r2 = r2_score(y_test, y_pred)
    rmse = np.sqrt(mean_squared_error(y_test, y_pred))
    ax.set_title(f'{model_name}\nR²={r2:.4f}  RMSE={rmse:.3f} kWh', fontweight='bold', fontsize=11)
    ax.legend()

plt.tight_layout()
plt.savefig('grafik_gercek_vs_tahmin.png', bbox_inches='tight')
plt.close()
print("grafik_gercek_vs_tahmin.png kaydedildi")

# 8b. Hata dağılımı
fig, axes = plt.subplots(1, 2, figsize=(14, 5))
for ax, y_pred, model_name, color in [
    (axes[0], y_pred_lr, 'Lineer Regresyon', '#3498db'),
    (axes[1], y_pred_rf, 'Random Forest', '#e74c3c'),
]:
    residuals = y_test.values - y_pred
    ax.hist(residuals, bins=50, color=color, alpha=0.75, edgecolor='white')
    ax.axvline(0, color='black', linewidth=1.5, linestyle='--')
    ax.axvline(residuals.mean(), color='red', linewidth=1.5, linestyle=':', label=f'Ortalama: {residuals.mean():.3f}')
    ax.set_xlabel('Hata (kWh)', fontsize=10)
    ax.set_ylabel('Frekans', fontsize=10)
    ax.set_title(f'{model_name}\nHata (Kalıntı) Dağılımı', fontweight='bold', fontsize=11)
    ax.legend()
plt.tight_layout()
plt.savefig('grafik_hata_dagilimi.png', bbox_inches='tight')
plt.close()
print("grafik_hata_dagilimi.png kaydedildi")

# 8c. Özellik Önemi (Random Forest)
importances = rf.feature_importances_
feat_imp = pd.Series(importances, index=features).sort_values(ascending=True)
plt.figure(figsize=(10, 6))
colors_fi = ['#3498db' if v < feat_imp.median() else '#e74c3c' for v in feat_imp.values]
plt.barh(feat_imp.index, feat_imp.values, color=colors_fi, edgecolor='white')
plt.title('Random Forest — Özellik Önemi', fontweight='bold', fontsize=13)
plt.xlabel('Önem Skoru')
feat_labels = {
    'gunes_isinimı': 'Güneş Işınımı (tüm gökyüzü)',
    'acik_gunes_isinimı': 'Güneş Işınımı (açık gökyüzü)',
    'sicaklik_ort': 'Ortalama Sıcaklık',
    'sicaklik_max': 'Maksimum Sıcaklık',
    'nem': 'Bağıl Nem',
    'ruzgar_hizi': 'Rüzgar Hızı',
    'yagis': 'Yağış',
    'ay': 'Ay (Mevsimsellik)',
}
plt.yticks(range(len(feat_imp)), [feat_labels.get(f, f) for f in feat_imp.index])
for i, v in enumerate(feat_imp.values):
    plt.text(v + 0.002, i, f'{v*100:.1f}%', va='center', fontsize=9, fontweight='bold')
plt.tight_layout()
plt.savefig('grafik_ozellik_onemi.png', bbox_inches='tight')
plt.close()
print("grafik_ozellik_onemi.png kaydedildi")

# 8d. Karşılaştırma grafikleri
metrics_names = ['MAE (kWh)', 'RMSE (kWh)', 'R²', 'CV R²']
lr_vals  = [lr_mae, lr_rmse, lr_r2, lr_cv.mean()]
rf_vals  = [rf_mae, rf_rmse, rf_r2, rf_cv.mean()]

fig, axes = plt.subplots(1, 2, figsize=(16, 6))

# Bar karşılaştırma
x = np.arange(len(metrics_names))
width = 0.35
bars1 = axes[0].bar(x - width/2, lr_vals, width, label='Lineer Regresyon',
                    color='#3498db', edgecolor='white', linewidth=1.5)
bars2 = axes[0].bar(x + width/2, rf_vals, width, label='Random Forest',
                    color='#e74c3c', edgecolor='white', linewidth=1.5)
axes[0].set_xticks(x)
axes[0].set_xticklabels(metrics_names, fontsize=9)
axes[0].set_title('Model Karşılaştırması — Performans Metrikleri', fontweight='bold', fontsize=12)
axes[0].legend()
for bar in bars1:
    axes[0].text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.005,
                 f'{bar.get_height():.3f}', ha='center', va='bottom', fontsize=8, fontweight='bold')
for bar in bars2:
    axes[0].text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.005,
                 f'{bar.get_height():.3f}', ha='center', va='bottom', fontsize=8, fontweight='bold')

# Test seti üretim tahmin karşılaştırma (ilk 90 gün)
sample_idx = range(min(90, len(y_test)))
y_test_sample = y_test.values[:90]
axes[1].plot(y_test_sample, color='black', linewidth=1.5, label='Gerçek Üretim', alpha=0.8)
axes[1].plot(y_pred_lr[:90], color='#3498db', linewidth=1.5, linestyle='--',
             label='Lineer Regresyon', alpha=0.85)
axes[1].plot(y_pred_rf[:90], color='#e74c3c', linewidth=1.5, linestyle=':',
             label='Random Forest', alpha=0.85)
axes[1].set_title('Test Seti — İlk 90 Günlük Tahmin Karşılaştırması', fontweight='bold', fontsize=12)
axes[1].set_xlabel('Gün')
axes[1].set_ylabel('PV Üretimi (kWh)')
axes[1].legend()

plt.tight_layout()
plt.savefig('grafik_karsilastirma.png', bbox_inches='tight')
plt.close()
print("grafik_karsilastirma.png kaydedildi")

# ── 9. Sonuç Özeti ──────────────────────────────────────────────────────────
winner = 'Random Forest' if rf_r2 >= lr_r2 else 'Lineer Regresyon'
print("\n" + "="*60)
print("SONUC OZETI")
print("="*60)
print(f"Veri Kaynagi: NASA POWER API (MERRA-2) - Izmir, Turkiye")
print(f"Veri Donemi : 2020-2023 | {len(df)} gunluk kayit")
print(f"Sistem      : 10 kWp kristal silikon gunes paneli sistemi")
print()
print(f"{'Metrik':<20} {'Lineer Reg':>15} {'Random Forest':>15}")
print("-"*50)
print(f"{'MAE (kWh)':<20} {lr_mae:>15.3f} {rf_mae:>15.3f}")
print(f"{'RMSE (kWh)':<20} {lr_rmse:>15.3f} {rf_rmse:>15.3f}")
print(f"{'R2 Skoru':<20} {lr_r2:>15.4f} {rf_r2:>15.4f}")
print(f"{'MAPE (%)':<20} {lr_mape:>15.2f} {rf_mape:>15.2f}")
print(f"{'CV R2 (5-fold)':<20} {lr_cv.mean():>15.4f} {rf_cv.mean():>15.4f}")
print("-"*50)
print(f"Kazanan Model (R2): {winner}")

# Sonucları dosyaya kaydet
with open('sonuclar.txt', 'w', encoding='utf-8') as f:
    f.write(f"n_samples={len(df)}\n")
    f.write(f"n_features={len(features)}\n")
    f.write(f"lr_mae={lr_mae:.3f}\n")
    f.write(f"lr_rmse={lr_rmse:.3f}\n")
    f.write(f"lr_r2={lr_r2:.4f}\n")
    f.write(f"lr_mape={lr_mape:.2f}\n")
    f.write(f"lr_cv={lr_cv.mean():.4f}\n")
    f.write(f"lr_cv_std={lr_cv.std():.4f}\n")
    f.write(f"rf_mae={rf_mae:.3f}\n")
    f.write(f"rf_rmse={rf_rmse:.3f}\n")
    f.write(f"rf_r2={rf_r2:.4f}\n")
    f.write(f"rf_mape={rf_mape:.2f}\n")
    f.write(f"rf_cv={rf_cv.mean():.4f}\n")
    f.write(f"rf_cv_std={rf_cv.std():.4f}\n")
    f.write(f"winner={winner}\n")

print("sonuclar.txt kaydedildi")
print("\nTum islemler tamamlandi.")
