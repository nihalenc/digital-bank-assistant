-- Tables of the fictional bank. Names, values and comments are Turkish because
-- users ask in Turkish and the assistant reads the comments to understand the data.

CREATE SCHEMA bank;
SET LOCAL search_path = bank;

CREATE TABLE musteriler (
    musteri_id    integer PRIMARY KEY,
    ad            text NOT NULL,
    soyad         text NOT NULL,
    dogum_tarihi  date NOT NULL,
    sehir         text NOT NULL,
    segment       text NOT NULL CHECK (segment IN ('Standart', 'Premium', 'Genç')),
    kayit_tarihi  date NOT NULL
);

CREATE TABLE hesaplar (
    hesap_id        integer PRIMARY KEY,
    musteri_id      integer NOT NULL REFERENCES musteriler,
    hesap_turu      text NOT NULL CHECK (hesap_turu IN ('Vadesiz', 'Vadeli', 'Döviz')),
    para_birimi     text NOT NULL CHECK (para_birimi IN ('TRY', 'USD', 'EUR')),
    bakiye          numeric(14, 2) NOT NULL CHECK (bakiye >= 0),
    durum           text NOT NULL CHECK (durum IN ('Aktif', 'Kapalı')),
    acilis_tarihi   date NOT NULL,
    kapanis_tarihi  date,
    CHECK ((durum = 'Kapalı') = (kapanis_tarihi IS NOT NULL))
);

CREATE TABLE kartlar (
    kart_id         integer PRIMARY KEY,
    musteri_id      integer NOT NULL REFERENCES musteriler,
    hesap_id        integer REFERENCES hesaplar,
    kart_turu       text NOT NULL CHECK (kart_turu IN ('Banka Kartı', 'Kredi Kartı')),
    kart_limiti     numeric(14, 2),
    guncel_borc     numeric(14, 2),
    durum           text NOT NULL CHECK (durum IN ('Aktif', 'Bloke', 'İptal')),
    verilis_nedeni  text NOT NULL
        CHECK (verilis_nedeni IN ('İlk kart', 'Kayıp veya çalıntı', 'Hasarlı kart')),
    verilis_tarihi  date NOT NULL,
    CHECK ((kart_turu = 'Banka Kartı') = (hesap_id IS NOT NULL)),
    CHECK ((kart_turu = 'Kredi Kartı') = (kart_limiti IS NOT NULL AND guncel_borc IS NOT NULL))
);

CREATE TABLE islemler (
    islem_id      integer PRIMARY KEY,
    hesap_id      integer REFERENCES hesaplar,
    kart_id       integer REFERENCES kartlar,
    islem_zamani  timestamp NOT NULL,
    islem_turu    text NOT NULL CHECK (islem_turu IN (
        'Maaş', 'Gelen transfer', 'Giden transfer', 'Hesaplar arası transfer', 'Nakit çekme',
        'Kart harcaması', 'Fatura ödemesi', 'Kredi kartı ödemesi')),
    kategori      text,
    yon           text NOT NULL CHECK (yon IN ('Giriş', 'Çıkış')),
    tutar         numeric(14, 2) NOT NULL CHECK (tutar > 0),
    para_birimi   text NOT NULL CHECK (para_birimi IN ('TRY', 'USD', 'EUR')),
    durum         text NOT NULL CHECK (durum IN ('Başarılı', 'Başarısız')),
    CHECK (hesap_id IS NOT NULL OR kart_id IS NOT NULL)
);

CREATE INDEX ON hesaplar (musteri_id);
CREATE INDEX ON kartlar (musteri_id);
CREATE INDEX ON islemler (hesap_id);
CREATE INDEX ON islemler (kart_id);
CREATE INDEX ON islemler (islem_zamani);

COMMENT ON TABLE musteriler IS 'Bankanın bireysel müşterileri. Her satır bir müşteri.';
COMMENT ON COLUMN musteriler.segment IS 'Müşteri grubu: Standart, Premium veya Genç (kayıtta 26 yaşından küçük).';
COMMENT ON COLUMN musteriler.kayit_tarihi IS 'Müşterinin bankaya katıldığı gün.';

COMMENT ON TABLE hesaplar IS 'Müşterilerin hesapları. Bir müşterinin birden çok hesabı olabilir.';
COMMENT ON COLUMN hesaplar.hesap_turu IS 'Vadesiz (günlük kullanım, TRY), Vadeli (birikim, TRY) veya Döviz (USD ya da EUR).';
COMMENT ON COLUMN hesaplar.bakiye IS 'Güncel bakiye, hesabın kendi para biriminde. Farklı para birimleri birlikte toplanmamalı.';
COMMENT ON COLUMN hesaplar.kapanis_tarihi IS 'Yalnızca kapalı hesaplarda dolu.';

COMMENT ON TABLE kartlar IS 'Banka ve kredi kartları. Yenilenen kart yeni bir satırdır, eskisi İptal olur.';
COMMENT ON COLUMN kartlar.hesap_id IS 'Banka kartının bağlı olduğu vadesiz hesap. Kredi kartında boştur.';
COMMENT ON COLUMN kartlar.kart_limiti IS 'Kredi kartı limiti (TRY). Banka kartında boştur.';
COMMENT ON COLUMN kartlar.guncel_borc IS 'Kredi kartının güncel borcu (TRY). Banka kartında boştur.';
COMMENT ON COLUMN kartlar.verilis_nedeni IS 'İlk kart dışındaki değerler kartın yenilendiğini gösterir.';

COMMENT ON TABLE islemler IS 'Hesap ve kart hareketleri. Başarısız denemeler de kayıtlıdır.';
COMMENT ON COLUMN islemler.hesap_id IS 'Bakiyesi etkilenen hesap. Kredi kartı harcamasında boştur.';
COMMENT ON COLUMN islemler.kart_id IS 'Harcamada kullanılan kart. Kredi kartı ödemesinde borcu ödenen kart.';
COMMENT ON COLUMN islemler.islem_zamani IS 'Türkiye saatiyle işlem zamanı.';
COMMENT ON COLUMN islemler.islem_turu IS 'Hesaplar arası transfer müşterinin kendi hesapları arasındadır ve iki satır oluşturur.';
COMMENT ON COLUMN islemler.kategori IS 'Kart harcamasında harcama alanı, fatura ödemesinde fatura türü. Diğer işlemlerde boştur.';
COMMENT ON COLUMN islemler.yon IS 'Giriş: müşteriye gelen para. Çıkış: müşteriden çıkan para.';
COMMENT ON COLUMN islemler.tutar IS 'Her zaman pozitif, para_birimi sütunundaki birimde.';
COMMENT ON COLUMN islemler.durum IS 'Başarısız işlemler (yetersiz bakiye veya limit) para hareketi oluşturmaz, toplamlara katılmamalı.';
