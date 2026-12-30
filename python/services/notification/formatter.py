from html import escape

from services.models import Ad, Query


def telegram_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def shorten(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if telegram_length(text) <= limit:
        return text
    result = []
    remaining = limit - 1
    for char in text:
        size = telegram_length(char)
        if size > remaining:
            break
        result.append(char)
        remaining -= size
    return "".join(result).rstrip() + "…"


class NotificationFormatter:
    @staticmethod
    def format_ad(ad: Ad, query: Query) -> str:
        limit = 1024 if ad.images else 4096
        title = shorten(ad.title or "Без названия", 180)
        date = ad.list_time.strftime("%a %b %d %H:%M:%S %Y")
        seller = ad.get_account_parameter("name")
        seller_name = shorten(str(seller.value) if seller and seller.value else "Не указан", 80)
        price = int(ad.price_byn) / 100 if ad.price_byn is not None else 0
        price_text = f"{price:.2f} BYN"
        metadata = (
            f"{seller_name}\n{date}\n"
            f"{'Телефон скрыт' if ad.phone_hidden else 'Телефон не скрыт'}\n"
            f"Количество фотографий в объявлении: {len(ad.images)}\n"
        )
        tag = shorten(query.tag.lower().replace(" ", "_"), 80) if query.tag else ""
        footer = f"\n#{tag}" if tag else ""
        normal_link = "Открыть объявление на Kufar"
        full_link = "Полное описание читать по ссылке"
        url = escape(ad.link or f"https://www.kufar.by/item/{ad.ad_id}", quote=True)

        description = (ad.body or "").strip()
        partial = False
        if not description:
            description = (ad.body_short or "").strip()
            partial = bool(description)

        fixed = telegram_length(
            f"{title}\n\n{price_text}\n\n{metadata}\n🔗 {normal_link}\n{footer}"
        )
        budget = max(0, min(limit * 3 // 4, limit - fixed - telegram_length(full_link) - 8))
        preview = shorten(description, budget)
        truncated = preview != description or partial

        text = f"<b>{escape(title)}</b>\n\n<b>{price_text}</b>\n"
        if preview or truncated:
            text += f"<blockquote expandable>{escape(preview)}"
            if truncated:
                text += f'\n<b><a href="{url}">{full_link}</a></b>'
            text += "</blockquote>\n\n"
        text += escape(metadata)
        text += f'\n🔗 <a href="{url}">{normal_link}</a>\n'
        return text + escape(footer)
