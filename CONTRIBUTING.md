# Katkıda bulunma

Katkılar memnuniyetle karşılanır. Lütfen şunlara dikkat edin:

1. **Güvenlik açıklarını herkese açık "issue" olarak bildirmeyin.** [SECURITY.md](SECURITY.md)'deki gizli bildirim yolunu kullanın.
2. Değişiklikten önce testleri çalıştırın: `python -m pytest -q` (ekransız ortamda `QT_QPA_PLATFORM=offscreen`).
3. Yeni bir ağ bağlantısı, klavye/fare dinleme ya da veri toplama ekleyen değişiklikler varsayılan olarak **kapalı** gelmeli,
   açık rıza istemeli ve SECURITY.md'ye yazılmalıdır.
4. Pano içeriği, tuşlar ya da çeviri metni günlüklere yazılmaz.
5. Bağımlılık eklerken sürümü sabitleyin (`requirements.txt`) ve neden gerektiğini açıklayın.
6. Arayüz metinleri Türkçedir ve "sen" hitabı kullanılır.

Katkınız MIT lisansıyla yayımlanır.
