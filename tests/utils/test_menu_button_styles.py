"""MENU_BUTTON_STYLES: colour classic-menu buttons by callback_data."""

from types import SimpleNamespace

import pytest
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.config import settings
from app.keyboards import inline
from app.utils.menu_button_styles import apply_button_styles, parse_button_styles


RIF_STYLES = (
    'menu_buy:primary,subscription_extend:primary,balance_topup:primary,'
    'menu_subscription:success,subscription_connect:success'
)


def _styles_by_callback(markup: InlineKeyboardMarkup) -> dict[str, str | None]:
    return {b.callback_data: b.style for row in markup.inline_keyboard for b in row if b.callback_data}


@pytest.mark.parametrize(
    ('raw', 'expected'),
    [
        ('', {}),
        (None, {}),
        ('menu_buy:primary, menu_subscription : Success', {'menu_buy': 'primary', 'menu_subscription': 'success'}),
        ('{"menu_buy": "danger", "x": "purple", "y": 1}', {'menu_buy': 'danger'}),
        ('menu_buy:purple,broken,:primary', {}),
        ('{not json', {}),
        ('["menu_buy"]', {}),
    ],
)
def test_parse_button_styles(raw, expected):
    assert parse_button_styles(raw) == expected


def test_apply_keeps_explicit_style_and_strips_sub_suffix():
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text='a', callback_data='menu_buy', style='danger'),
                InlineKeyboardButton(text='b', callback_data='subscription_connect:42'),
                InlineKeyboardButton(text='Connect', url='https://example.org/sub'),
                InlineKeyboardButton(text='other', callback_data='menu_info'),
            ]
        ]
    )
    result = apply_button_styles(
        markup,
        {'menu_buy': 'primary', 'subscription_connect': 'success'},
        text_aliases={'Connect': 'subscription_connect'},
    )
    assert [b.style for b in result.inline_keyboard[0]] == ['danger', 'success', 'success', None]
    # The input markup is not mutated.
    assert markup.inline_keyboard[0][1].style is None


def test_apply_without_styles_returns_same_markup():
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='a', callback_data='menu_buy')]])
    assert apply_button_styles(markup, {}) is markup


@pytest.fixture
def classic_menu(monkeypatch):
    monkeypatch.setattr(settings, 'MAIN_MENU_MODE', 'default')
    monkeypatch.setattr(settings, 'CONNECT_BUTTON_MODE', 'link')
    monkeypatch.setattr(inline, 'get_display_subscription_link', lambda sub: 'https://sub.example/abc')
    monkeypatch.setattr(inline, 'get_happ_download_button_row', lambda texts: None)


def _active_subscription():
    return SimpleNamespace(is_trial=False, traffic_limit_gb=0, tariff_id=None, is_active=True)


def test_main_menu_unchanged_by_default(monkeypatch, classic_menu):
    monkeypatch.setattr(settings, 'MENU_BUTTON_STYLES', '')
    markup = inline.get_main_menu_keyboard(
        'ru', has_active_subscription=True, subscription_is_active=True, subscription=_active_subscription()
    )
    assert all(b.style is None for row in markup.inline_keyboard for b in row)


def test_main_menu_active_subscription_styles(monkeypatch, classic_menu):
    monkeypatch.setattr(settings, 'MENU_BUTTON_STYLES', RIF_STYLES)
    markup = inline.get_main_menu_keyboard(
        'ru', has_active_subscription=True, subscription_is_active=True, subscription=_active_subscription()
    )
    connect = markup.inline_keyboard[0][0]
    assert connect.url == 'https://sub.example/abc'
    assert connect.style == 'success'
    styles = _styles_by_callback(markup)
    assert styles['menu_subscription'] == 'success'
    assert styles['menu_balance'] is None
    assert styles['menu_info'] is None


def test_main_menu_buy_button_is_primary(monkeypatch, classic_menu):
    monkeypatch.setattr(settings, 'MENU_BUTTON_STYLES', RIF_STYLES)
    markup = inline.get_main_menu_keyboard('ru', has_had_paid_subscription=True)
    assert _styles_by_callback(markup)['menu_buy'] == 'primary'


def test_subscription_and_balance_screens(monkeypatch, classic_menu):
    monkeypatch.setattr(settings, 'MENU_BUTTON_STYLES', RIF_STYLES)
    monkeypatch.setattr(settings, 'SALES_MODE', 'classic')
    subscription = SimpleNamespace(
        id=1, is_trial=False, tariff=None, tariff_id=None, traffic_limit_gb=0, subscription_url=None
    )
    monkeypatch.setattr(inline, '_legacy_subscription', lambda sub: False)
    sub_markup = inline.get_subscription_keyboard('ru', has_subscription=True, subscription=subscription)
    assert sub_markup.inline_keyboard[0][0].style == 'success'
    assert _styles_by_callback(sub_markup)['subscription_extend'] == 'primary'
    assert _styles_by_callback(sub_markup)['subscription_autopay'] is None

    balance_markup = inline.get_balance_keyboard('ru')
    balance_styles = _styles_by_callback(balance_markup)
    assert balance_styles['balance_topup'] == 'primary'
    assert balance_styles['balance_history'] is None
