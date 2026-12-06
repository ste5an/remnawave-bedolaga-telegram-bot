"""Compact menu mode (MAIN_MENU_COMPACT_ENABLED): keyboards, routing and screens."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import app.handlers.compact_menu as cm
import app.handlers.referral as ref
from app.config import settings
from app.handlers.menu import build_compact_status_hint
from app.keyboards import compact_menu as kb, inline
from app.localization.texts import get_texts


def _callbacks(markup):
    return [b.callback_data or b.url or (b.copy_text and 'copy') for row in markup.inline_keyboard for b in row]


def _styles(markup):
    return {b.callback_data or b.url: b.style for row in markup.inline_keyboard for b in row}


@pytest.fixture(autouse=True)
def compact(monkeypatch):
    monkeypatch.setattr(settings, 'MAIN_MENU_COMPACT_ENABLED', True)
    monkeypatch.setattr(settings, 'MAIN_MENU_COMPACT_NEWS_URL', '')
    monkeypatch.setattr(settings, 'MENU_BUTTON_STYLES', '')
    monkeypatch.setattr(settings, 'SALES_MODE', 'tariffs')
    monkeypatch.setattr(settings, 'MULTI_TARIFF_ENABLED', False)
    monkeypatch.setattr(settings, 'REFERRAL_PROGRAM_ENABLED', True)
    monkeypatch.setattr(settings, 'SUPPORT_MENU_ENABLED', True)
    monkeypatch.setattr(settings, 'AVAILABLE_LANGUAGES', 'ru')
    monkeypatch.setattr(settings, 'LANGUAGE_SELECTION_ENABLED', False, raising=False)


# ---------------------------------------------------------------- pricing


def test_period_options_discount_math():
    options = kb.build_period_options({90: 50000, 30: 20000, 180: 90000}, 'tariff_period:1:{period}')
    assert [o.period_days for o in options] == [30, 90, 180]
    assert [o.per_month_kopeks for o in options] == [20000, 16700, 15000]
    assert [o.discount_percent for o in options] == [0, 17, 25]
    assert options[1].callback_data == 'tariff_period:1:90'


def test_period_options_ignore_empty_and_more_expensive():
    options = kb.build_period_options({30: 20000, 60: 0, 90: 70000}, 'x:{period}')
    assert [o.period_days for o in options] == [30, 90]
    assert options[1].discount_percent == 0
    assert kb.build_period_options({}, 'x:{period}') == []


def test_pay_keyboard_texts_and_colours():
    options = kb.build_period_options({30: 20000, 90: 50000, 180: 90000}, 'tariff_period:1:{period}')
    markup = kb.get_compact_pay_keyboard(options, 'ru')
    rows = markup.inline_keyboard
    assert rows[0][0].text == '📅 1 месяц — 200 ₽'
    assert rows[1][0].text == '⭐ 3 месяца — 500 ₽ (167 ₽/мес) · −17%'
    assert rows[2][0].text == '🔥 6 месяцев — 900 ₽ (150 ₽/мес) · −25%'
    assert [r[0].style for r in rows[:3]] == [None, 'primary', 'success']
    assert rows[-1][0].callback_data == 'back_to_menu'


def test_single_period_has_no_colour():
    markup = kb.get_compact_pay_keyboard(kb.build_period_options({30: 20000}, 'x:{period}'), 'ru')
    assert markup.inline_keyboard[0][0].style is None


# ---------------------------------------------------------------- main menu


def test_main_menu_with_active_subscription(monkeypatch):
    monkeypatch.setattr(settings, 'MAIN_MENU_COMPACT_NEWS_URL', 'https://t.me/news')
    markup = kb.get_compact_main_menu_keyboard('ru', has_subscription=True, subscription_is_active=True)
    assert all(len(row) == 1 for row in markup.inline_keyboard)
    assert _callbacks(markup) == [
        'cmp_pay',
        'menu_promocode',
        'cmp_dev',
        'menu_subscription',
        'menu_referrals',
        'menu_support',
        'https://t.me/news',
    ]
    styles = _styles(markup)
    assert styles['cmp_pay'] == 'primary'
    assert styles['cmp_dev'] == 'success'
    assert styles['menu_subscription'] == 'success'
    assert styles['menu_referrals'] is None
    assert styles['menu_promocode'] is None


def test_main_menu_without_subscription_hides_key_and_device():
    markup = kb.get_compact_main_menu_keyboard('ru', is_admin=True)
    callbacks = _callbacks(markup)
    assert callbacks[:2] == ['cmp_pay', 'menu_promocode']
    assert 'menu_subscription' not in callbacks
    assert 'cmp_dev' not in callbacks
    assert callbacks[-1] == 'admin_panel'


def test_expired_subscription_keeps_key_but_not_device():
    callbacks = _callbacks(kb.get_compact_main_menu_keyboard('ru', has_subscription=True))
    assert 'menu_subscription' in callbacks
    assert 'cmp_dev' not in callbacks


def test_menu_button_styles_override_defaults(monkeypatch):
    monkeypatch.setattr(settings, 'MENU_BUTTON_STYLES', 'menu_referrals:danger')
    styles = _styles(kb.get_compact_main_menu_keyboard('ru'))
    assert styles['menu_referrals'] == 'danger'
    assert styles['cmp_pay'] == 'primary'


@pytest.mark.parametrize(
    ('sales_mode', 'multi', 'has_sub', 'expected'),
    [
        ('tariffs', False, True, 'cmp_pay'),
        ('tariffs', True, True, 'subscription_extend'),
        ('classic', False, False, 'menu_buy'),
        ('classic', False, True, 'subscription_extend'),
    ],
)
def test_pay_button_callback(monkeypatch, sales_mode, multi, has_sub, expected):
    monkeypatch.setattr(settings, 'SALES_MODE', sales_mode)
    monkeypatch.setattr(settings, 'MULTI_TARIFF_ENABLED', multi)
    assert kb.pay_button_callback(has_subscription=has_sub) == expected


def test_get_main_menu_keyboard_dispatches_to_compact(monkeypatch):
    subscription = SimpleNamespace(actual_status='active', id=None, subscription_url=None)
    markup = inline.get_main_menu_keyboard(
        'ru', has_active_subscription=True, subscription_is_active=True, subscription=subscription
    )
    assert _callbacks(markup)[:4] == ['cmp_pay', 'menu_promocode', 'cmp_dev', 'menu_subscription']

    monkeypatch.setattr(settings, 'MAIN_MENU_COMPACT_ENABLED', False)
    classic = inline.get_main_menu_keyboard('ru')
    assert 'cmp_pay' not in _callbacks(classic)


# ---------------------------------------------------------------- status hint


def _user_with(subscription):
    return SimpleNamespace(subscription=subscription)


def _sub(status='active', days=20):
    return SimpleNamespace(actual_status=status, end_date=datetime.now(UTC) + timedelta(days=days, hours=1))


@pytest.mark.parametrize(
    ('subscription', 'shown'),
    [
        (None, True),
        (_sub('expired', -1), True),
        (_sub('pending'), True),
        (_sub('active', 2), True),
        (_sub('trial', 3), True),
        (_sub('active', 20), False),
        (_sub('limited', 2), False),
    ],
)
def test_compact_status_hint(subscription, shown):
    hint = build_compact_status_hint(_user_with(subscription), get_texts('ru'))
    assert bool(hint) is shown
    if shown:
        assert hint.startswith('<blockquote>') and 'Оплатите подписку' in hint


def test_daily_tariff_has_no_ending_hint():
    assert build_compact_status_hint(_user_with(_sub('active', 1)), get_texts('ru'), is_daily_tariff=True) == ''


# ---------------------------------------------------------------- pay routing


def _tariff(**overrides):
    data = {
        'id': 1,
        'is_active': True,
        'is_daily': False,
        'period_prices': {'30': 20000, '90': 50000, '180': 90000},
        'device_limit': 1,
        'device_price_kopeks': None,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def _db_user(subscription=None):
    return SimpleNamespace(id=7, language='ru', subscription=subscription, promo_group_id=None, promo_group=None)


def _callback():
    callback = MagicMock()
    callback.answer = AsyncMock()
    return callback


@pytest.fixture
def captured(monkeypatch):
    shown = {}

    async def fake_edit(callback, text, keyboard, *args, **kwargs):
        shown['text'] = text
        shown['keyboard'] = keyboard

    monkeypatch.setattr(cm, 'edit_or_answer_photo', fake_edit)
    return shown


@pytest.fixture
def tariff_crud(monkeypatch):
    from app.database.crud import tariff as crud

    state = {'by_id': _tariff(), 'list': [_tariff()]}

    async def by_id(db, tariff_id):
        return state['by_id']

    async def for_user(db, promo_group_id):
        return state['list']

    monkeypatch.setattr(crud, 'get_tariff_by_id', by_id)
    monkeypatch.setattr(crud, 'get_tariffs_for_user', for_user)
    return state


async def test_pay_without_subscription_routes_to_purchase(captured, tariff_crud):
    await cm.show_compact_pay(_callback(), _db_user(), None, MagicMock())
    callbacks = _callbacks(captured['keyboard'])
    assert callbacks == ['tariff_period:1:30', 'tariff_period:1:90', 'tariff_period:1:180', 'back_to_menu']
    assert 'Выберите период' in captured['text']


async def test_pay_with_subscription_routes_to_extend(captured, tariff_crud):
    subscription = SimpleNamespace(id=5, tariff_id=1, actual_status='active', device_limit=1)
    await cm.show_compact_pay(_callback(), _db_user(subscription), None, MagicMock())
    assert _callbacks(captured['keyboard'])[0] == 'tariff_extend:5:1:30'


async def test_pay_with_several_tariffs_falls_back_to_tariff_list(monkeypatch, captured, tariff_crud):
    from app.handlers.subscription import tariff_purchase

    tariff_crud['list'] = [_tariff(), _tariff(id=2)]
    fallback = AsyncMock()
    monkeypatch.setattr(tariff_purchase, 'show_tariffs_list', fallback)
    await cm.show_compact_pay(_callback(), _db_user(), None, MagicMock())
    fallback.assert_awaited_once()
    assert 'keyboard' not in captured


async def test_pay_for_subscription_without_tariff_falls_back_to_extend(monkeypatch, captured, tariff_crud):
    from app.handlers.subscription import purchase

    fallback = AsyncMock()
    monkeypatch.setattr(purchase, 'handle_extend_subscription', fallback)
    subscription = SimpleNamespace(id=5, tariff_id=None, actual_status='active', device_limit=1)
    await cm.show_compact_pay(_callback(), _db_user(subscription), None, MagicMock())
    fallback.assert_awaited_once()


# ---------------------------------------------------------------- device wizard


def _working_sub(url='https://sub.example/abc'):
    return SimpleNamespace(actual_status='active', is_active=True, subscription_url=url, subscription_crypto_link=None)


async def test_device_wizard_without_subscription(captured):
    await cm.show_device_step1(_callback(), _db_user(), None)
    assert 'Нет активной подписки' in captured['text']
    assert _callbacks(captured['keyboard']) == ['cmp_pay', 'back_to_menu']


async def test_device_step1_platforms(captured):
    await cm.show_device_step1(_callback(), _db_user(_working_sub()), None)
    assert _callbacks(captured['keyboard']) == [
        'cmp_dev:ios',
        'cmp_dev:android',
        'cmp_dev:windows',
        'cmp_dev:macos',
        'back_to_menu',
    ]


async def test_device_step2_ios(monkeypatch, captured):
    monkeypatch.setattr(settings, 'HAPP_DOWNLOAD_LINK_IOS', 'https://apps.apple.com/app/id1')
    callback = _callback()
    callback.data = 'cmp_dev:ios'
    await cm.show_device_step2(callback, _db_user(_working_sub()), None)
    assert '<code>Алматы</code>' in captured['text']
    assert 'Казахстан' in captured['text']
    markup = captured['keyboard']
    assert _callbacks(markup) == [
        'https://apps.apple.com/app/id1',
        'cmp_dev_connect',
        'cmp_dev_help:ios',
        'cmp_dev',
    ]
    assert _styles(markup)['cmp_dev_connect'] == 'success'


async def test_device_step2_android_without_download_link(monkeypatch, captured):
    monkeypatch.setattr(settings, 'HAPP_DOWNLOAD_LINK_ANDROID', None)
    callback = _callback()
    callback.data = 'cmp_dev:android'
    await cm.show_device_step2(callback, _db_user(_working_sub()), None)
    assert _callbacks(captured['keyboard']) == ['cmp_dev_connect', 'cmp_dev']


async def test_device_step2_rejects_unknown_platform(captured):
    callback = _callback()
    callback.data = 'cmp_dev:amiga'
    await cm.show_device_step2(callback, _db_user(_working_sub()), None)
    assert captured == {}


async def test_device_step3_shows_key_and_connect(monkeypatch, captured):
    monkeypatch.setattr(settings, 'HIDE_SUBSCRIPTION_LINK', False)
    monkeypatch.setattr(settings, 'CONNECT_BUTTON_MODE', 'link')
    await cm.show_device_step3(_callback(), _db_user(_working_sub('https://sub.example/a?b=1&c=2')), None)
    assert '<code>https://sub.example/a?b=1&amp;c=2</code>' in captured['text']
    markup = captured['keyboard']
    assert markup.inline_keyboard[0][0].url == 'https://sub.example/a?b=1&c=2'
    styles = _styles(markup)
    assert styles['back_to_menu'] == 'success'
    assert styles['cmp_dev_trouble'] == 'danger'


async def test_device_step3_hidden_link(monkeypatch, captured):
    monkeypatch.setattr(settings, 'HIDE_SUBSCRIPTION_LINK', True)
    await cm.show_device_step3(_callback(), _db_user(_working_sub()), None)
    assert '<code>' not in captured['text']
    assert captured['keyboard'].inline_keyboard[0][0].url == 'https://sub.example/abc'


async def test_device_step3_non_http_link_has_no_connect_button(monkeypatch, captured):
    monkeypatch.setattr(settings, 'HIDE_SUBSCRIPTION_LINK', False)
    await cm.show_device_step3(_callback(), _db_user(_working_sub('happ://crypt/abc')), None)
    assert captured['keyboard'].inline_keyboard[0][0].callback_data == 'back_to_menu'


async def test_device_trouble_has_support(captured):
    await cm.show_device_trouble(_callback(), _db_user(_working_sub()), None)
    assert _callbacks(captured['keyboard'])[0] == 'menu_support'


def test_handlers_registered_for_every_compact_callback():
    dp = MagicMock()
    cm.register_handlers(dp)
    assert dp.callback_query.register.call_count == 6


# ---------------------------------------------------------------- referral


async def test_compact_referral_screen(monkeypatch):
    shown = {}

    async def fake_edit(callback, text, keyboard, *args, **kwargs):
        shown['text'] = text
        shown['keyboard'] = keyboard

    async def fake_summary(db, user_id):
        return {'invited_count': 4, 'active_referrals_count': 2}

    monkeypatch.setattr(ref, 'edit_or_answer_photo', fake_edit)
    monkeypatch.setattr(ref, 'get_user_referral_summary', fake_summary)
    monkeypatch.setattr(
        type(ref.settings), 'get_bot_referral_link', lambda self, code, bot: 'https://t.me/bot?start=ref_X'
    )
    monkeypatch.setattr(type(ref.settings), 'get_cabinet_referral_link', lambda self, code: None)
    monkeypatch.setattr(settings, 'REFERRAL_REWARD_SCHEME', 'legacy')
    monkeypatch.setattr(settings, 'REFERRAL_INVITER_BONUS_KOPEKS', 10000)
    monkeypatch.setattr(settings, 'REFERRAL_FIRST_TOPUP_BONUS_KOPEKS', 0)
    monkeypatch.setattr(settings, 'REFERRAL_COMMISSION_PERCENT', 0)
    monkeypatch.setattr(settings, 'REFERRAL_WITHDRAWAL_ENABLED', False)
    monkeypatch.setattr(ref, 'get_effective_referral_commission_percent', lambda user: 0)

    callback = _callback()
    callback.bot.get_me = AsyncMock(return_value=SimpleNamespace(username='bot'))
    user = SimpleNamespace(id=1, referral_code='X', language='ru')
    await ref.show_referral_info(callback, user, None)

    text = shown['text']
    assert 'Позовите друга' in text
    assert '├ Приглашено: <b>4</b>' in text and '└ Активных: <b>2</b>' in text
    assert '<code>https://t.me/bot?start=ref_X</code>' in text
    assert 'Нажмите на ссылку' in text
    assert '100 ₽' in text
    rows = shown['keyboard'].inline_keyboard
    assert rows[0][0].url.startswith('https://t.me/share/url?url=https%3A%2F%2Ft.me%2Fbot')
    assert '+' not in rows[0][0].url
    assert rows[1][0].copy_text.text == 'https://t.me/bot?start=ref_X'
    assert rows[2][0].callback_data == 'referral_analytics'
    assert rows[-1][0].callback_data == 'back_to_menu'
