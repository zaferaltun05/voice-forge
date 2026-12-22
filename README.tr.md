# VoiceForge

<p align="center">
  <img src="assets/logo.svg" alt="VoiceForge Logosu" width="120" height="120" />
</p>

**VoiceForge**, Python (**NumPy**) ve yerel web arayüzüyle geliştirilmiş %100 çevrimdışı ses işleme, spektral gürültü azaltma, ses normalizasyonu, dalga formu düzenleme, toplu ses dönüştürme ve yerel TTS seslendirme stüdyosudur. Bulut API, karakter ücreti ve izinsiz ses klonlama yoktur.

- **İngilizce belge:** [README.md](README.md)
- **Kullanıcı Kılavuzu:** [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **Mimari:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Güvenlik Politikası:** [SECURITY.md](SECURITY.md)

## Özellikler

- **Dalga Formu Görüntüleme ve Kayıt:** Etkileşimli HTML5 Canvas dalga formu, tarayıcı mikrofonundan PCM WAV kaydı, kırpma/kesme ve canlı oynatma.
- **Spektral Gürültü Azaltma ve Yüksek Geçiren Filtre:** NumPy tabanlı gerçek STFT spektral çıkarma ve 80 Hz gürültü filtresi.
- **Ses Seviyesi Normalizasyonu:** Tepe (`-1.0 dBFS`) ve Podcast RMS (`-16.0 dBFS`) normalizasyonu, kırpılma önleyici sınırlayıcıyla.
- **Ücretsiz Yerel TTS:** Yüklü yerel Windows SAPI sesleriyle çevrimdışı seslendirme ve isteğe bağlı yerel Piper ONNX CLI algılaması.
- **Toplu Ses Dönüştürme:** Birden çok WAV dosyasına gürültü azaltma, normalizasyon, kanal dönüşümü ve yeniden örnekleme uygulayıp tek ZIP paketinde indirme.
- **Sertleştirilmiş Yerel Sunucu (`127.0.0.1`):** `Host`, `Origin` ve `application/json` denetimleri.
- **Tam EN/TR Dil Desteği ve İki Tema:** %100 anahtar eşitliği testli EN/TR arayüz ve Koyu/Açık tema.

## Ekran Görüntüleri

| Dalga Formu ve DSP (Koyu · EN) | Dalga Formu ve DSP (Açık · TR) |
|---|---|
| ![VoiceForge Koyu EN](docs/screenshots/studio-dark-en.png) | ![VoiceForge Açık TR](docs/screenshots/studio-light-tr.png) |

## Hızlı Başlangıç

```bash
pip install -r requirements.txt
python -m voiceforge.server
```
Tarayıcınızda `http://127.0.0.1:47860` adresini açın.

## Lisans

MIT — bkz. [LICENSE](LICENSE) ve [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
