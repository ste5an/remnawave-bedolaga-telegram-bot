"""Цвета кнопок классического меню по callback_data (настройка MENU_BUTTON_STYLES).

Формат значения — ``callback:style`` через запятую или JSON-объект
``{"callback": "style"}``. Неизвестные стили и мусорные пары молча
пропускаются: опечатка в настройке не должна ронять меню.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


VALID_STYLES = frozenset({'primary', 'success', 'danger'})

# Кнопка «Подключиться» в режимах link/miniapp — url/web_app без callback_data;
# её стиль берётся из этого ключа.
CONNECT_STYLE_KEY = 'subscription_connect'


def parse_button_styles(raw: str | None) -> dict[str, str]:
    """Разобрать значение настройки в ``{callback_data: style}``."""
    value = (raw or '').strip()
    if not value:
        return {}

    pairs: list[tuple[object, object]] = []
    if value.startswith('{'):
        try:
            data = json.loads(value)
        except ValueError:
            return {}
        if not isinstance(data, dict):
            return {}
        pairs = list(data.items())
    else:
        for chunk in value.split(','):
            key, sep, style = chunk.partition(':')
            if sep:
                pairs.append((key, style))

    result: dict[str, str] = {}
    for key, style in pairs:
        if not isinstance(key, str) or not isinstance(style, str):
            continue
        key = key.strip()
        style = style.strip().lower()
        if key and style in VALID_STYLES:
            result[key] = style
    return result


def _style_key(button: InlineKeyboardButton, text_aliases: Mapping[str, str]) -> str | None:
    if button.callback_data:
        # Мультитариф добавляет к callback суффикс ':<sub_id>'.
        return button.callback_data.split(':', 1)[0]
    return text_aliases.get(button.text)


def apply_button_styles(
    markup: InlineKeyboardMarkup,
    styles: Mapping[str, str],
    *,
    text_aliases: Mapping[str, str] | None = None,
) -> InlineKeyboardMarkup:
    """Раскрасить кнопки без стиля по карте ``styles``.

    Кнопки, у которых стиль уже задан кодом, не трогаются. ``text_aliases``
    сопоставляет текст кнопки без callback_data (url/web_app) ключу карты.
    """
    if not styles:
        return markup

    aliases = text_aliases or {}
    changed = False
    rows: list[list[InlineKeyboardButton]] = []
    for row in markup.inline_keyboard:
        new_row: list[InlineKeyboardButton] = []
        for button in row:
            style = None if button.style else styles.get(_style_key(button, aliases) or '')
            if style:
                button = button.model_copy(update={'style': style})
                changed = True
            new_row.append(button)
        rows.append(new_row)

    if not changed:
        return markup
    return InlineKeyboardMarkup(inline_keyboard=rows)
