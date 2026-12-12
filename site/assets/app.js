(function () {
  "use strict";

  const COPY = {
    "en": {
      "dir": "ltr",
      "native": "English",
      "skip_to_content": "Skip to content",
      "theme_dark": "Dark",
      "theme_light": "Light",
      "hero_title": "Sort your Google Maps saved places into lists you can use.",
      "hero_lead": "Reads your Google Takeout file and groups hundreds of saved places into lists such as noodles, coffee, and museums, each with a short note.",
      "cta_demo": "Try the demo",
      "cta_github": "GitHub",
      "demo_title": "Live demo",
      "demo_open": "Open full screen",
      "steps_title": "How to use it",
      "step1_title": "Download your saved places from Google Takeout",
      "step1_body": "Open takeout.google.com, select Saved (or Maps — your places), and download the CSV or GeoJSON file.",
      "step2_title": "Install",
      "step2_body": "Requires Python 3.10 or newer, with no third-party packages needed for offline sorting.",
      "step3_title": "Run it on your export",
      "step3_body": "Point the command at your Takeout file to generate the offline HTML list, CSV files, and KML map.",
      "copy_btn": "Copy",
      "copied_btn": "Copied",
      "notes_title": "Good to know",
      "notes_p1": "Everything runs on your computer. Your own notes on saved places are never changed; short notes are only added where a place has none.",
      "notes_p2": "Public place lookups (--enrich) and Google Maps list sync (sync) are optional and rely on unofficial Google Maps endpoints. Sync previews changes by default and only writes when you pass --apply.",
      "notes_p3": "This project is not affiliated with Google. Interface translations are machine-made, and corrections from native speakers are welcome.",
      "footer_note": "MIT License — gmaps-favorites-organizer contributors",
      "footer_demo": "Demo"
    },
    "tr": {
      "dir": "ltr",
      "native": "Türkçe",
      "skip_to_content": "İçeriğe geç",
      "theme_dark": "Koyu",
      "theme_light": "Açık",
      "hero_title": "Google Haritalar kayıtlı yerlerinizi işe yarayan listelere ayırın.",
      "hero_lead": "Google Takeout dosyanızı okur, yüzlerce kayıtlı mekanı ramen, kahve, müze gibi listelere ayırır ve notu olmayanlara kısa bir açıklama ekler.",
      "cta_demo": "Demoyu dene",
      "cta_github": "GitHub",
      "demo_title": "Canlı demo",
      "demo_open": "Tam ekran aç",
      "steps_title": "Nasıl kullanılır",
      "step1_title": "Kayıtlı yerlerinizi Google Takeout'tan indirin",
      "step1_body": "takeout.google.com adresine gidin, Kaydedilenler (veya Haritalar — yerleriniz) seçeneğini işaretleyip CSV ya da GeoJSON dosyasını indirin.",
      "step2_title": "Kurun",
      "step2_body": "Python 3.10 veya üstü gerekir; çevrimdışı sınıflandırma için ek paket kurmanıza gerek yoktur.",
      "step3_title": "Dosyanızda çalıştırın",
      "step3_body": "Komutu Takeout dosyanıza verin; çevrimdışı HTML liste, CSV dosyaları ve KML haritası oluşsun.",
      "copy_btn": "Kopyala",
      "copied_btn": "Kopyalandı",
      "notes_title": "Bilinmesi gerekenler",
      "notes_p1": "Her şey kendi bilgisayarınızda çalışır. Mekanlara yazdığınız kendi notlarınıza hiç dokunulmaz; yalnızca notu boş olanlara kısa bir not eklenir.",
      "notes_p2": "Mekan bilgisi çekme (--enrich) ve Google Haritalar liste eşitleme (sync) isteğe bağlıdır ve resmi olmayan Google uç noktalarını kullanır. Eşitleme varsayılan olarak yalnızca önizleme yapar; sadece --apply verdiğinizde yazar.",
      "notes_p3": "Google ile bağlantılı değildir. Arayüz çevirileri makine yardımıyla hazırlanmıştır; düzeltmeler memnuniyetle karşılanır.",
      "footer_note": "MIT Lisansı — gmaps-favorites-organizer katkıcıları",
      "footer_demo": "Demo"
    },
    "es": {
      "dir": "ltr",
      "native": "Español",
      "skip_to_content": "Ir al contenido",
      "theme_dark": "Oscuro",
      "theme_light": "Claro",
      "hero_title": "Ordena tus lugares guardados de Google Maps en listas útiles.",
      "hero_lead": "Lee tu archivo de Google Takeout y agrupa cientos de lugares guardados en listas como fideos, café y museos, cada uno con una nota breve.",
      "cta_demo": "Probar la demo",
      "cta_github": "GitHub",
      "demo_title": "Demo en vivo",
      "demo_open": "Abrir a pantalla completa",
      "steps_title": "Cómo usarlo",
      "step1_title": "Descarga tus lugares desde Google Takeout",
      "step1_body": "Abre takeout.google.com, selecciona Guardados (o Maps — tus sitios) y descarga el archivo CSV o GeoJSON.",
      "step2_title": "Instala",
      "step2_body": "Requiere Python 3.10 o superior, sin paquetes externos para la clasificación sin conexión.",
      "step3_title": "Ejecútalo con tu archivo",
      "step3_body": "Pasa tu archivo de Takeout al comando para generar la lista HTML sin conexión, los CSV y el mapa KML.",
      "copy_btn": "Copiar",
      "copied_btn": "Copiado",
      "notes_title": "A tener en cuenta",
      "notes_p1": "Todo se ejecuta en tu ordenador. Tus propias notas nunca se modifican; solo se añaden notas breves donde no hay ninguna.",
      "notes_p2": "Las consultas públicas (--enrich) y la sincronización de listas (sync) son opcionales y usan endpoints no oficiales de Google Maps. La sincronización muestra una vista previa por defecto y solo escribe si pasas --apply.",
      "notes_p3": "No está afiliado con Google. Las traducciones de la interfaz están hechas a máquina y se agradecen correcciones.",
      "footer_note": "Licencia MIT — colaboradores de gmaps-favorites-organizer",
      "footer_demo": "Demo"
    },
    "pt": {
      "dir": "ltr",
      "native": "Português",
      "skip_to_content": "Ir para o conteúdo",
      "theme_dark": "Escuro",
      "theme_light": "Claro",
      "hero_title": "Organize seus lugares salvos do Google Maps em listas úteis.",
      "hero_lead": "Lê seu arquivo do Google Takeout e separa centenas de lugares salvos em listas como lámen, café e museus, cada um com uma nota curta.",
      "cta_demo": "Testar a demo",
      "cta_github": "GitHub",
      "demo_title": "Demo ao vivo",
      "demo_open": "Abrir em tela cheia",
      "steps_title": "Como usar",
      "step1_title": "Baixe seus lugares pelo Google Takeout",
      "step1_body": "Acesse takeout.google.com, marque Salvos (ou Maps — seus lugares) e baixe o arquivo CSV ou GeoJSON.",
      "step2_title": "Instale",
      "step2_body": "Requer Python 3.10 ou superior, sem pacotes de terceiros para a organização offline.",
      "step3_title": "Execute no seu arquivo",
      "step3_body": "Informe seu arquivo do Takeout ao comando para gerar a lista HTML offline, os arquivos CSV e o mapa KML.",
      "copy_btn": "Copiar",
      "copied_btn": "Copiado",
      "notes_title": "Bom saber",
      "notes_p1": "Tudo roda no seu computador. Suas próprias notas nunca são alteradas; notas curtas só são criadas quando o lugar está sem nota.",
      "notes_p2": "Consultas públicas (--enrich) e sincronização de listas (sync) são opcionais e usam endpoints não oficiais do Google Maps. A sincronização apenas simula por padrão e só grava com --apply.",
      "notes_p3": "Não é afiliado ao Google. As traduções da interface são automáticas e correções são bem-vindas.",
      "footer_note": "Licença MIT — colaboradores do gmaps-favorites-organizer",
      "footer_demo": "Demo"
    },
    "fr": {
      "dir": "ltr",
      "native": "Français",
      "skip_to_content": "Aller au contenu",
      "theme_dark": "Sombre",
      "theme_light": "Clair",
      "hero_title": "Triez vos lieux enregistrés Google Maps en listes utiles.",
      "hero_lead": "Lit votre fichier Google Takeout et range des centaines de lieux enregistrés dans des listes comme nouilles, café et musées, chacun avec une courte note.",
      "cta_demo": "Essayer la démo",
      "cta_github": "GitHub",
      "demo_title": "Démo en direct",
      "demo_open": "Ouvrir en plein écran",
      "steps_title": "Comment l'utiliser",
      "step1_title": "Téléchargez vos lieux depuis Google Takeout",
      "step1_body": "Ouvrez takeout.google.com, cochez Enregistrés (ou Maps — vos lieux) et téléchargez le fichier CSV ou GeoJSON.",
      "step2_title": "Installez",
      "step2_body": "Nécessite Python 3.10 ou plus, sans aucune dépendance externe pour le tri hors ligne.",
      "step3_title": "Lancez sur votre fichier",
      "step3_body": "Indiquez votre fichier Takeout à la commande pour produire la liste HTML hors ligne, les CSV et la carte KML.",
      "copy_btn": "Copier",
      "copied_btn": "Copié",
      "notes_title": "À savoir",
      "notes_p1": "Tout tourne sur votre ordinateur. Vos propres notes ne sont jamais modifiées ; une courte note n'est ajoutée que lorsqu'un lieu n'en a pas.",
      "notes_p2": "Les recherches publiques (--enrich) et la synchronisation de listes (sync) sont facultatives et utilisent des points de terminaison non officiels de Google Maps. La synchronisation prévisualise par défaut et n'écrit qu'avec --apply.",
      "notes_p3": "Ce projet n'est pas affilié à Google. Les traductions de l'interface sont automatiques ; les corrections sont bienvenues.",
      "footer_note": "Licence MIT — contributeurs de gmaps-favorites-organizer",
      "footer_demo": "Démo"
    },
    "de": {
      "dir": "ltr",
      "native": "Deutsch",
      "skip_to_content": "Zum Inhalt springen",
      "theme_dark": "Dunkel",
      "theme_light": "Hell",
      "hero_title": "Ordne deine gespeicherten Google-Maps-Orte in brauchbare Listen.",
      "hero_lead": "Liest deine Google-Takeout-Datei und sortiert Hunderte gespeicherte Orte in Listen wie Nudeln, Kaffee und Museen, jeweils mit kurzer Notiz.",
      "cta_demo": "Demo ausprobieren",
      "cta_github": "GitHub",
      "demo_title": "Live-Demo",
      "demo_open": "Vollbild öffnen",
      "steps_title": "So funktioniert es",
      "step1_title": "Gespeicherte Orte bei Google Takeout herunterladen",
      "step1_body": "Öffne takeout.google.com, wähle Gespeichert (oder Maps — meine Orte) und lade die CSV- oder GeoJSON-Datei herunter.",
      "step2_title": "Installieren",
      "step2_body": "Benötigt Python 3.10 oder neuer; für das Offline-Sortieren sind keine externen Pakete nötig.",
      "step3_title": "Auf deinen Export anwenden",
      "step3_body": "Übergib deine Takeout-Datei an den Befehl, um die Offline-HTML-Liste, CSV-Dateien und die KML-Karte zu erzeugen.",
      "copy_btn": "Kopieren",
      "copied_btn": "Kopiert",
      "notes_title": "Gut zu wissen",
      "notes_p1": "Alles läuft lokal auf deinem Rechner. Deine eigenen Notizen werden nie verändert; kurze Notizen entstehen nur dort, wo keine vorhanden sind.",
      "notes_p2": "Öffentliche Abfragen (--enrich) und die Listensynchronisation (sync) sind optional und nutzen inoffizielle Google-Maps-Endpunkte. Sync zeigt standardmäßig nur eine Vorschau und schreibt erst mit --apply.",
      "notes_p3": "Nicht mit Google verbunden. Die Übersetzungen der Oberfläche wurden maschinell erstellt; Korrekturen sind willkommen.",
      "footer_note": "MIT-Lizenz — Mitwirkende von gmaps-favorites-organizer",
      "footer_demo": "Demo"
    },
    "it": {
      "dir": "ltr",
      "native": "Italiano",
      "skip_to_content": "Vai al contenuto",
      "theme_dark": "Scuro",
      "theme_light": "Chiaro",
      "hero_title": "Ordina i tuoi luoghi salvati di Google Maps in liste utili.",
      "hero_lead": "Legge il tuo file di Google Takeout e raggruppa centinaia di luoghi salvati in liste come noodle, caffè e musei, ciascuno con una breve nota.",
      "cta_demo": "Prova la demo",
      "cta_github": "GitHub",
      "demo_title": "Demo dal vivo",
      "demo_open": "Apri a schermo intero",
      "steps_title": "Come usarlo",
      "step1_title": "Scarica i tuoi luoghi da Google Takeout",
      "step1_body": "Apri takeout.google.com, seleziona Salvati (o Maps — i tuoi luoghi) e scarica il file CSV o GeoJSON.",
      "step2_title": "Installa",
      "step2_body": "Richiede Python 3.10 o successivo, senza pacchetti esterni per l'ordinamento offline.",
      "step3_title": "Eseguilo sul tuo file",
      "step3_body": "Passa il file Takeout al comando per generare la lista HTML offline, i file CSV e la mappa KML.",
      "copy_btn": "Copia",
      "copied_btn": "Copiato",
      "notes_title": "Cose da sapere",
      "notes_p1": "Tutto gira sul tuo computer. Le tue note personali non vengono mai toccate; una nota breve viene aggiunta solo dove manca.",
      "notes_p2": "Le ricerche pubbliche (--enrich) e la sincronizzazione delle liste (sync) sono opzionali e usano endpoint non ufficiali di Google Maps. La sincronizzazione mostra un'anteprima per impostazione predefinita e scrive solo con --apply.",
      "notes_p3": "Non affiliato a Google. Le traduzioni dell'interfaccia sono automatiche e le correzioni sono benvenute.",
      "footer_note": "Licenza MIT — contributori di gmaps-favorites-organizer",
      "footer_demo": "Demo"
    },
    "ru": {
      "dir": "ltr",
      "native": "Русский",
      "skip_to_content": "Перейти к содержимому",
      "theme_dark": "Тёмная",
      "theme_light": "Светлая",
      "hero_title": "Разберите сохранённые места Google Карт по удобным спискам.",
      "hero_lead": "Читает файл Google Takeout и раскладывает сотни сохранённых мест по спискам вроде лапши, кофе и музеев, добавляя короткую заметку.",
      "cta_demo": "Открыть демо",
      "cta_github": "GitHub",
      "demo_title": "Живое демо",
      "demo_open": "На весь экран",
      "steps_title": "Как пользоваться",
      "step1_title": "Скачайте сохранённые места из Google Takeout",
      "step1_body": "Откройте takeout.google.com, выберите «Сохранённые» (или «Карты — ваши места») и скачайте CSV или GeoJSON.",
      "step2_title": "Установите",
      "step2_body": "Нужен Python 3.10 или новее; сторонние пакеты для офлайн-сортировки не требуются.",
      "step3_title": "Запустите на вашем файле",
      "step3_body": "Передайте файл Takeout в команду, чтобы получить офлайн HTML-список, CSV и карту KML.",
      "copy_btn": "Копировать",
      "copied_btn": "Скопировано",
      "notes_title": "Полезно знать",
      "notes_p1": "Всё работает на вашем компьютере. Ваши собственные заметки не меняются; короткие заметки добавляются только там, где их нет.",
      "notes_p2": "Публичные запросы (--enrich) и синхронизация списков (sync) необязательны и используют неофициальные конечные точки Google Карт. Синхронизация по умолчанию показывает предпросмотр и записывает только с флагом --apply.",
      "notes_p3": "Проект не связан с Google. Переводы интерфейса выполнены машинно — исправления приветствуются.",
      "footer_note": "Лицензия MIT — участники gmaps-favorites-organizer",
      "footer_demo": "Демо"
    },
    "ar": {
      "dir": "rtl",
      "native": "العربية",
      "skip_to_content": "الانتقال إلى المحتوى",
      "theme_dark": "داكن",
      "theme_light": "فاتح",
      "hero_title": "رتّب أماكنك المحفوظة في خرائط جوجل ضمن قوائم سهلة الاستخدام.",
      "hero_lead": "يقرأ ملف Google Takeout ويوزّع مئات الأماكن المحفوظة في قوائم مثل النودلز والقهوة والمتاحف، مع ملاحظة قصيرة لكل مكان.",
      "cta_demo": "جرّب العرض",
      "cta_github": "GitHub",
      "demo_title": "عرض مباشر",
      "demo_open": "فتح بملء الشاشة",
      "steps_title": "طريقة الاستخدام",
      "step1_title": "نزّل أماكنك المحفوظة من Google Takeout",
      "step1_body": "افتح takeout.google.com، واختر الأماكن المحفوظة (Saved أو Maps)، ثم نزّل ملف CSV أو GeoJSON.",
      "step2_title": "التثبيت",
      "step2_body": "يتطلب Python 3.10 أو أحدث، دون أي حزم خارجية للفرز المحلي.",
      "step3_title": "التشغيل على ملفك",
      "step3_body": "مرّر ملف Takeout إلى الأمر لإنشاء قائمة HTML دون إنترنت وملفات CSV وخريطة KML.",
      "copy_btn": "نسخ",
      "copied_btn": "تم النسخ",
      "notes_title": "معلومات مهمة",
      "notes_p1": "يعمل كل شيء على جهازك. لا تتغير ملاحظاتك الشخصية أبداً؛ تُضاف الملاحظات القصيرة فقط للأماكن التي بلا ملاحظة.",
      "notes_p2": "البحث العام (--enrich) ومزامنة قوائم خرائط جوجل (sync) اختياريان ويستخدمان نقاط نهاية غير رسمية. المزامنة تعرض معاينة افتراضياً ولا تكتب إلا عند تمرير --apply.",
      "notes_p3": "هذا المشروع غير تابع لشركة Google. ترجمات الواجهة آلية ونرحّب بأي تصحيحات.",
      "footer_note": "رخصة MIT — مساهمو gmaps-favorites-organizer",
      "footer_demo": "العرض"
    },
    "hi": {
      "dir": "ltr",
      "native": "हिन्दी",
      "skip_to_content": "मुख्य सामग्री पर जाएँ",
      "theme_dark": "डार्क",
      "theme_light": "लाइट",
      "hero_title": "अपने सेव किए गए Google Maps स्थानों को उपयोगी सूचियों में बाँटें।",
      "hero_lead": "आपकी Google Takeout फ़ाइल पढ़ता है और सैकड़ों स्थानों को नूडल्स, कॉफ़ी और संग्रहालय जैसी सूचियों में छोटे नोट के साथ सजाता है।",
      "cta_demo": "डेमो आज़माएँ",
      "cta_github": "GitHub",
      "demo_title": "लाइव डेमो",
      "demo_open": "पूरी स्क्रीन में खोलें",
      "steps_title": "उपयोग कैसे करें",
      "step1_title": "Google Takeout से अपने सेव किए गए स्थान डाउनलोड करें",
      "step1_body": "takeout.google.com खोलें, Saved (या Maps — your places) चुनें और CSV या GeoJSON फ़ाइल डाउनलोड करें।",
      "step2_title": "इंस्टॉल करें",
      "step2_body": "Python 3.10 या नया संस्करण चाहिए; ऑफ़लाइन वर्गीकरण के लिए किसी बाहरी पैकेज की ज़रूरत नहीं है।",
      "step3_title": "अपनी फ़ाइल पर चलाएँ",
      "step3_body": "ऑफ़लाइन HTML सूची, CSV फ़ाइलें और KML मानचित्र बनाने के लिए अपनी Takeout फ़ाइल के साथ कमांड चलाएँ।",
      "copy_btn": "कॉपी",
      "copied_btn": "कॉपी हुआ",
      "notes_title": "जानने योग्य बातें",
      "notes_p1": "सब कुछ आपके कंप्यूटर पर चलता है। आपके अपने नोट कभी नहीं बदले जाते; छोटे नोट केवल वहीं जोड़े जाते हैं जहाँ नोट खाली हों।",
      "notes_p2": "सार्वजनिक लुकअप (--enrich) और Google Maps सूची सिंक (sync) वैकल्पिक हैं और अनौपचारिक Google एंडपॉइंट का उपयोग करते हैं। सिंक डिफ़ॉल्ट रूप से केवल प्रीव्यू दिखाता है और --apply देने पर ही लिखता है।",
      "notes_p3": "यह प्रोजेक्ट Google से संबद्ध नहीं है। इंटरफ़ेस अनुवाद मशीन-निर्मित हैं और सुधारों का स्वागत है।",
      "footer_note": "MIT लाइसेंस — gmaps-favorites-organizer योगदानकर्ता",
      "footer_demo": "डेमो"
    },
    "id": {
      "dir": "ltr",
      "native": "Bahasa Indonesia",
      "skip_to_content": "Lewati ke konten",
      "theme_dark": "Gelap",
      "theme_light": "Terang",
      "hero_title": "Rapikan tempat tersimpan Google Maps ke daftar yang mudah dipakai.",
      "hero_lead": "Membaca berkas Google Takeout Anda lalu mengelompokkan ratusan tempat tersimpan ke daftar seperti mi, kopi, dan museum, masing-masing dengan catatan singkat.",
      "cta_demo": "Coba demo",
      "cta_github": "GitHub",
      "demo_title": "Demo langsung",
      "demo_open": "Buka layar penuh",
      "steps_title": "Cara menggunakan",
      "step1_title": "Unduh tempat tersimpan dari Google Takeout",
      "step1_body": "Buka takeout.google.com, pilih Tersimpan (atau Maps — tempat Anda), lalu unduh berkas CSV atau GeoJSON.",
      "step2_title": "Pasang",
      "step2_body": "Memerlukan Python 3.10 atau lebih baru, tanpa paket pihak ketiga untuk penyortiran luring.",
      "step3_title": "Jalankan pada berkas Anda",
      "step3_body": "Arahkan perintah ke berkas Takeout Anda untuk membuat daftar HTML luring, berkas CSV, dan peta KML.",
      "copy_btn": "Salin",
      "copied_btn": "Disalin",
      "notes_title": "Perlu diketahui",
      "notes_p1": "Semuanya berjalan di komputer Anda. Catatan Anda sendiri tidak pernah diubah; catatan singkat hanya ditambahkan bila tempat belum memiliki catatan.",
      "notes_p2": "Pencarian publik (--enrich) dan sinkronisasi daftar (sync) bersifat opsional dan memakai endpoint Google Maps tidak resmi. Sinkronisasi hanya pratinjau secara bawaan dan baru menulis bila Anda menambahkan --apply.",
      "notes_p3": "Tidak berafiliasi dengan Google. Terjemahan antarmuka dibuat mesin; koreksi selalu diterima.",
      "footer_note": "Lisensi MIT — kontributor gmaps-favorites-organizer",
      "footer_demo": "Demo"
    },
    "ja": {
      "dir": "ltr",
      "native": "日本語",
      "skip_to_content": "本文へ移動",
      "theme_dark": "ダーク",
      "theme_light": "ライト",
      "hero_title": "Googleマップの保存済みスポットを使えるリストに整理。",
      "hero_lead": "Google Takeoutのファイルを読み込み、何百もの保存場所を麺類・コーヒー・美術館などのリストに分けて短いメモを付けます。",
      "cta_demo": "デモを試す",
      "cta_github": "GitHub",
      "demo_title": "ライブデモ",
      "demo_open": "全画面で開く",
      "steps_title": "使い方",
      "step1_title": "Google Takeoutから保存済みの場所をダウンロード",
      "step1_body": "takeout.google.com を開き、「保存済み」（またはマップの場所）を選んで CSV か GeoJSON をダウンロードします。",
      "step2_title": "インストール",
      "step2_body": "Python 3.10以降が必要です。オフライン分類に追加パッケージは不要です。",
      "step3_title": "エクスポートに対して実行",
      "step3_body": "Takeoutファイルを指定して実行すると、オフラインHTML一覧、CSV、KMLマップが出力されます。",
      "copy_btn": "コピー",
      "copied_btn": "コピー完了",
      "notes_title": "知っておきたいこと",
      "notes_p1": "すべてお使いのパソコン上で動作します。ご自身のメモは一切変更されず、メモが空の場所にだけ短い説明が付きます。",
      "notes_p2": "公開情報の取得（--enrich）とリスト同期（sync）は任意機能で、非公式のGoogleマップエンドポイントを使います。同期は既定でプレビューのみ行い、--apply を付けたときだけ書き込みます。",
      "notes_p3": "Googleとは無関係です。UI翻訳は機械翻訳のため、修正提案を歓迎します。",
      "footer_note": "MITライセンス — gmaps-favorites-organizer コントリビューター",
      "footer_demo": "デモ"
    },
    "ko": {
      "dir": "ltr",
      "native": "한국어",
      "skip_to_content": "본문으로 이동",
      "theme_dark": "다크",
      "theme_light": "라이트",
      "hero_title": "저장해 둔 Google 지도 장소를 쓸모 있는 목록으로 정리하세요.",
      "hero_lead": "Google Takeout 파일을 읽어 수백 개의 저장 장소를 면 요리, 커피, 박물관 같은 목록으로 나누고 짧은 메모를 붙입니다.",
      "cta_demo": "데모 보기",
      "cta_github": "GitHub",
      "demo_title": "라이브 데모",
      "demo_open": "전체 화면으로 열기",
      "steps_title": "사용 방법",
      "step1_title": "Google Takeout에서 저장한 장소 내려받기",
      "step1_body": "takeout.google.com에서 저장됨(또는 지도 — 내 장소)을 선택해 CSV 또는 GeoJSON 파일을 받습니다.",
      "step2_title": "설치",
      "step2_body": "Python 3.10 이상이 필요하며, 오프라인 분류에는 외부 패키지가 필요 없습니다.",
      "step3_title": "내보낸 파일에 실행",
      "step3_body": "Takeout 파일을 지정해 실행하면 오프라인 HTML 목록, CSV 파일, KML 지도가 생성됩니다.",
      "copy_btn": "복사",
      "copied_btn": "복사됨",
      "notes_title": "알아둘 점",
      "notes_p1": "모든 작업은 내 컴퓨터에서 실행됩니다. 직접 쓴 메모는 절대 바뀌지 않으며, 메모가 비어 있는 곳에만 짧은 메모가 추가됩니다.",
      "notes_p2": "공개 정보 조회(--enrich)와 Google 지도 목록 동기화(sync)는 선택 기능이며 비공식 Google 엔드포인트를 사용합니다. 동기화는 기본값이 미리보기이며 --apply를 줄 때만 반영합니다.",
      "notes_p3": "Google과 제휴되어 있지 않습니다. 인터페이스 번역은 기계 번역이며 교정을 환영합니다.",
      "footer_note": "MIT 라이선스 — gmaps-favorites-organizer 기여자",
      "footer_demo": "데모"
    },
    "zh-Hans": {
      "dir": "ltr",
      "native": "简体中文",
      "skip_to_content": "跳至正文",
      "theme_dark": "深色",
      "theme_light": "浅色",
      "hero_title": "把 Google 地图里保存的地点整理成好用的清单。",
      "hero_lead": "读取你的 Google Takeout 导出文件，将几百个收藏地点分门别类到面食、咖啡、博物馆等清单，并附上简短备注。",
      "cta_demo": "试用演示",
      "cta_github": "GitHub",
      "demo_title": "在线演示",
      "demo_open": "全屏打开",
      "steps_title": "使用方法",
      "step1_title": "从 Google Takeout 下载已保存的地点",
      "step1_body": "打开 takeout.google.com，勾选“已保存”（或地图中的地点），下载 CSV 或 GeoJSON 文件。",
      "step2_title": "安装",
      "step2_body": "需要 Python 3.10 或更高版本；离线整理不需要安装任何第三方依赖。",
      "step3_title": "运行命令",
      "step3_body": "将命令指向你的 Takeout 文件，即可生成离线 HTML 清单、CSV 文件和 KML 地图。",
      "copy_btn": "复制",
      "copied_btn": "已复制",
      "notes_title": "使用须知",
      "notes_p1": "所有处理都在你的电脑上完成。你自己写过的备注永远不会被修改，只会为没有备注的地点补充简短说明。",
      "notes_p2": "公开信息补充（--enrich）与清单同步（sync）均为可选功能，使用非官方 Google 地图接口。同步默认仅预览变更，只有在传入 --apply 时才会写入。",
      "notes_p3": "本项目与 Google 无关。界面翻译由机器生成，欢迎母语者指正。",
      "footer_note": "MIT 许可证 — gmaps-favorites-organizer 贡献者",
      "footer_demo": "演示"
    },
    "sw": {
      "dir": "ltr",
      "native": "Kiswahili",
      "skip_to_content": "Ruka hadi maudhui",
      "theme_dark": "Giza",
      "theme_light": "Mwanga",
      "hero_title": "Panga maeneo yako ya Google Maps kwenye orodha zinazofaa kutumika.",
      "hero_lead": "Husoma faili yako ya Google Takeout na kugawanya mamia ya maeneo kwenye orodha kama tambi, kahawa, na makumbusho, kila moja na maelezo mafupi.",
      "cta_demo": "Jaribu onyesho",
      "cta_github": "GitHub",
      "demo_title": "Onyesho la moja kwa moja",
      "demo_open": "Fungua skrini nzima",
      "steps_title": "Jinsi ya kutumia",
      "step1_title": "Pakua maeneo yako kutoka Google Takeout",
      "step1_body": "Fungua takeout.google.com, chagua Yaliyohifadhiwa (au Maps — maeneo yako), kisha pakua faili ya CSV au GeoJSON.",
      "step2_title": "Sakinisha",
      "step2_body": "Inahitaji Python 3.10 au mpya zaidi, bila vifurushi vya nje kwa upangaji wa nje ya mtandao.",
      "step3_title": "Endesha kwenye faili yako",
      "step3_body": "Elekeza amri kwenye faili yako ya Takeout ili kutengeneza orodha ya HTML, faili za CSV, na ramani ya KML.",
      "copy_btn": "Nakili",
      "copied_btn": "Imenakiliwa",
      "notes_title": "Vya kufahamu",
      "notes_p1": "Kila kitu hufanya kazi kwenye kompyuta yako. Maelezo yako binafsi hayabadilishwi kamwe; maelezo mafupi huongezwa tu pale ambapo hakuna.",
      "notes_p2": "Utafutaji wa taarifa za umma (--enrich) na usawazishaji wa orodha (sync) ni vya hiari na hutumia miisho isiyo rasmi ya Google Maps. Usawazishaji huonyesha hakikisho kwa chaguo-msingi na huandika tu ukiongeza --apply.",
      "notes_p3": "Mradi huu hauhusiani na Google. Tafsiri za kiolesura zimefanywa kwa mashine; marekebisho yanakaribishwa.",
      "footer_note": "Leseni ya MIT — wachangiaji wa gmaps-favorites-organizer",
      "footer_demo": "Onyesho"
    }
  };

  let currentLang = "en";
  let currentTheme = "light";

  const langSelect = document.getElementById("siteLang");
  const themeBtn = document.getElementById("siteTheme");
  const copyBtn = document.getElementById("copyCmdBtn");
  const cmdBlock = document.getElementById("quickStartCmd");
  const demoFrame = document.querySelector(".demo-iframe");
  let lastFrameSrc = "";

  function syncDemoFrame() {
    if (!demoFrame) return;
    const nextSrc = "./demo.html?lang=" + encodeURIComponent(currentLang) + "&theme=" + encodeURIComponent(currentTheme);
    if (nextSrc !== lastFrameSrc) {
      lastFrameSrc = nextSrc;
      demoFrame.src = nextSrc;
    }
  }

  function own(obj, key) {
    return obj != null && Object.prototype.hasOwnProperty.call(obj, key) ? obj[key] : undefined;
  }

  function t(key) {
    const bundle = own(COPY, currentLang) || COPY.en;
    return own(bundle, key) || own(COPY.en, key) || key;
  }

  function applyLang(code) {
    currentLang = own(COPY, code) ? code : "en";
    const bundle = own(COPY, currentLang) || COPY.en;
    const dir = (bundle && own(bundle, "dir")) || "ltr";
    document.documentElement.lang = currentLang;
    document.documentElement.dir = dir;
    if (langSelect) {
      langSelect.value = currentLang;
    }

    document.querySelectorAll("[data-i18n]").forEach(node => {
      const k = node.getAttribute("data-i18n");
      if (k) node.textContent = t(k);
    });
    applyTheme();
  }

  function applyTheme() {
    document.documentElement.setAttribute("data-theme", currentTheme);
    if (themeBtn) {
      themeBtn.textContent = currentTheme === "dark" ? t("theme_light") : t("theme_dark");
    }
  }

  function readQueryParams() {
    const params = new URLSearchParams(window.location.search || "");
    const qLang = params.get("lang");
    const qTheme = params.get("theme");
    return { qLang, qTheme };
  }

  const { qLang, qTheme } = readQueryParams();

  if (langSelect) {
    langSelect.textContent = "";
    Object.keys(COPY).forEach(code => {
      const opt = document.createElement("option");
      opt.value = code;
      opt.textContent = COPY[code].native + " (" + code + ")";
      if (code === currentLang) opt.selected = true;
      langSelect.appendChild(opt);
    });
    langSelect.addEventListener("change", () => {
      applyLang(langSelect.value);
      syncDemoFrame();
    });
  }

  if (themeBtn) {
    let saved = null;
    try { saved = window.localStorage.getItem("gmaps-site-theme"); } catch (_) {}
    if (qTheme === "dark" || qTheme === "light") {
      currentTheme = qTheme;
    } else if (saved === "dark" || saved === "light") {
      currentTheme = saved;
    } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      currentTheme = "dark";
    }
    themeBtn.addEventListener("click", () => {
      currentTheme = currentTheme === "dark" ? "light" : "dark";
      try { window.localStorage.setItem("gmaps-site-theme", currentTheme); } catch (_) {}
      applyTheme();
      syncDemoFrame();
    });
  }

  if (copyBtn && cmdBlock) {
    copyBtn.addEventListener("click", () => {
      const text = cmdBlock.textContent || "";
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(() => {
          copyBtn.textContent = t("copied_btn");
          window.setTimeout(() => { copyBtn.textContent = t("copy_btn"); }, 1800);
        }).catch(() => {});
      }
    });
  }

  applyLang(qLang && own(COPY, qLang) ? qLang : "en");
  if (qLang || qTheme || currentTheme === "dark") {
    syncDemoFrame();
  }
})();
