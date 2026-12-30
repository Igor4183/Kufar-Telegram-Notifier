import asyncio
import aiohttp

from aiogram import Bot, Dispatcher
from handlers import start, settings, feedback, admin
from services.config_manager import ConfigManager
from services.scheduler import Scheduler


async def main():
    config_manager = ConfigManager()

    bot = Bot(config_manager.bot_token)
    dp = Dispatcher()

    dp.include_router(start.router)
    dp.include_router(settings.router)
    dp.include_router(feedback.router)
    dp.include_router(admin.router)

    async with bot, aiohttp.ClientSession() as session:
        scheduler = Scheduler(bot, session)
        scheduler_task = asyncio.create_task(scheduler.run())
        backup_task = asyncio.create_task(admin.backup_manager.run())

        try:
            await dp.start_polling(bot, close_bot_session=False)
        finally:
            scheduler.stop()
            scheduler_task.cancel()
            backup_task.cancel()

            await asyncio.gather(backup_task, return_exceptions=True)
            try:
                await scheduler_task
            except asyncio.CancelledError:
                pass


if __name__ == "__main__":
    asyncio.run(main())
