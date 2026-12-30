import asyncio
import json
import os
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
from threading import Lock

import aiohttp

from datetime import datetime
from typing import Any
from yarl import URL

from services.models import Query, Ad, Image, AccountParameter, AdParameter
from services.config_manager import ConfigManager
from services.path_manager import PathManager
from utils.logger import Logger


class JsonArchive:
    """Scan once on first use, then reserve each number with exclusive creation."""

    def __init__(self, path: Path):
        self.path = path
        self.next_id = None
        self.lock = Lock()

    def save(self, data: dict) -> int:
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        with self.lock:
            self.path.mkdir(parents=True, exist_ok=True)
            if self.next_id is None:
                with os.scandir(self.path) as entries:
                    self.next_id = 1 + max(
                        (int(e.name[:-5]) for e in entries
                         if e.name.endswith(".json") and e.name[:-5].isdecimal()),
                        default=0,
                    )
                Logger.info(None, f"Архив Kufar: следующий номер {self.next_id}")
            while True:
                number = self.next_id
                self.next_id += 1
                path = self.path / f"{number}.json"
                try:
                    file = path.open("x", encoding="utf-8")
                except FileExistsError:
                    continue
                try:
                    with file:
                        file.write(payload)
                except OSError:
                    path.unlink(missing_ok=True)
                    raise
                return number


