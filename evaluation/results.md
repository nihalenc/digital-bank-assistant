# Evaluation results

Model: `gemini-3.5-flash-lite`. Date: 2027-01-01. Questions asked: 50 of 50.

| Question type | Correct answer | Right tools | Right source cited |
|---|---|---|---|
| Database | 18/20 | 20/20 | - |
| Documents | 12/14 | 14/14 | 14/14 |
| Both | 8/8 | 8/8 | 8/8 |
| No answer | 7/8 | - | - |
| **Total** | **45/50** | 42/42 | 22/22 |

Model requests per question: 2.2 on average. Median response time: 2.6 seconds.

## Document search

Is the section with the answer first, and is it among the five sections the model reads?

| Method | First | In the first five |
|---|---|---|
| Words only (BM25) | 14/22 | 18/22 |
| Words and meaning | 16/22 | 20/22 |

## Answers to look at

**10. Bütün kredi kartlarının toplam borcu ne kadar?** (wrong answer)

- Answer: Bütün aktif kredi kartlarının toplam borcu 1.634.063,61 TL'dir.
- Reference: 1660926.73
- SQL: `SELECT SUM(guncel_borc) AS toplam_borc FROM kartlar WHERE kart_turu = 'Kredi Kartı' AND durum = 'Aktif' LIMIT 101`

**15. Müşterilerin yüzde kaçının kredi kartı var?** (wrong answer)

- Answer: Müşterilerin yüzde 52,00'sinin aktif kredi kartı bulunmaktadır.
- Reference: 52.8000000000000000
- SQL: `SELECT ROUND( CAST(100.0 * COUNT(DISTINCT k.musteri_id) / ( SELECT COUNT(*) FROM musteriler ) AS DECIMAL), 2 ) AS yuzde FROM kartlar AS k WHERE k.kart_turu = 'Kredi Kartı' AND k.durum = 'Aktif' LIMIT 101`

**22. Premium müşteriler kredi kartı yıllık ücreti ödüyor mu?** (wrong answer)

- Answer: Premium müşteriler kredi kartı yıllık ücreti ödememektedir [1].
- Cited: Ücret Tarifesi, sayfa 2, 5. Kart ücretleri

**27. Market alışverişimi parça parça ödeyebilir miyim?** (wrong answer)

- Answer: Market harcamaları bankamız kuralları gereği taksitlendirilememektedir [1].
- Cited: Kart Koşulları, sayfa 2, 12. Taksitli alışveriş

**36. Standart müşterilerin aktif kredi kartlarından bir yılda toplam ne kadar yıllık kart ücreti alınır?** (number not found in the tool results)

- Answer: Standart müşterilerin aktif kredi kartlarından bir yılda toplam 96.600,00 TL yıllık kart ücreti alınır [1].
- Reference: 96600
- Cited: Ücret Tarifesi, sayfa 2, 5. Kart ücretleri
- SQL: `SELECT COUNT(*) AS aktif_kredi_karti_sayisi FROM kartlar AS k JOIN musteriler AS m ON m.musteri_id = k.musteri_id WHERE m.segment = 'Standart' AND k.kart_turu = 'Kredi Kartı' AND k.durum = 'Aktif' LIMIT 101`

**45. Kartla alışverişte yüzde kaç puan kazanılıyor?** (wrong answer)

- Answer: Kartla alışverişte puan kazanılmasına dair bankanın belgelerinde herhangi bir bilgi bulunmamaktadır.
