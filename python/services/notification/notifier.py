from collections import OrderedDict
from dataclasses import replace
from time import monotonic

from aiogram import Bot
from aiogram.types import InputMediaPhoto, MediaUnion
from services.models import Ad, Query
from services.kufar import KufarService
from services.notification import NotificationFormatter
from services.cache_manager import CacheManager
from utils.logger import Logger


class NotificationService:
    def __init__(self, bot: Bot, kufar_service: KufarService):
        self.bot = bot
        self.kufar_service = kufar_service
        # The single notification worker shares successful detail responses across chats.
        self.details: OrderedDict[int, tuple[float, Ad | None]] = OrderedDict()
        self.cache_manager = CacheManager()
        self.notification_formatter = NotificationFormatter()

    async def send(self, query: Query, ads: list[Ad] | None) -> None:
        if ads is None:
            return

        for ad in ads:
            if (
                self.cache_manager.is_ad_cached(query.chat_id, ad.ad_id)
                or not query.enabled
            ):
                continue
            try:
                enriched = await self._with_description(ad)
                if enriched is not None:
                    await self._send_ad(query, enriched)
            except Exception as error:
                Logger.error(
                    query.chat_id,
                    f"Отправка query-id={query.query_id}, ad_id={ad.ad_id}: {type(error).__name__}",
                )

    async def _with_description(self, ad: Ad) -> Ad | None:
        cached = self.details.get(ad.ad_id)
        if cached and monotonic() - cached[0] < 300:
            self.details.move_to_end(ad.ad_id)
            detail = cached[1]
        else:
            try:
                detail = await self.kufar_service.get_ad_by_id(ad.ad_id)
            except Exception as error:
                Logger.warning(
                    None,
                    f"Описание ad_id={ad.ad_id} недоступно: {type(error).__name__}; использую данные поиска",
                )
                return ad
            self.details[ad.ad_id] = (monotonic(), detail)
            self.details.move_to_end(ad.ad_id)
            if len(self.details) > 1024:
                self.details.popitem(last=False)

        if detail is None:
            Logger.info(None, f"Объявление ad_id={ad.ad_id} больше недоступно")
            return None
        # Preserve the search response's json_id and other notification fields.
        return replace(ad, body=detail.body, body_short=detail.body_short or ad.body_short)

    async def _send_ad(self, query: Query, ad: Ad) -> None:
        text = self.notification_formatter.format_ad(ad, query)
        if not ad.images:
            await self.bot.send_message(
                chat_id=query.chat_id, text=text, parse_mode="HTML"
            )
        elif len(ad.images) == 1:
            await self.bot.send_photo(
                chat_id=query.chat_id, photo=ad.images[0].url, caption=text, parse_mode="HTML"
            )
        else:
            media: list[MediaUnion] = [
                InputMediaPhoto(
                    media=ad.images[0].url, caption=text, parse_mode="HTML"
                )
            ]
            for image in ad.images[1:10]:  # first 10 pictures
                media.append(InputMediaPhoto(media=image.url))
            await self.bot.send_media_group(chat_id=query.chat_id, media=media)

        Logger.info(query.chat_id, f"Отправлено query-id={query.query_id}, ad_id={ad.ad_id}")
        self.cache_manager.save_ad(ad, query.query_id)
        self.cache_manager.save_cached_data(query.chat_id, ad.ad_id)