def retry_after(value: str | None) -> float:
    if value:
        try:
            if value.isdecimal():
                return float(int(value))
            return max(0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            pass
    return 0


class KufarService:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session
        self.config_manager = ConfigManager()
        self.archive = JsonArchive(PathManager().kufar_jsons)
        self.url_builder = UrlBuilder(self.config_manager)
        self.ad_parser = AdParser()
        self.request_lock = asyncio.Lock()
        self.last_start = float("-inf")
        self.last_search_start = float("-inf")
        self.blocked_until = 0.0

    @property
    def next_request_at(self) -> float:
        return max(
            self.last_start + self.config_manager.kufar_min_execution_time,
            self.blocked_until,
        )

    async def _fetch(self, url: str, context: str, *, search: bool = False) -> tuple[dict, int | None]:
        # Search and item requests share the same pacing and HTTP 429 cooldown.
        async with self.request_lock:
            while (wait := self.next_request_at - time.monotonic()) > 0:
                await asyncio.sleep(min(wait, 1))
            self.last_start = time.monotonic()
            if search:
                self.last_search_start = self.last_start
            try:
                async with self.session.get(url, timeout=self.config_manager.kufar_timeout_api) as response:
                    response.raise_for_status()
                    data = await response.json()
            except aiohttp.ClientResponseError as error:
                if error.status == 429:
                    pause = max(5, retry_after((error.headers or {}).get("Retry-After")))
                    self.blocked_until = time.monotonic() + pause
                    Logger.warning(None, f"Kufar HTTP 429: общая пауза {pause:.1f} с")
                raise

        if not isinstance(data, dict):
            raise ValueError("Invalid Kufar response")
        json_id = None
        if self.config_manager.save_kufar_jsons:
            try:
                json_id = await asyncio.to_thread(self.archive.save, data)
                Logger.info(None, f"{context}: сохранён {json_id}.json")
            except (OSError, ValueError) as error:
                Logger.error(None, f"{context}: ошибка архива {type(error).__name__} {error}")
        if data.get("error"):
            raise ValueError("Kufar API error")
        return data, json_id

    async def get_ads(self, query: Query) -> list[Ad]:
        url = self.url_builder.build_url(query)
        data, json_id = await self._fetch(url, f"query-id={query.query_id}", search=True)
        return self.ad_parser.get_ads(data, json_id)

    async def get_ad_by_id(self, ad_id: int) -> Ad | None:
        url = f"{self.config_manager.kufar_api}item/{int(ad_id)}/rendered?lang=ru"
        try:
            data, json_id = await self._fetch(url, f"ad_id={ad_id}")
            ad = self.ad_parser.parse_ad(data["result"], json_id)
            if ad.ad_id != ad_id:
                raise ValueError("Kufar returned a different ad_id")
        except aiohttp.ClientResponseError as error:
            Logger.warning(None, f"ad_id={ad_id}: HTTP {error.status}")
            if error.status == 404:
                return None
            raise
        except Exception as error:
            Logger.error(None, f"ad_id={ad_id}: {type(error).__name__}")
            raise
        Logger.info(None, f"Получено объявление ad_id={ad_id}")
        return ad


class UrlBuilder:
    def __init__(self, config_manager: ConfigManager):
        self.config_manager = config_manager

    def build_url(self, query: Query) -> str:
        endpoint = self.config_manager.kufar_api + "search/rendered-paginated"
        if query.url is not None:
            # Existing queries store a raw query string, sometimes with a leading '?'.
            return str(URL(endpoint + "?" + query.url.lstrip("?")))
        return str(URL(endpoint).with_query(self.build_search_params(query)))

    def _add_parameter(
        self, params: dict[str, Any], parameter: str, value: Any
    ) -> None:
        if value is not None:
            params[parameter] = value

    def _add_boolean_parameter(
        self, params: dict[str, Any], parameter: str, value: bool | None
    ) -> None:
        if value is True:
            params[parameter] = "1"

    def _build_price(self, query: Query, default_max_price: int) -> str | None:
        if query.price_min is None and query.price_max is None:
            return None

        minimum = 0 if query.price_min is None else query.price_min * 100
        maximum = (
            default_max_price if query.price_max is None else query.price_max * 100
        )

        return f"r:{minimum},{maximum}"

    def _build_sort(self, query: Query) -> str | None:
        if query.sort_type == 1:
            return "prc.d"

        if query.sort_type == 2:
            return "prc.a"

        return None

    def build_search_params(self, query: Query) -> dict[str, Any]:
        params: dict[str, Any] = {}

        self._add_parameter(params, "query", query.tag)
        self._add_parameter(params, "lang", query.language)
        self._add_parameter(params, "size", query.limit)
        self._add_parameter(
            params,
            "prc",
            self._build_price(
                query,
                self.config_manager.kufar_default_max_price,
            ),
        )
        self._add_parameter(params, "cur", query.currency)
        self._add_parameter(params, "cat", query.sub_category)
        self._add_parameter(params, "prn", query.category)

        self._add_boolean_parameter(params, "ot", query.only_title_search)
        self._add_boolean_parameter(params, "dle", query.kufar_delivery_required)
        self._add_boolean_parameter(params, "sde", query.kufar_payment_required)
        self._add_boolean_parameter(params, "hlv", query.kufar_halva_required)
        self._add_boolean_parameter(params, "oph", query.only_with_photos)
        self._add_boolean_parameter(params, "ovi", query.only_with_videos)
        self._add_boolean_parameter(params, "pse", query.only_with_exchange_available)

        self._add_parameter(params, "sort", self._build_sort(query))
        self._add_parameter(params, "cnd", query.condition)
        self._add_parameter(params, "cmp", query.seller_type)
        self._add_parameter(params, "rgn", query.region)

        if query.areas:
            params["ar"] = f"v.or:{','.join(map(str, query.areas))}"

        return params


class AdParser:
    def get_ads(self, data: dict[str, Any], json_id: int | None) -> list[Ad]:
        payload = data.get("result", data)
        items = payload["ads"] if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise ValueError("Invalid Kufar ads")
        ads = []
        for index, item in enumerate(items):
            try:
                ads.append(self.parse_ad(item, json_id))
            except (TypeError, ValueError, KeyError, AttributeError) as error:
                Logger.warning(
                    None,
                    f"Kufar json_id={json_id}, запись {index}: {type(error).__name__}",
                )
        if items and not ads:
            raise ValueError("No valid Kufar ads")
        return ads

    def parse_ad(self, data: dict[str, Any], json_id: int | None) -> Ad:
        return Ad(
            account_id=data.get("account_id", -1),
            ad_id=int(data["ad_id"]),
            json_id=json_id,
            ad_link=data.get("ad_link"),
            type=data.get("type"),
            subject=data.get("subject"),
            body=data.get("body"),
            body_short=data.get("body_short"),
            list_time=self._parse_datetime(data.get("list_time", 0)),
            price_byn=data.get("price_byn"),
            price_usd=data.get("price_usd"),
            currency=data.get("currency"),
            remuneration_type=data.get("remuneration_type"),
            category=data.get("category"),
            company_ad=data.get("company_ad"),
            images=[self._parse_image(image) for image in data.get("images", [])],
            account_parameters=[
                self._parse_account_parameter(parameter)
                for parameter in data.get("account_parameters", [])
            ],
            ad_parameters=[
                self._parse_ad_parameter(parameter)
                for parameter in data.get("ad_parameters", [])
            ],
            is_mine=data.get("is_mine"),
            phone_hidden=data.get("phone_hidden"),
        )

    def _parse_account_parameter(self, data: dict[str, Any]) -> AccountParameter:
        return AccountParameter(
            label=data.get("pl"),
            value_label=data.get("vl"),
            parameter=data["p"],
            value=data["v"],
            parameter_url=data.get("pu"),
        )

    def _parse_ad_parameter(self, data: dict[str, Any]) -> AdParameter:
        return AdParameter(
            label=data.get("pl"),
            value_label=data.get("vl"),
            parameter=data["p"],
            value=data["v"],
            parameter_url=data.get("pu"),
        )

    def _parse_image(self, data: dict[str, Any]) -> Image:
        return Image(
            id=data["id"],
            media_storage=data["media_storage"],
            path=data["path"],
            yams_storage=data["yams_storage"],
        )

    def _parse_datetime(self, value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
