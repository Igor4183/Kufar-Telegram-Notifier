import asyncio
import shutil
import sqlite3

from datetime import datetime, timedelta
from pathlib import Path

from services.config_manager import ConfigManager
from services.path_manager import PathManager
from utils.logger import Logger


class BackupManager:
    def __init__(self):
        self.config_manager = ConfigManager()
        self.path_manager = PathManager()
        self.lock = asyncio.Lock()

    async def create_backup(self) -> Path:
        async with self.lock:
            return await asyncio.to_thread(self._create_backup)

    def _create_backup(self, cleanup: bool = True) -> Path:
        self.path_manager.backups_path.mkdir(parents=True, exist_ok=True)

        date = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
        backup_path = self.path_manager.backups_path / date
        backup_path.mkdir()

        try:
            source = sqlite3.connect(self.path_manager.database_path)
            destination = sqlite3.connect(backup_path / "bot.db")

            try:
                source.backup(destination)
            finally:
                destination.close()
                source.close()

            shutil.copy2(self.path_manager.config_path, backup_path / "config.json")

        except Exception as error:
            shutil.rmtree(backup_path, ignore_errors=True)
            Logger.error(0, f"Ошибка создания бэкапа: {error}")
            raise

        Logger.info(0, f"Создан бэкап: {backup_path}")

        if cleanup:
            try:
                self._delete_old_backups()
            except Exception as error:
                Logger.error(0, f"Ошибка очистки старых бэкапов: {error}")

        return backup_path

    def get_backups(self) -> list[Path]:
        if not self.path_manager.backups_path.exists():
            return []

        return sorted(
            [
                backup
                for backup in self.path_manager.backups_path.iterdir()
                if backup.is_dir()
                and (backup / "bot.db").is_file()
                and (backup / "config.json").is_file()
            ],
            key=lambda backup: backup.name,
            reverse=True,
        )

    def _delete_old_backups(self) -> None:
        lifetime = self.config_manager.backup_livetime

        if lifetime <= 0:
            return

        deadline = datetime.now() - timedelta(days=lifetime)

        for backup in self.path_manager.backups_path.iterdir():
            if not backup.is_dir():
                continue

            created_at = datetime.fromtimestamp(backup.stat().st_mtime)

            if created_at < deadline:
                shutil.rmtree(backup)
                Logger.info(0, f"Удалён старый бэкап: {backup.name}")

    def _restore_files(self, backup_path: Path) -> None:
        source = sqlite3.connect(backup_path / "bot.db")
        destination = sqlite3.connect(self.path_manager.database_path)

        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()

        temp_config = self.path_manager.config_path.with_name(
            self.path_manager.config_path.name + ".restore.tmp"
        )

        try:
            shutil.copy2(backup_path / "config.json", temp_config)
            temp_config.replace(self.path_manager.config_path)
        finally:
            if temp_config.exists():
                temp_config.unlink()

    def _restore_backup(self, backup_name: str) -> Path:
        if not backup_name or Path(backup_name).name != backup_name:
            raise ValueError("Некорректное имя бэкапа")

        backup_path = self.path_manager.backups_path / backup_name

        if (
            not backup_path.is_dir()
            or backup_path.parent.resolve() != self.path_manager.backups_path.resolve()
            or not (backup_path / "bot.db").is_file()
            or not (backup_path / "config.json").is_file()
        ):
            raise FileNotFoundError(f"Бэкап не найден или повреждён: {backup_name}")

        # Создаём резервную копию текущего состояния.
        # cleanup=False — выбранный старый бэкап не должен удалиться
        # во время очистки по сроку хранения.
        rollback_path = self._create_backup(cleanup=False)

        try:
            self._restore_files(backup_path)
        except Exception as error:
            Logger.error(0, f"Ошибка восстановления {backup_name}: {error}")

            try:
                self._restore_files(rollback_path)
                Logger.info(0, f"Исходное состояние восстановлено из {rollback_path.name}")
            except Exception as rollback_error:
                Logger.error(0, f"Критическая ошибка отката: {rollback_error}")
                raise RuntimeError(
                    f"Восстановление не удалось: {error}. "
                    f"Откат также не удался: {rollback_error}"
                ) from rollback_error

            raise

        Logger.info(0, f"Восстановлен бэкап: {backup_name}")
        return rollback_path

    async def restore_backup(self, backup_name: str) -> Path:
        async with self.lock:
            return await asyncio.to_thread(self._restore_backup, backup_name)

    async def run(self) -> None:
        while True:
            now = datetime.now()
            backup_time = self.config_manager.backup_time

            target = now.replace(hour=0, minute=0, second=0, microsecond=0)
            target += timedelta(minutes=backup_time)

            if target <= now:
                target += timedelta(days=1)

            await asyncio.sleep((target - now).total_seconds())

            try:
                await self.create_backup()
            except Exception as error:
                Logger.error(0, f"Ошибка автоматического бэкапа: {error}")