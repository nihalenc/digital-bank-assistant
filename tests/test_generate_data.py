"""Consistency rules of the synthetic data. No database needed."""

from collections import defaultdict
from decimal import Decimal

import pytest

from bank_assistant.config import DATA_DATE
from scripts.generate_data import FIRST_DATE, generate


@pytest.fixture(scope="module")
def data():
    return generate()


def signed(row):
    return row.tutar if row.yon == "Giriş" else -row.tutar


def test_same_seed_gives_the_same_data(data):
    assert generate() == data


def test_balance_equals_sum_of_successful_transactions(data):
    totals = defaultdict(Decimal)
    for row in data.islemler:
        if row.hesap_id and row.durum == "Başarılı":
            totals[row.hesap_id] += signed(row)
    assert all(account.bakiye == totals[account.hesap_id] for account in data.hesaplar)


def test_card_debt_equals_spending_minus_payments(data):
    debts = defaultdict(Decimal)
    for row in data.islemler:
        if row.kart_id and row.durum == "Başarılı":
            debts[row.kart_id] += -row.tutar if row.islem_turu == "Kredi kartı ödemesi" else row.tutar
    credit_cards = [card for card in data.kartlar if card.kart_turu == "Kredi Kartı"]
    assert credit_cards
    for card in credit_cards:
        assert card.guncel_borc == debts[card.kart_id]
        assert 0 <= card.guncel_borc <= card.kart_limiti


def test_nothing_happens_before_opening_or_after_closing(data):
    accounts = {account.hesap_id: account for account in data.hesaplar}
    cards = {card.kart_id: card for card in data.kartlar}
    for row in data.islemler:
        day = row.islem_zamani.date()
        assert FIRST_DATE <= day <= DATA_DATE
        if row.hesap_id:
            account = accounts[row.hesap_id]
            assert account.acilis_tarihi <= day <= (account.kapanis_tarihi or DATA_DATE)
            assert row.para_birimi == account.para_birimi
        if row.kart_id:
            assert day >= cards[row.kart_id].verilis_tarihi


def test_transfers_between_own_accounts_balance_out(data):
    total = sum(signed(row) for row in data.islemler
                if row.islem_turu == "Hesaplar arası transfer" and row.durum == "Başarılı")
    assert total == 0


def test_each_customer_has_at_most_one_usable_debit_card(data):
    usable = [card.musteri_id for card in data.kartlar
              if card.kart_turu == "Banka Kartı" and card.durum != "İptal"]
    assert len(usable) == len(set(usable))
