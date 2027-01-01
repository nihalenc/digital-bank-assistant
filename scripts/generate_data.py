"""Generate the synthetic bank data. Pure Python: no database needed.

The same seed always gives the same rows, so evaluation answers stay valid
after the database is rebuilt. Amounts are integers in kuruş (1/100) while
simulating, to avoid floating-point rounding, and become Decimal at the end.
"""

import calendar
import math
import random
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import NamedTuple

from bank_assistant.config import DATA_DATE

SEED = 42
CUSTOMER_COUNT = 500
# The fictional bank opens on this day, so every balance has a complete history.
FIRST_DATE = date(2025, 1, 2)

FEMALE_NAMES = (
    "Zeynep Elif Ayşe Merve Esra Büşra Selin Derya Gizem Ebru Seda Pınar Aslı Ceren "
    "Damla Melis Hande Tuğba Nazlı Sevgi Fatma Emine Hatice Yasemin Gül"
).split()
MALE_NAMES = (
    "Mehmet Mustafa Ahmet Ali Emre Burak Can Kerem Murat Serkan Onur Tolga Barış Cem "
    "Deniz Hakan Kaan Umut Volkan Yusuf İbrahim Hasan Oğuz Selim Tuna"
).split()
SURNAMES = (
    "Yılmaz Kaya Demir Çelik Şahin Yıldız Yıldırım Öztürk Aydın Özdemir Arslan Doğan "
    "Kılıç Aslan Çetin Kara Koç Kurt Özkan Şimşek Polat Korkmaz Erdoğan Güneş Aksoy "
    "Taş Bulut Keskin Turan Ateş Güler Yavuz Bozkurt Işık Uçar"
).split()
CITIES = {
    "İstanbul": 34, "Ankara": 15, "İzmir": 12, "Bursa": 8, "Antalya": 7, "Kocaeli": 5,
    "Adana": 5, "Konya": 4, "Gaziantep": 4, "Eskişehir": 3, "Trabzon": 2, "Diyarbakır": 1,
}

# category: (relative frequency, typical amount in TRY)
SPENDING = {
    "Market": (30, 650), "Restoran ve kafe": (22, 480), "Ulaşım": (14, 160),
    "Akaryakıt": (8, 1700), "Giyim": (7, 1600), "Sağlık": (6, 750), "Eğlence": (6, 380),
    "Elektronik": (3, 5200), "Eğitim": (2, 1500), "Seyahat": (2, 6500),
}
# (category, month): how many times more often than usual
SEASONS = {
    ("Seyahat", 6): 2.5, ("Seyahat", 7): 3.5, ("Seyahat", 8): 3.0, ("Eğitim", 9): 4.0,
    ("Giyim", 11): 2.0, ("Elektronik", 11): 2.5,
}
BILLS = {"Elektrik": 620, "Su": 280, "Doğal gaz": 780, "İnternet": 480, "Telefon": 390}
MONTHLY_PRICE_GROWTH = 1.02


class Customer(NamedTuple):
    musteri_id: int
    ad: str
    soyad: str
    dogum_tarihi: date
    sehir: str
    segment: str
    kayit_tarihi: date


class Account(NamedTuple):
    hesap_id: int
    musteri_id: int
    hesap_turu: str
    para_birimi: str
    bakiye: Decimal
    durum: str
    acilis_tarihi: date
    kapanis_tarihi: date | None


class Card(NamedTuple):
    kart_id: int
    musteri_id: int
    hesap_id: int | None
    kart_turu: str
    kart_limiti: Decimal | None
    guncel_borc: Decimal | None
    durum: str
    verilis_nedeni: str
    verilis_tarihi: date


class Transaction(NamedTuple):
    islem_id: int
    hesap_id: int | None
    kart_id: int | None
    islem_zamani: datetime
    islem_turu: str
    kategori: str | None
    yon: str
    tutar: Decimal
    para_birimi: str
    durum: str


class Dataset(NamedTuple):
    musteriler: list[Customer]
    hesaplar: list[Account]
    kartlar: list[Card]
    islemler: list[Transaction]


