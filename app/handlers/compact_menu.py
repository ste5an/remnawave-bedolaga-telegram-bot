"""Обработчики компактного режима меню (MAIN_MENU_COMPACT_ENABLED).

Экран периодов оплаты не считает и не списывает деньги сам: его кнопки несут
callback'и существующего тарифного флоу (``tariff_period:`` для покупки,
``tariff_extend:`` для продления), так что подтверждение, нехватка баланса и
пополнение идут ровно как в обычном режиме.

Ссылки подписки в лог не пишутся.
"""

from __future__ import annotations

import html

import structlog
from aiogram import Dispatcher, F, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database.models import User
from app.keyboards.compact_menu import (
    CB_DEVICE,
    CB_DEVICE_CONNECT,
    CB_DEVICE_HELP,
    CB_DEVICE_TROUBLE,
    CB_PAY,
    PLATFORM_KEYS,
    build_period_options,
    get_compact_pay_keyboard,
    get_device_help_keyboard,
    get_device_step1_keyboard,
    get_device_step2_keyboard,
    get_device_step3_keyboard,
    get_device_trouble_keyboard,
    get_no_subscription_keyboard,
)
from app.localization.texts import get_texts
from app.utils.photo_message import edit_or_answer_photo
from app.utils.subscription_utils import get_display_subscription_link


logger = structlog.get_logger(__name__)


def _current_subscription(db_user: User):
    """Подписка пользователя без неоплаченного черновика триала."""
    subscription = getattr(db_user, 'subscription', None)
    if subscription is None:
        return None
    if (getattr(subscription, 'actual_status', '') or '').lower() == 'pending':
        return None
    return subscription


def _has_working_subscription(subscription) -> bool:
    if subscription is None:
        return False
    return bool(getattr(subscription, 'is_active', False)) or getattr(subscription, 'actual_status', None) == 'limited'


# ---------------------------------------------------------------- оплата


def _period_price(tariff, period: int, db_user: User, device_limit: int | None) -> int:
    """Цена периода так же, как её показывает экран продления тарифа."""
    from app.handlers.subscription.tariff_purchase import _calc_extra_devices_cost
    from app.services.pricing_engine import PricingEngine
    from app.utils.promo_offer import get_user_active_promo_discount_percent

    prices = tariff.period_prices or {}
    base_price = int(prices.get(str(period), prices.get(period, 0)) or 0)
    devices_cost = _calc_extra_devices_cost(tariff, device_limit, period) if device_limit else 0

    promo_group = PricingEngine.resolve_promo_group(db_user)
    period_pct = promo_group.get_discount_percent('period', period) if promo_group else 0
    devices_pct = promo_group.get_discount_percent('devices', period) if promo_group else 0
    offer_pct = get_user_active_promo_discount_percent(db_user)

    subtotal = PricingEngine.apply_discount(base_price, period_pct) + PricingEngine.apply_discount(
        devices_cost, devices_pct
    )
    return PricingEngine.apply_discount(subtotal, offer_pct)


async def resolve_pay_target(db: AsyncSession, db_user: User):
    """(tariff, callback_template, device_limit) для экрана периодов или ``None``.

    ``None`` — случай не простой (несколько тарифов, суточный тариф, подписка без
    тарифа): тогда уходим в существующие экраны покупки/продления.
    """
    from app.database.crud.tariff import get_tariff_by_id, get_tariffs_for_user

    subscription = _current_subscription(db_user)
    if subscription is not None:
        if not subscription.tariff_id:
            return None
        tariff = await get_tariff_by_id(db, subscription.tariff_id)
        if not tariff or not tariff.is_active or getattr(tariff, 'is_daily', False):
            return None
        # subscription_id первым сегментом — так требует select_tariff_extend_period.
        return tariff, f'tariff_extend:{subscription.id}:{tariff.id}:{{period}}', subscription.device_limit

    tariffs = await get_tariffs_for_user(db, getattr(db_user, 'promo_group_id', None))
    candidates = [t for t in tariffs if not getattr(t, 'is_daily', False) and t.period_prices]
    if len(candidates) != 1:
        return None
    tariff = candidates[0]
    return tariff, f'tariff_period:{tariff.id}:{{period}}', None


