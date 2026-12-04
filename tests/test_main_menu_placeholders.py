"""Extra MAIN_MENU placeholders ({user_id}, {tariff}, {balance}, {device_limit}, {traffic})."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

import app.handlers.menu as menu_mod
from app.config import settings
from app.localization.texts import get_texts


TREE_MENU = (
    'ID {user_id} | tariff {tariff} | balance {balance} | '
    'devices {device_limit} | traffic {traffic} | {subscription_status}'
)


def _subscription(**overrides):
    data = {
        'actual_status': 'active',
        'is_trial': False,
        'end_date': datetime.now(UTC) + timedelta(days=20),
        'tariff_id': None,
        'device_limit': 3,
        'traffic_limit_gb': 50,
        'traffic_used_gb': 12.34,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def _user(subscription=None, **overrides):
    data = {
        'id': 1,
        'telegram_id': 123456789,
        'full_name': 'Ann <b>',
        'balance_kopeks': 15050,
        'subscription': subscription,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def test_placeholders_with_subscription_and_tariff():
    texts = get_texts('ru')
    values = menu_mod.build_main_menu_placeholders(
        _user(_subscription()), texts, tariff=SimpleNamespace(name='Pro & Co')
    )
    assert values['user_id'] == '123456789'
    assert values['tariff'] == 'Pro &amp; Co'
    assert values['balance'] == texts.format_price(15050)
    assert values['device_limit'] == '3'
    assert values['traffic'].startswith('12.3 ')
    assert '50' in values['traffic']


def test_placeholders_without_subscription():
    values = menu_mod.build_main_menu_placeholders(_user(None, telegram_id=None, balance_kopeks=None), get_texts('ru'))
    assert values['user_id'] == '—'
    assert values['tariff'] == '—'
    assert values['device_limit'] == '—'
    assert values['traffic'] == '—'
    assert values['balance'] == get_texts('ru').format_price(0)


def test_pending_trial_counts_as_no_subscription():
    values = menu_mod.build_main_menu_placeholders(_user(_subscription(actual_status='pending')), get_texts('ru'))
    assert values['device_limit'] == '—'
    assert values['traffic'] == '—'


def test_unlimited_traffic():
    values = menu_mod.build_main_menu_placeholders(_user(_subscription(traffic_limit_gb=0)), get_texts('en'))
    assert values['traffic'].endswith('/ ∞')


@pytest.fixture
def quiet_menu(monkeypatch):
    async def none(*args, **kwargs):
        return None

    monkeypatch.setattr(menu_mod, 'build_promo_offer_hint', none)
    monkeypatch.setattr(menu_mod, 'build_test_access_hint', none)
    monkeypatch.setattr(menu_mod, 'get_random_active_message', none)
    monkeypatch.setattr(settings, 'MULTI_TARIFF_ENABLED', False)
    monkeypatch.setattr(settings, 'SALES_MODE', 'classic')


async def test_main_menu_text_renders_new_placeholders(monkeypatch, quiet_menu):
    texts = get_texts('ru')
    monkeypatch.setattr(texts, 'MAIN_MENU', TREE_MENU, raising=False)
    text = await menu_mod.get_main_menu_text(_user(_subscription()), texts, None)
    assert 'ID 123456789' in text
    assert 'tariff —' in text
    assert 'devices 3' in text
    assert 'Активна' in text


async def test_upstream_main_menu_still_renders(quiet_menu):
    texts = get_texts('ru')
    text = await menu_mod.get_main_menu_text(_user(None), texts, None)
    assert 'Ann &lt;b&gt;' in text