class Generator:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.customers: list[Customer] = []
        self.accounts: list[dict] = []
        self.cards: list[dict] = []
        self.transactions: list[dict] = []

    # --- small random helpers -------------------------------------------------

    def day_between(self, first: date, last: date) -> date:
        return first + timedelta(days=self.rng.randint(0, (last - first).days))

    def at(self, day: date, first_hour: int = 8, last_hour: int = 22) -> datetime:
        seconds = self.rng.randint(first_hour * 3600, last_hour * 3600 + 3599)
        return datetime(day.year, day.month, day.day) + timedelta(seconds=seconds)

    def amount(self, typical: float, spread: float = 0.5) -> int:
        """Skewed like real spending: many small amounts, a few large ones."""
        return max(500, round(typical * 100 * math.exp(self.rng.gauss(0, spread))))

    def pick(self, weights: dict[str, float]) -> str:
        return self.rng.choices(list(weights), weights=list(weights.values()))[0]

    # --- building blocks --------------------------------------------------------

    def add_account(self, customer: Customer, kind: str, currency: str, opened: date) -> dict:
        account = dict(
            hesap_id=20001 + len(self.accounts), musteri_id=customer.musteri_id,
            hesap_turu=kind, para_birimi=currency, bakiye=0, durum="Aktif",
            acilis_tarihi=opened, kapanis_tarihi=None,
        )
        self.accounts.append(account)
        return account

    def add_card(self, customer: Customer, account: dict | None, issued: date,
                 reason: str = "İlk kart", limit: int | None = None) -> dict:
        card = dict(
            kart_id=50001 + len(self.cards), musteri_id=customer.musteri_id,
            hesap_id=account["hesap_id"] if account else None,
            kart_turu="Banka Kartı" if account else "Kredi Kartı",
            kart_limiti=limit, guncel_borc=None if account else 0,
            durum="Aktif", verilis_nedeni=reason, verilis_tarihi=issued,
        )
        self.cards.append(card)
        return card

    def post(self, when: datetime, kind: str, amount: int, incoming: bool = False,
             account: dict | None = None, card: dict | None = None,
             category: str | None = None) -> bool:
        """Record one transaction; it fails if the balance or card limit is too low."""
        is_credit = card is not None and card["kart_turu"] == "Kredi Kartı"
        ok = True
        if account and not incoming and account["bakiye"] < amount:
            ok = False
        if is_credit and account is None and card["guncel_borc"] + amount > card["kart_limiti"]:
            ok = False
        if ok:
            if account:
                account["bakiye"] += amount if incoming else -amount
            if is_credit:  # Paid from an account: debt falls. Spent: debt grows.
                card["guncel_borc"] += -amount if account else amount
        self.transactions.append(dict(
            hesap_id=account["hesap_id"] if account else None,
            kart_id=card["kart_id"] if card else None,
            islem_zamani=when, islem_turu=kind, kategori=category,
            yon="Giriş" if incoming else "Çıkış", tutar=amount,
            para_birimi=account["para_birimi"] if account else "TRY",
            durum="Başarılı" if ok else "Başarısız",
        ))
        return ok

    # --- one customer's life at the bank ------------------------------------------

    def new_customer(self) -> Customer:
        rng = self.rng
        joined = self.day_between(FIRST_DATE, DATA_DATE - timedelta(days=10))
        age = min(75, max(18, round(rng.gauss(36, 12))))
        born = joined - timedelta(days=age * 365 + age // 4 + rng.randint(1, 360))
        is_young = (joined - born).days < 26 * 365.25
        customer = Customer(
            musteri_id=1001 + len(self.customers),
            ad=rng.choice(rng.choice([FEMALE_NAMES, MALE_NAMES])),
            soyad=rng.choice(SURNAMES), dogum_tarihi=born, sehir=self.pick(CITIES),
            segment="Genç" if is_young else rng.choices(["Standart", "Premium"], [82, 18])[0],
            kayit_tarihi=joined,
        )
        self.customers.append(customer)
        return customer

    def simulate_customer(self) -> None:
        rng = self.rng
        customer = self.new_customer()
        joined = customer.kayit_tarihi
        income = {"Genç": 24_000, "Standart": 46_000, "Premium": 125_000}[customer.segment]
        income *= math.exp(rng.gauss(0, 0.25))

        main = self.add_account(customer, "Vadesiz", "TRY", joined)
        self.debit = self.add_card(customer, main, joined)
        self.credit = self.savings = foreign = None

        # Decide the main dates first, then replay everything in time order.
        events: list[tuple[datetime, int, object]] = []

        def schedule(when: datetime, action) -> None:
            if when.date() <= last_day:
                events.append((when, len(events), action))

        last_day, closes = DATA_DATE, False
        has_credit = rng.random() < 0.55
        if not has_credit and joined < DATA_DATE - timedelta(days=120) and rng.random() < 0.10:
            closes = True
            last_day = self.day_between(joined + timedelta(days=60), DATA_DATE - timedelta(days=5))

        opening = datetime(joined.year, joined.month, joined.day, 9) + timedelta(
            seconds=rng.randint(0, 3599))
        first_deposit = self.amount(income * 0.4)
        schedule(opening, lambda t: self.post(t, "Gelen transfer", first_deposit, True, main))

        if has_credit:
            limit = round(income * rng.uniform(0.8, 2.5) / 1000) * 100_000
            issued = joined + timedelta(days=rng.randint(0, 60))
            if issued <= last_day:
                self.credit = self.add_card(customer, None, issued, limit=limit)
        if rng.random() < 0.35:
            opened = joined + timedelta(days=rng.randint(5, 120))
            if opened <= last_day:
                self.savings = self.add_account(customer, "Vadeli", "TRY", opened)
        if rng.random() < 0.20:
            opened = joined + timedelta(days=rng.randint(5, 150))
            if opened <= last_day:
                currency = rng.choice(["USD", "EUR"])
                foreign = self.add_account(customer, "Döviz", currency, opened)
                start = self.amount(400)
                schedule(self.at(opened, 10),
                         lambda t: self.post(t, "Gelen transfer", start, True, foreign))

        # A lost or damaged debit card is cancelled and replaced by a new row.
        if rng.random() < 0.0004 * (last_day - joined).days:
            lost_on = self.at(self.day_between(joined + timedelta(days=1), last_day), 8, 20)
            reason = rng.choices(["Kayıp veya çalıntı", "Hasarlı kart"], [70, 30])[0]
            schedule(lost_on, lambda t: self.replace_debit(customer, main, t.date(), reason))

        has_salary = rng.random() < 0.7
        salary_day = rng.choice([1, 5, 15])
        activity = rng.uniform(4, 13)
        bills = [bill for bill in BILLS if rng.random() < 0.45]

        year, month = joined.year, joined.month
        while date(year, month, 1) <= last_day:
            month_start = max(date(year, month, 1), joined + timedelta(days=1))
            month_end = min(date(year, month, calendar.monthrange(year, month)[1]), last_day)
            if month_start <= month_end:
                self.schedule_month(schedule, main, foreign, month_start, month_end, income,
                                    has_salary, salary_day, activity, bills)
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)

        for when, _, action in sorted(events, key=lambda event: event[:2]):
            action(when)

        if closes:
            self.close_accounts(customer, last_day)
        else:
            for card in (self.debit, self.credit):
                if card and rng.random() < 0.02:
                    card["durum"] = "Bloke"

    def schedule_month(self, schedule, main, foreign, first: date, last: date, income: float,
                       has_salary: bool, salary_day: int, activity: float,
                       bills: list[str]) -> None:
        rng = self.rng
        months_passed = (first.year - FIRST_DATE.year) * 12 + first.month - FIRST_DATE.month
        prices = MONTHLY_PRICE_GROWTH ** months_passed
        share = ((last - first).days + 1) / 30  # Partial months get fewer events.

        if has_salary:
            payday = date(first.year, first.month, salary_day)
            if first <= payday <= last:
                # Salaries are raised every January and July.
                raise_steps = (first.year - 2025) * 2 + (first.month >= 7)
                pay = round(income * 1.12 ** raise_steps) * 100
                schedule(self.at(payday, 8, 9),
                         lambda t: self.post(t, "Maaş", pay, True, main))
        else:
            for _ in range(rng.choice([1, 2, 2, 3])):
                amount = self.amount(income * prices / 2, 0.4)
                schedule(self.at(self.day_between(first, last)),
                         lambda t, a=amount: self.post(t, "Gelen transfer", a, True, main))

        weights = {name: frequency * SEASONS.get((name, first.month), 1)
                   for name, (frequency, _) in SPENDING.items()}
        scale = prices * (income / 46_000) ** 0.5
        for _ in range(round(activity * share * rng.uniform(0.7, 1.3))):
            category = self.pick(weights)
            amount = self.amount(SPENDING[category][1] * scale)
            on_credit = rng.random() < 0.6
            schedule(self.at(self.day_between(first, last)),
                     lambda t, c=category, a=amount, k=on_credit: self.spend(t, main, c, a, k))

        for bill in bills:
            winter = 2.2 if bill == "Doğal gaz" and first.month in (12, 1, 2, 3) else 1
            amount = self.amount(BILLS[bill] * prices * winter, 0.2)
            schedule(self.at(self.day_between(first, last)),
                     lambda t, b=bill, a=amount: self.post(
                         t, "Fatura ödemesi", a, account=main, category=b))

        if rng.random() < 0.6 * share:
            amount = rng.choice([500, 1000, 2000, 3000, 5000]) * 100
            schedule(self.at(self.day_between(first, last)),
                     lambda t: self.post(t, "Nakit çekme", amount, account=main, card=self.debit))
        # Rent, family and other transfers take most of what cards and bills leave.
        for part in (0.45, 0.25):
            if rng.random() < 0.9 * share:
                sent = self.amount(income * prices * part, 0.35)
                schedule(self.at(self.day_between(first, last)),
                         lambda t, a=sent: self.post(t, "Giden transfer", a, account=main))
        if rng.random() < 0.7 * share:
            saved = round(self.amount(income * prices * 0.12, 0.3), -4)
            schedule(self.at(self.day_between(first, last)),
                     lambda t: self.save_money(t, main, saved))
        if foreign and rng.random() < 0.4 * share:
            received = self.amount(180)
            schedule(self.at(self.day_between(first, last)),
                     lambda t: t.date() > foreign["acilis_tarihi"]
                     and self.post(t, "Gelen transfer", received, True, foreign))

        pay_day = date(first.year, first.month, 20)
        if first <= pay_day <= last:
            part = 1.0 if rng.random() < 0.75 else rng.uniform(0.25, 0.6)
            schedule(self.at(pay_day, 9, 20), lambda t: self.pay_credit_card(t, main, part))

    def spend(self, when: datetime, main: dict, category: str, amount: int, on_credit: bool):
        credit_ready = self.credit and when.date() > self.credit["verilis_tarihi"]
        if on_credit and credit_ready:
            self.post(when, "Kart harcaması", amount, card=self.credit, category=category)
        else:
            self.post(when, "Kart harcaması", amount, account=main, card=self.debit,
                      category=category)

    def pay_credit_card(self, when: datetime, main: dict, part: float):
        if self.credit and self.credit["guncel_borc"] > 0:
            amount = max(1, round(self.credit["guncel_borc"] * part))
            self.post(when, "Kredi kartı ödemesi", amount, account=main, card=self.credit)

    def save_money(self, when: datetime, main: dict, amount: int):
        """Money moved between a customer's own accounts creates two rows."""
        if self.savings and when.date() >= self.savings["acilis_tarihi"] and amount > 0:
            if self.post(when, "Hesaplar arası transfer", amount, account=main):
                self.post(when, "Hesaplar arası transfer", amount, True, self.savings)

    def replace_debit(self, customer: Customer, main: dict, day: date, reason: str):
        self.debit["durum"] = "İptal"
        self.debit = self.add_card(customer, main, day, reason)

    def close_accounts(self, customer: Customer, day: date):
        when = datetime(day.year, day.month, day.day, 23, 30)
        for account in self.accounts:
            if account["musteri_id"] == customer.musteri_id:
                if account["bakiye"] > 0:
                    self.post(when, "Giden transfer", account["bakiye"], account=account)
                account.update(durum="Kapalı", kapanis_tarihi=day)
        for card in self.cards:
            if card["musteri_id"] == customer.musteri_id:
                card["durum"] = "İptal"


def to_money(kurus: int | None) -> Decimal | None:
    return None if kurus is None else Decimal(kurus) / 100


def generate(seed: int = SEED, customer_count: int = CUSTOMER_COUNT) -> Dataset:
    generator = Generator(seed)
    for _ in range(customer_count):
        generator.simulate_customer()

    for account in generator.accounts:
        account["bakiye"] = to_money(account["bakiye"])
    for card in generator.cards:
        card["kart_limiti"] = to_money(card["kart_limiti"])
        card["guncel_borc"] = to_money(card["guncel_borc"])
    # Transaction numbers follow time, as they would in a real system.
    ordered = sorted(generator.transactions, key=lambda row: row["islem_zamani"])
    return Dataset(
        musteriler=generator.customers,
        hesaplar=[Account(**row) for row in generator.accounts],
        kartlar=[Card(**row) for row in generator.cards],
        islemler=[
            Transaction(islem_id=number, **{**row, "tutar": to_money(row["tutar"])})
            for number, row in enumerate(ordered, start=100001)
        ],
    )