async def _fallback_to_purchase(callback, db_user, db, state) -> None:
    if _current_subscription(db_user) is not None:
        from app.handlers.subscription.purchase import handle_extend_subscription

        await handle_extend_subscription(callback, db_user, db, state)
        return
    from app.handlers.subscription.tariff_purchase import show_tariffs_list

    await show_tariffs_list(callback, db_user, db, state)


async def show_compact_pay(callback: types.CallbackQuery, db_user: User, db: AsyncSession, state: FSMContext):
    if not settings.is_tariffs_mode() or settings.is_multi_tariff_enabled():
        await _fallback_to_purchase(callback, db_user, db, state)
        return

    target = await resolve_pay_target(db, db_user)
    if target is None:
        await _fallback_to_purchase(callback, db_user, db, state)
        return

    tariff, callback_template, device_limit = target
    prices = {}
    for period_key in tariff.period_prices or {}:
        period = int(period_key)
        prices[period] = _period_price(tariff, period, db_user, device_limit)
    options = build_period_options(prices, callback_template)
    if not options:
        await _fallback_to_purchase(callback, db_user, db, state)
        return

    texts = get_texts(db_user.language)
    await edit_or_answer_photo(
        callback,
        texts.t('COMPACT_PAY_TITLE', '💳 <b>Оплата VPN</b>\n\nВыберите период подписки:'),
        get_compact_pay_keyboard(options, db_user.language),
    )
    await callback.answer()


# ---------------------------------------------------------------- мастер устройства


async def _show_no_subscription(callback: types.CallbackQuery, db_user: User) -> None:
    texts = get_texts(db_user.language)
    await edit_or_answer_photo(
        callback,
        texts.t(
            'COMPACT_DEVICE_NO_SUBSCRIPTION',
            '🔑 <b>Нет активной подписки</b>\n\nОплатите VPN, и мы поможем подключить устройство.',
        ),
        get_no_subscription_keyboard(db_user.language),
    )
    await callback.answer()


async def show_device_step1(callback: types.CallbackQuery, db_user: User, db: AsyncSession):
    if not _has_working_subscription(_current_subscription(db_user)):
        await _show_no_subscription(callback, db_user)
        return
    texts = get_texts(db_user.language)
    await edit_or_answer_photo(
        callback,
        texts.t(
            'COMPACT_DEVICE_STEP1',
            '⚙️ <b>Шаг 1 из 3 · Выберите устройство</b>\n\nНа какое устройство ставим VPN?',
        ),
        get_device_step1_keyboard(db_user.language),
    )
    await callback.answer()


_STEP2_DEFAULTS = {
    'ios': (
        '📲 <b>Шаг 2 из 3 · Скачайте Happ</b>\n\n'
        'Если Happ не находится в App Store, временно смените регион Apple ID:\n'
        '1. Настройки → ваше имя → Медиаматериалы и покупки → Просмотреть → Страна или регион.\n'
        '2. Выберите <b>Казахстан</b>, способ оплаты — <b>Нет</b>.\n'
        '3. Заполните адрес (нажмите на строку, чтобы скопировать):\n'
        'Улица: <code>{street}</code>\n'
        'Город: <code>{city}</code>\n'
        'Индекс: <code>{postcode}</code>\n'
        '4. Скачайте Happ. После этого регион можно вернуть.'
    ),
    'android': '📲 <b>Шаг 2 из 3 · Скачайте Happ</b>\n\nУстановите Happ из Google Play по кнопке ниже.',
    'windows': '📲 <b>Шаг 2 из 3 · Скачайте Happ</b>\n\nСкачайте установщик Happ для Windows и запустите его.',
    'macos': '📲 <b>Шаг 2 из 3 · Скачайте Happ</b>\n\nСкачайте Happ для macOS по кнопке ниже и установите его.',
}


def build_step2_text(platform: str, texts) -> str:
    text = texts.t(f'COMPACT_DEVICE_STEP2_{platform.upper()}', _STEP2_DEFAULTS[platform])
    if platform == 'ios':
        text = text.format(
            street=html.escape(texts.t('COMPACT_IOS_ADDRESS_STREET', 'пр. Абая, 1')),
            city=html.escape(texts.t('COMPACT_IOS_ADDRESS_CITY', 'Алматы')),
            postcode=html.escape(texts.t('COMPACT_IOS_ADDRESS_POSTCODE', '050000')),
        )
    return text


