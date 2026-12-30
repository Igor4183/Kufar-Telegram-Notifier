import asyncio
import heapq
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

import aiohttp
from aiogram import Bot

from services.config_manager import ConfigManager, file_version
from services.database import Database
from services.kufar import KufarService
from services.models import Ad, Query
from services.notification import NotificationService
from services.query_manager import QueryManager
from utils.logger import Logger


@dataclass
class Job:
    query: Query
    delay: int
    window: int
    due: float
    url: str
    last_start: float | None = None
    failures: int = 0

    def schedule(self, started: float, failed: bool):
        self.last_start = started
        self.failures = min(self.failures + 1, 5) if failed else 0
        # No immediate retry loop, even when the response took longer than delay.
        interval = self.delay
        if failed:
            interval += min(300, self.delay * (2**self.failures - 1))
        self.due = started + interval
        now = time.monotonic()
        if self.due <= now:
            self.due += (int((now - self.due) // interval) + 1) * interval


def retry_after(value: str | None) -> float:
    if value:
        try:
            if value.isdecimal():
                return float(int(value))
            return max(0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            pass
    return 0


class Scheduler:
    def __init__(self, bot: Bot, session: aiohttp.ClientSession):
        self.config = ConfigManager()
        self.query_manager = QueryManager(Database(), self.config)
        self.kufar_service = KufarService(session)
        self.notification_service = NotificationService(bot)
        self.notifications: asyncio.Queue[tuple[Query, list[Ad]]] = asyncio.Queue(maxsize=256)
        self.jobs: dict[int, Job] = {}
        # A single heap entry per distinct HTTP request.
        self.groups: dict[str, list[Job]] = {}
        self.queue: list[tuple[float, int, str]] = []
        self.version = object()
        self.last_start = float("-inf")
        self.blocked_until = 0.0
        self.stopped = asyncio.Event()

    def refresh(self):
        changed = self.config.reload_if_changed()
        version = file_version(self.query_manager.path)
        if not changed and version == self.version:
            return
        self.version = version
        now = time.monotonic()
        jobs = {}
        groups = {}
        try:
            for query in self.query_manager.get_queries(None):
                if not query.enabled:
                    continue
                qid = query.query_id
                if type(qid) is not int or qid in jobs:
                    raise ValueError("Invalid or duplicate query-id")
                url = self.kufar_service.url_builder.build_url(query)
                delay = query.delay if query.delay is not None else self.config.default_delay
                window = query.merge_window
                if window is None:
                    window = self.config.default_merge_window
                job = Job(query, delay, window, now, url)
                old = self.jobs.get(qid)
                if old and old.query.chat_id == query.chat_id and old.url == url:
                    job.last_start = old.last_start
                    job.failures = old.failures
                    job.due = old.due
                    if old.delay != delay and old.last_start is not None:
                        job.due = old.last_start + delay
                jobs[qid] = job
                groups.setdefault(url, []).append(job)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as error:
            Logger.error(None, f"queries.json: {type(error).__name__}, оставлено прежнее расписание")
            return

        self.jobs = jobs
        self.groups = groups
        self.queue = [self._entry(url) for url in groups]
        heapq.heapify(self.queue)
        Logger.info(None, f"Расписание обновлено: запросов {len(jobs)}, групп {len(groups)}")

    def _entry(self, url: str) -> tuple[float, int, str]:
        due, qid = min((job.due, job.query.query_id) for job in self.groups[url])
        return due, qid, url

    async def _deliver(self):
        while True:
            query, ads = await self.notifications.get()
            try:
                current = self.jobs.get(query.query_id)
                if current and current.query == query:
                    await self.notification_service.send(query, ads)
                else:
                    Logger.info(query.chat_id, f"Устаревшая отправка query-id={query.query_id}")
            except Exception as error:
                Logger.error(query.chat_id, f"Telegram query-id={query.query_id}: {type(error).__name__}")
            finally:
                self.notifications.task_done()

    async def _poll(self, url: str):
        started = time.monotonic()
        self.last_start = started
        batch = [
            job for job in self.groups[url]
            if job.due <= started or (not job.failures and job.due - job.window <= started)
        ]
        ids = [job.query.query_id for job in batch]
        failed = False
        ads = []
        Logger.info(None, f"Kufar запрос query-id={ids}")
        try:
            ads = await self.kufar_service.get_ads(batch[0].query)
        except aiohttp.ClientResponseError as error:
            failed = error.status in (408, 429) or error.status >= 500
            if error.status == 429:
                pause = retry_after((error.headers or {}).get("Retry-After"))
                self.blocked_until = time.monotonic() + pause
            Logger.warning(None, f"Kufar query-id={ids}: HTTP {error.status}")
        except (asyncio.TimeoutError, aiohttp.ClientError) as error:
            failed = True
            Logger.warning(None, f"Kufar query-id={ids}: {type(error).__name__}")
        except Exception as error:
            failed = True
            Logger.error(None, f"Kufar query-id={ids}: {type(error).__name__}")
        else:
            elapsed = time.monotonic() - started
            Logger.info(None, f"Kufar query-id={ids}: объявлений {len(ads)}, {elapsed:.2f} с")

        for job in batch:
            job.schedule(started, failed)
            if failed:
                wait = max(self.blocked_until, job.due) - time.monotonic()
                Logger.warning(None, f"query-id={job.query.query_id}: следующая попытка через {wait:.1f} с")
        heapq.heappush(self.queue, self._entry(url))
        if ads:
            for job in batch:
                if self.notifications.full():
                    Logger.warning(None, "Очередь Telegram заполнена, ожидаю освобождения")
                await self.notifications.put((job.query, ads))

    async def run(self):
        worker = asyncio.create_task(self._deliver())
        Logger.info(None, "Планировщик запущен")
        try:
            while not self.stopped.is_set():
                self.refresh()
                wait = 1.0
                if self.queue:
                    due, _, url = self.queue[0]
                    earliest = self.last_start + self.config.kufar_min_execution_time
                    wait = max(due, earliest, self.blocked_until) - time.monotonic()
                    if wait <= 0:
                        heapq.heappop(self.queue)
                        await self._poll(url)
                        continue
                try:
                    await asyncio.wait_for(self.stopped.wait(), timeout=min(wait, 1))
                except asyncio.TimeoutError:
                    pass
        finally:
            try:
                await asyncio.wait_for(self.notifications.join(), timeout=5)
            except asyncio.TimeoutError:
                Logger.warning(None, "Telegram: не все уведомления отправлены за 5 с")
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            self.query_manager.database.close()
            self.notification_service.cache_manager.database.close()
            Logger.info(None, f"Планировщик остановлен, в очереди Telegram: {self.notifications.qsize()}")

    def stop(self):
        self.stopped.set()
