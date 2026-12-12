![Google Maps Favorites Organizer](docs/images/banner.png)

# gmaps-favorites-organizer

Tek bir Google Haritalar listesinde biriken yüzlerce mekanı Google Takeout dosyanızdan okuyup ramen, kahve, müze gibi listelere ayırır ve boş olanlara kısa notlar ekler.

[![CI](https://github.com/koraykarcan/gmaps-favorites-organizer/actions/workflows/ci.yml/badge.svg)](https://github.com/koraykarcan/gmaps-favorites-organizer/actions/workflows/ci.yml)

[Canlı demo](https://koraykarcan.github.io/gmaps-favorites-organizer/) | [English](README.md)

- Kendi bilgisayarınızda çevrimdışı çalışır; Python 3.10+ yeterlidir, ek paket gerekmez.
- Mekanlara yazdığınız kendi notlarınıza dokunmaz; sadece notu olmayanlara kısa bir açıklama ekler.
- Tek dosyalık çevrimdışı HTML liste, CSV dosyaları ve KML haritası üretir; 15 dil ve 24 listeli Türkçe ön ayarıyla gelir.

![42 örnek mekanı gösteren çevrimdışı liste](site/assets/demo-screenshot.png)

## Kurulum ve çalıştırma

```bash
git clone https://github.com/koraykarcan/gmaps-favorites-organizer.git
cd gmaps-favorites-organizer
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

gmaps-organizer run examples/sample_takeout.csv -o out_tr --lang tr --preset turkish-24
```

Kayıtlı yerlerinizi almak için [Google Takeout](https://takeout.google.com/) üzerinden **Kaydedilenler** (CSV) ya da **Haritalar (yerleriniz)** (GeoJSON) dosyasını indirip yukarıdaki komuta verin.

Ön ayarlar, kendi listelerinizi tanımlama, mekan bilgisi çekme ve eşitleme ayrıntıları için [docs/GUIDE.md](docs/GUIDE.md) dosyasına bakın.

Google ile bir bağlantısı yoktur. İsteğe bağlı mekan bilgisi çekme (`--enrich`) ve liste eşitleme (`sync`) resmi olmayan Google uç noktalarını kullanır; eşitleme varsayılan olarak yalnızca önizleme yapar, sadece `--apply` verdiğinizde yazar.

MIT — gmaps-favorites-organizer katkıcıları. Ayrıntılar için [LICENSE](LICENSE).