def _platform_from_callback(data: str | None) -> str | None:
    platform = (data or '').split(':', 1)[-1]
    return platform if platform in PLATFORM_KEYS else None


async def show_device_step2(callback: types.CallbackQuery, db_user: User, db: AsyncSession):
    platform = _platform_from_callback(callback.data)
    if platform is None:
        await callback.answer()
        return
    texts = get_texts(db_user.language)
    await edit_or_answer_photo(
        callback, build_step2_text(platform, texts), get_device_step2_keyboard(platform, db_user.language)
    )
    await callback.answer()


async def show_device_help(callback: types.CallbackQuery, db_user: User, db: AsyncSession):
    platform = _platform_from_callback(callback.data) or 'ios'
    texts = get_texts(db_user.language)
    await edit_or_answer_photo(
        callback,
        texts.t(
            'COMPACT_DEVICE_COUNTRY_HELP',
            '⚠️ <b>Если страна не меняется</b>\n\n'
            '• Отмените активные подписки Apple и дождитесь их окончания.\n'
            '• Потратьте остаток на балансе Apple ID.\n'
            '• Выйдите из Семейного доступа или используйте другой Apple ID.\n\n'
            'Не получается — напишите в поддержку.',
        ),
        get_device_help_keyboard(platform, db_user.language),
    )
    await callback.answer()


def build_step3(subscription, texts) -> tuple[str, str | None]:
    """Текст шага 3 и URL кнопки «Подключить» (та же ссылка, что у кнопки подключения)."""
    link = get_display_subscription_link(subscription)
    connect_url = link if link and link.startswith(('https://', 'http://')) else None

    if link and not settings.should_hide_subscription_link():
        text = texts.t(
            'COMPACT_DEVICE_STEP3',
            '⚡ <b>Шаг 3 из 3 · Последний штрих</b>\n\n'
            'Нажмите «Подключить» — подписка добавится в Happ сама.\n\n'
            'Если не сработало: скопируйте ключ и в Happ нажмите + → Вставить.\n'
            '<code>{link}</code>',
        ).format(link=html.escape(link))
    else:
        text = texts.t(
            'COMPACT_DEVICE_STEP3_NO_LINK',
            '⚡ <b>Шаг 3 из 3 · Последний штрих</b>\n\nНажмите «Подключить» — подписка добавится в Happ сама.',
        )
    return text, connect_url


async def show_device_step3(callback: types.CallbackQuery, db_user: User, db: AsyncSession):
    subscription = _current_subscription(db_user)
    if not _has_working_subscription(subscription):
        await _show_no_subscription(callback, db_user)
        return
    texts = get_texts(db_user.language)
    text, connect_url = build_step3(subscription, texts)
    await edit_or_answer_photo(callback, text, get_device_step3_keyboard(connect_url, db_user.language))
    await callback.answer()


async def show_device_trouble(callback: types.CallbackQuery, db_user: User, db: AsyncSession):
    texts = get_texts(db_user.language)
    await edit_or_answer_photo(
        callback,
        texts.t(
            'COMPACT_DEVICE_TROUBLE',
            '🛠 <b>Если VPN не работает</b>\n\n'
            '1. Выберите в Happ другой сервер.\n'
            '2. Обновите подписку в Happ (кнопка обновления в списке серверов).\n'
            '3. Выключите и снова включите VPN.\n\n'
            'Не помогло — напишите в поддержку.',
        ),
        get_device_trouble_keyboard(db_user.language),
    )
    await callback.answer()


def register_handlers(dp: Dispatcher) -> None:
    dp.callback_query.register(show_compact_pay, F.data == CB_PAY)
    dp.callback_query.register(show_device_step1, F.data == CB_DEVICE)
    dp.callback_query.register(show_device_step2, F.data.startswith(f'{CB_DEVICE}:'))
    dp.callback_query.register(show_device_help, F.data.startswith(f'{CB_DEVICE_HELP}:'))
    dp.callback_query.register(show_device_step3, F.data == CB_DEVICE_CONNECT)
    dp.callback_query.register(show_device_trouble, F.data == CB_DEVICE_TROUBLE)
