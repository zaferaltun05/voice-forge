# VoiceForge

<p align="center"><img src="voiceforge/web/logo.svg" alt="VoiceForge logosu" width="112" height="112" /></p>

Kendi bilgisayarınızda çalışan ses düzenleyici ve seslendirme stüdyosu. Kayıtları keser ve temizler, metinleri birden çok konuşmacıyla okur, çok sayıda dosyayı bir kerede dönüştürür. Bulut hizmeti kullanmaz. [English](README.md)

![Ses düzenleyici](docs/screenshots/editor-light-tr.png)

## Özellikler

- **Düzenleyici:** dosya açma veya kaydetme, dalga formunda seçim, kırpma, silme, dosya ekleme, geri alma
- **Ses iyileştirme:** sürekli gürültüyü azaltma, uğultu filtresi, tepe veya ortalama ses düzeyi (patlama olmadan)
- **Seslendirme:** Windows sesleri (Türkçe dâhil), isteğe bağlı Piper sesleri; her konuşmacıya ayrı ses, hız ve perde; paragraf ve duraklama
- **Toplu işlem:** her metin veya paragraf için ayrı dosya, çok sayıda kaydı dönüştürme, ilerleme ve iptal
- **Biçimler:** WAV 16/24 bit; FFmpeg kuruluysa MP3 kaydetme, MP3, FLAC, OGG ve M4A açma
- Türkçe ve İngilizce, açık ve koyu tema

![Seslendirme](docs/screenshots/voice-light-tr.png)

## Başlatma

**İndirme:** Taşınabilir ZIP ve `SHA256SUMS.txt` dosyası [sürümler sayfasında](https://github.com/zaferaltun05/voice-forge/releases/latest).

Python 3.11 veya üstü gerekir.

- **Windows:** `start-voiceforge.cmd` dosyasını açın. NumPy eksikse indirmeden önce sorar.
- **Diğer:** `pip install -r requirements.txt`, sonra `python -m voiceforge.server --open`

Windows'a Türkçe ses eklemek için: Ayarlar › Zaman ve dil › Konuşma.

## Geliştirme

```bash
pip install -r requirements.txt pytest
python -m pytest
python scripts/package.py
```

## Nasıl geliştirildi?

VoiceForge, insan yönlendirmesiyle yapay zekâ kodlama ajanları (Claude Code ve Antigravity) kullanılarak geliştirildi. İnceleme notları: [docs/REVIEW.md](docs/REVIEW.md).

## Belgeler

[Kullanım kılavuzu](docs/USER_GUIDE.md) · [Mimari](docs/ARCHITECTURE.md) · [Bilinen sınırlar](docs/KNOWN_LIMITATIONS.md) · [Güvenlik](SECURITY.md) · [Üçüncü taraf lisansları](THIRD_PARTY_NOTICES.md) · [Değişiklikler](CHANGELOG.md)

Kılavuzlar İngilizcedir. Lisans: [MIT](LICENSE). Piper seslerinin kendi lisansları vardır; bazıları ticari kullanıma kapalıdır.
