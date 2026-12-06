"""Компактный режим меню (MAIN_MENU_COMPACT_ENABLED).

Главное меню — по одной кнопке в ряд, отдельный экран выбора периода оплаты,
мастер подключения устройства в три шага и короткий экран рефералов. Режим
выключен по умолчанию; всё, что здесь собирается, — только клавиатуры и чистые
функции, обработчики живут в ``app/handlers/compact_menu.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, urlencode

from aiogram import types
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.config import settings
from app.localization.loader import DEFAULT_LANGUAGE
from app.localization.texts import get_texts
from app.utils.menu_button_styles import apply_button_styles
from app.utils.pricing_utils import format_period_description


# callback_data компактного режима
CB_PAY = 'cmp_pay'
CB_DEVICE = 'cmp_dev'  # шаг 1; cmp_dev:<platform> — шаг 2
CB_DEVICE_HELP = 'cmp_dev_help'  # cmp_dev_help:<platform>
CB_DEVICE_CONNECT = 'cmp_dev_connect'  # шаг 3
CB_DEVICE_TROUBLE = 'cmp_dev_trouble'

DEVICE_PLATFORMS: tuple[tuple[str, str, str], ...] = (
    ('ios', 'COMPACT_DEVICE_IOS', '🍎 iPhone / iPad'),
    ('android', 'COMPACT_DEVICE_ANDROID', '🤖 Android'),
    ('windows', 'COMPACT_DEVICE_WINDOWS', '🖥 Windows'),
    ('macos', 'COMPACT_DEVICE_MACOS', '💻 macOS'),
)
PLATFORM_KEYS = frozenset(key for key, _, _ in DEVICE_PLATFORMS)

# Цвета по умолчанию; MENU_BUTTON_STYLES может их переопределить.
DEFAULT_MAIN_MENU_STYLES = {
    CB_PAY: 'primary',
    'menu_buy': 'primary',
    'subscription_extend': 'primary',
    CB_DEVICE: 'success',
    'menu_subscription': 'success',
}


def _back_to_profile(texts) -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(text=texts.t('COMPACT_BACK_TO_PROFILE', '↩️ В профиль'), callback_data='back_to_menu')]


def _support_button(texts) -> InlineKeyboardButton:
    if settings.SUPPORT_MENU_ENABLED:
        return InlineKeyboardButton(
            text=texts.t('COMPACT_SUPPORT_BUTTON', '💬 Поддержка'), callback_data='menu_support'
        )
    url = settings.get_support_contact_url()
    if url:
        return InlineKeyboardButton(text=texts.t('COMPACT_SUPPORT_BUTTON', '💬 Поддержка'), url=url)
    return InlineKeyboardButton(text=texts.t('COMPACT_SUPPORT_BUTTON', '💬 Поддержка'), callback_data='menu_info')


def pay_button_callback(*, has_subscription: bool) -> str:
    """Куда ведёт «Оплатить VPN».

    Отдельный экран периодов умеет только режим тарифов без мультитарифа; в
    остальных режимах кнопка ведёт в существующие экраны покупки/продления.
    """
    if settings.is_tariffs_mode() and not settings.is_multi_tariff_enabled():
        return CB_PAY
    return 'subscription_extend' if has_subscription else 'menu_buy'


def get_compact_main_menu_keyboard(
    language: str = DEFAULT_LANGUAGE,
    *,
    is_admin: bool = False,
    is_moderator: bool = False,
    has_subscription: bool = False,
    subscription_is_active: bool = False,
    show_trial: bool = False,
    resume_callback: str | None = None,
    custom_buttons: list[InlineKeyboardButton] | None = None,
) -> InlineKeyboardMarkup:
    """Главное меню: одна кнопка в ряд.

    Без подписки «Мой ключ» и «Добавить устройство» скрыты: первым идёт
    «Оплатить VPN». «Мой ключ» виден для любой подписки (в т.ч. истёкшей —
    там есть продление), мастер устройства — только для активной.
    """
    texts = get_texts(language)
    rows: list[list[InlineKeyboardButton]] = []

    if show_trial:
        rows.append([InlineKeyboardButton(text=texts.MENU_TRIAL, callback_data='menu_trial')])

    rows.append(
        [
            InlineKeyboardButton(
                text=texts.t('COMPACT_MENU_PAY_BUTTON', '💳 Оплатить VPN'),
                callback_data=pay_button_callback(has_subscription=has_subscription),
            )
        ]
    )

    # Как и в обычном меню, промокод доступен всегда.
    rows.append([InlineKeyboardButton(text=texts.MENU_PROMOCODE, callback_data='menu_promocode')])

    if resume_callback:
        rows.append([InlineKeyboardButton(text=texts.RETURN_TO_SUBSCRIPTION_CHECKOUT, callback_data=resume_callback)])

    if has_subscription and subscription_is_active:
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.t('COMPACT_MENU_DEVICE_BUTTON', '⚙️ Добавить устройство'), callback_data=CB_DEVICE
                )
            ]
        )
    if has_subscription:
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.t('COMPACT_MENU_KEY_BUTTON', '🔑 Мой ключ'), callback_data='menu_subscription'
                )
            ]
        )

    if settings.is_referral_program_enabled():
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.t('COMPACT_MENU_REFERRAL_BUTTON', '👥 Позвать друга'), callback_data='menu_referrals'
                )
            ]
        )

    for button in custom_buttons or []:
        if isinstance(button, InlineKeyboardButton):
            rows.append([button])

    help_callback = 'menu_support' if settings.SUPPORT_MENU_ENABLED else 'menu_info'
    rows.append(
        [InlineKeyboardButton(text=texts.t('COMPACT_MENU_HELP_BUTTON', 'ℹ️ Помощь'), callback_data=help_callback)]
    )

    news_url = (settings.MAIN_MENU_COMPACT_NEWS_URL or '').strip()
    if news_url:
        rows.append([InlineKeyboardButton(text=texts.t('COMPACT_MENU_NEWS_BUTTON', '📣 Новости'), url=news_url)])

    if settings.is_language_selection_enabled():
        rows.append([InlineKeyboardButton(text=texts.MENU_LANGUAGE, callback_data='menu_language')])

    if is_admin:
        rows.append([InlineKeyboardButton(text=texts.MENU_ADMIN, callback_data='admin_panel')])
    elif is_moderator:
        rows.append([InlineKeyboardButton(text=texts.t('MODERATION_BUTTON'), callback_data='moderator_panel')])

    styles = {**DEFAULT_MAIN_MENU_STYLES, **settings.get_menu_button_styles()}
    return apply_button_styles(InlineKeyboardMarkup(inline_keyboard=rows), styles)


# ---------------------------------------------------------------- оплата


@dataclass(frozen=True)
class PeriodOption:
    period_days: int
    price_kopeks: int
    per_month_kopeks: int
    discount_percent: int
    callback_data: str


def build_period_options(prices: dict[int, int], callback_template: str) -> list[PeriodOption]:
    """Периоды с ценой в месяц и скидкой относительно самого короткого периода.

    База — цена за 30 дней самого короткого периода (обычно это и есть месяц).
    ``callback_template`` получает ``{period}``.
    """
    items = sorted((int(p), int(v)) for p, v in prices.items() if int(p) > 0 and int(v) > 0)
    if not items:
        return []

    base_days, base_price = items[0]
    base_per_month = base_price * 30 / base_days

    options = []
    for period, price in items:
        per_month = price * 30 / period
        discount = round((1 - per_month / base_per_month) * 100) if per_month < base_per_month else 0
        options.append(
            PeriodOption(
                period_days=period,
                price_kopeks=price,
                # До целых рублей: «167 ₽/мес», а не «166.67 ₽/мес».
                per_month_kopeks=round(per_month / 100) * 100,
                discount_percent=max(0, discount),
                callback_data=callback_template.format(period=period),
            )
        )
    return options


def get_compact_pay_keyboard(options: list[PeriodOption], language: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    """Одна кнопка на период: самый длинный — зелёный, средние — синие."""
    texts = get_texts(language)
    rows: list[list[InlineKeyboardButton]] = []
    last = len(options) - 1

    for index, option in enumerate(options):
        if last > 0 and index == last:
            icon_key, icon_default, style = 'COMPACT_PAY_ICON_LONG', '🔥', 'success'
        elif index == 0:
            icon_key, icon_default, style = 'COMPACT_PAY_ICON_SHORT', '📅', None
        else:
            icon_key, icon_default, style = 'COMPACT_PAY_ICON_MIDDLE', '⭐', 'primary'

        values = {
            'icon': texts.t(icon_key, icon_default),
            'period': format_period_description(option.period_days, language),
            'price': texts.format_price(option.price_kopeks),
            'per_month': texts.format_price(option.per_month_kopeks),
            'discount': option.discount_percent,
        }
        if option.discount_percent > 0:
            template = texts.t(
                'COMPACT_PAY_PERIOD_DISCOUNT_BUTTON', '{icon} {period} — {price} ({per_month}/мес) · −{discount}%'
            )
        else:
            template = texts.t('COMPACT_PAY_PERIOD_BUTTON', '{icon} {period} — {price}')
        rows.append(
            [InlineKeyboardButton(text=template.format(**values), callback_data=option.callback_data, style=style)]
        )

    rows.append(_back_to_profile(texts))
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------------------------------------------------------------- мастер устройства


def get_device_step1_keyboard(language: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    texts = get_texts(language)
    buttons = [
        InlineKeyboardButton(text=texts.t(key, default), callback_data=f'{CB_DEVICE}:{platform}')
        for platform, key, default in DEVICE_PLATFORMS
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append(_back_to_profile(texts))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def get_device_step2_keyboard(platform: str, language: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    texts = get_texts(language)
    rows: list[list[InlineKeyboardButton]] = []

    download_url = settings.get_happ_download_link(platform)
    if download_url:
        rows.append(
            [InlineKeyboardButton(text=texts.t('COMPACT_DEVICE_DOWNLOAD_BUTTON', '⬇️ Скачать Happ'), url=download_url)]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text=texts.t('COMPACT_DEVICE_DONE_BUTTON', '✅ Готово'),
                callback_data=CB_DEVICE_CONNECT,
                style='success',
            )
        ]
    )
    if platform == 'ios':
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.t('COMPACT_DEVICE_COUNTRY_HELP_BUTTON', '⚠️ Страна не меняется'),
                    callback_data=f'{CB_DEVICE_HELP}:{platform}',
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text=texts.t('COMPACT_DEVICE_CHANGE_BUTTON', '↩️ Сменить устройство'), callback_data=CB_DEVICE
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def get_device_help_keyboard(platform: str, language: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    texts = get_texts(language)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_support_button(texts)],
            [InlineKeyboardButton(text=texts.BACK, callback_data=f'{CB_DEVICE}:{platform}')],
        ]
    )


def get_device_step3_keyboard(connect_url: str | None, language: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    texts = get_texts(language)
    rows: list[list[InlineKeyboardButton]] = []
    if connect_url:
        rows.append(
            [InlineKeyboardButton(text=texts.t('COMPACT_DEVICE_CONNECT_BUTTON', '⚡ Подключить'), url=connect_url)]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text=texts.t('COMPACT_DEVICE_WORKS_BUTTON', '✅ Всё работает'),
                callback_data='back_to_menu',
                style='success',
            )
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                text=texts.t('COMPACT_DEVICE_TROUBLE_BUTTON', '❗ Что-то не так'),
                callback_data=CB_DEVICE_TROUBLE,
                style='danger',
            )
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                text=texts.t('COMPACT_DEVICE_CHANGE_BUTTON', '↩️ Сменить устройство'), callback_data=CB_DEVICE
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def get_device_trouble_keyboard(language: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    texts = get_texts(language)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_support_button(texts)],
            [InlineKeyboardButton(text=texts.BACK, callback_data=CB_DEVICE_CONNECT)],
            _back_to_profile(texts),
        ]
    )


def get_no_subscription_keyboard(language: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    texts = get_texts(language)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=texts.t('COMPACT_MENU_PAY_BUTTON', '💳 Оплатить VPN'),
                    callback_data=pay_button_callback(has_subscription=False),
                    style='primary',
                )
            ],
            _back_to_profile(texts),
        ]
    )


# ---------------------------------------------------------------- рефералы


def get_compact_referral_keyboard(
    referral_link: str, language: str = DEFAULT_LANGUAGE, *, show_history: bool = True
) -> InlineKeyboardMarkup:
    texts = get_texts(language)
    share_query = urlencode(
        {'url': referral_link, 'text': texts.t('REFERRAL_SHARE_TEXT', '🎉 Присоединяйся к VPN сервису!')},
        quote_via=quote,
    )
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=texts.t('COMPACT_REFERRAL_SHARE_BUTTON', '📤 Переслать ссылку'),
                url=f'https://t.me/share/url?{share_query}',
                style='primary',
            )
        ]
    ]
    # CopyTextButton.text — не длиннее 256 символов.
    if len(referral_link) <= 256:
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.t('COMPACT_REFERRAL_COPY_BUTTON', '🔗 Скопировать ссылку'),
                    copy_text=types.CopyTextButton(text=referral_link),
                )
            ]
        )
    if show_history:
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.t('COMPACT_REFERRAL_HISTORY_BUTTON', '⭐ История наград'),
                    callback_data='referral_analytics',
                )
            ]
        )
    if settings.is_referral_reward_kind_choice_enabled() or settings.is_referral_days_target_choice_enabled():
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.t('REFERRAL_REWARD_SETTINGS_BUTTON', '⚙️ Настройки наград'),
                    callback_data='referral_reward_settings',
                )
            ]
        )
    if settings.is_referral_withdrawal_enabled():
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.t('REFERRAL_WITHDRAWAL_BUTTON', '💸 Запросить вывод'),
                    callback_data='referral_withdrawal',
                )
            ]
        )
    rows.append(_back_to_profile(texts))
    return InlineKeyboardMarkup(inline_keyboard=rows)
