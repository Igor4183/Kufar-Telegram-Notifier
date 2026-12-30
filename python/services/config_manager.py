import fcntl
import json
from pathlib import Path
from urllib.parse import urlsplit

from services.path_manager import PathManager
from utils.logger import Logger


def file_version(path: Path):
    try:
        stat = path.stat()
        return stat.st_ino, stat.st_mtime_ns, stat.st_size
    except OSError:
        return None


def seconds(value: int, name: str, *, allow_zero: bool = False) -> int:
    if type(value) is not int or value < (0 if allow_zero else 1) or value > 2**63 - 1:
        raise ValueError(f"Некорректный интервал {name}")
    return value


class ConfigManager:
    """One shared configuration for handlers, scheduler and background services."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            instance = super().__new__(cls)
            instance.path = PathManager().config_path
            instance.version = file_version(instance.path)
            instance.update_params()
            cls._instance = instance
        return cls._instance

    def reload_if_changed(self) -> bool:
        version = file_version(self.path)
        if version == self.version:
            return False
        self.version = version
        try:
            self.update_params()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            reason = type(error).__name__
            if isinstance(error, (KeyError, json.JSONDecodeError)):
                reason = str(error)
            elif str(error).startswith("Некорректный интервал"):
                reason = str(error)
            Logger.error(None, f"config.json: {reason}, оставлены прежние настройки")
            return False
        Logger.info(
            None,
            f"config.json обновлён: delay={self.default_delay}, "
            f"merge-window={self.default_merge_window}, timeout={self.kufar_timeout_api}, "
            f"min-gap={self.kufar_min_execution_time}, save-json={self.save_kufar_jsons}",
        )
        return True

    def update_params(self):
        with self.path.open(encoding="utf-8") as file:
            fcntl.flock(file, fcntl.LOCK_SH)
            config = json.load(file)

        constants = config["constants"]
        api = config["kufar-api"]
        # Accept the previous full search endpoint on existing installations.
        if api.rstrip("?") == "https://searchapi.kufar.by/v1/search/rendered-paginated":
            api = "https://api.kufar.by/search-api/v2/"
        parts = urlsplit(api)
        if (
            parts.scheme != "https" or not parts.hostname or parts.query or parts.fragment
            or parts.username is not None or parts.port == 0
        ):
            raise ValueError("kufar-api")
        save = constants["save-kufar-jsons"]
        if type(save) is not bool:
            raise ValueError("save-kufar-jsons")

        for key in ("default-limit", "default-max-queries", "kufar-default-max-price",
                    "backup-time", "backup-livetime"):
            if type(constants[key]) is not int or constants[key] < 0:
                raise ValueError(key)
        window = constants.get("default-merge-window", 5)
        timeout = constants.get("kufar-timeout-api", constants.get("kufar-timeout"))
        # Build everything before publishing so a failed reload cannot mix versions.
        settings = dict(
            bot_token=config["bot-token"],
            support_chat_id=config["support-chat-id"],
            admin_chat_id=config["admin-chat-id"],
            limit_coefficient=config["limit-coefficient"],
            kufar_api=api.rstrip("/") + "/",
            default_delay=seconds(constants["default-delay"], "default-delay"),
            default_merge_window=seconds(window, "default-merge-window", allow_zero=True),
            default_max_queries=constants["default-max-queries"],
            default_limit=constants["default-limit"],
            kufar_default_max_price=constants["kufar-default-max-price"],
            kufar_timeout_api=seconds(timeout, "kufar-timeout-api"),
            kufar_min_execution_time=seconds(
                constants["kufar-min-execution-time"], "kufar-min-execution-time", allow_zero=True
            ),
            backup_time=constants["backup-time"],
            backup_livetime=constants["backup-livetime"],
            save_kufar_jsons=save,
        )
        if hasattr(self, "bot_token") and settings["bot_token"] != self.bot_token:
            Logger.warning(None, "Смена токена Telegram требует перезапуска")
            settings["bot_token"] = self.bot_token
        self.__dict__.update(settings)
