from aiogram import Router, F
from aiogram.fsm.state import State
from aiogram.filters import Command, StateFilter
from aiogram.types import Message, CallbackQuery, FSInputFile
from aiogram.fsm.context import FSMContext

from services.backup_manager import BackupManager
from services.database import Database
from services.config_manager import ConfigManager
from services.user_manager import UserManager
from services.query_manager import QueryManager
from utils.logger import Logger
from keyboards.admin import (
    admin_keyboard,
    admin_back_keyboard,
    admin_limits_keyboard,
    admin_log_format_keyboard,
    admin_backups_keyboard,
    admin_backup_restore_keyboard,
    admin_backup_confirm_keyboard,
)
from states.admin import Admin
from views.admin import update_admin_menu
from datetime import datetime

router = Router()

database = Database()
config_manager = ConfigManager()
backup_manager = BackupManager()
user_manager = UserManager(database)
query_manager = QueryManager(database, config_manager)

log_manager = Logger.log_manager


async def change_admin_menu(
    callback: CallbackQuery, state: FSMContext, admin_state: State
):
    if not isinstance(callback.message, Message):
        return

    await state.set_state(admin_state)

    await update_admin_menu(
        callback.message,
        state,
        user_manager,
        query_manager,
        config_manager,
        log_manager,
    )


@router.message(Command("admin"))
async def admin_command(message: Message, state: FSMContext):
    if message.chat.id != config_manager.admin_chat_id:
        Logger.warning(message.chat.id, "Попытка доступа к админ-панели")
        return

    Logger.info(message.chat.id, "/admin")

    await state.set_state(Admin.main)

    await message.answer(
        "🛠 Панель администратора",
        reply_markup=admin_keyboard(),
    )


@router.callback_query(Admin.main, F.data == "admin_users")
async def admin_users(callback: CallbackQuery, state: FSMContext):
    Logger.info(callback.from_user.id, "/admin -> admin_users")

    await callback.answer()

    await change_admin_menu(
        callback,
        state,
        Admin.users,
    )


@router.callback_query(Admin.main, F.data == "admin_queries")
async def admin_queries(callback: CallbackQuery, state: FSMContext):
    Logger.info(callback.from_user.id, "/admin -> admin_queries")

    await callback.answer()

    await change_admin_menu(
        callback,
        state,
        Admin.queries,
    )


@router.callback_query(Admin.main, F.data == "admin_limits")
async def admin_limits(callback: CallbackQuery, state: FSMContext):
    Logger.info(callback.from_user.id, "/admin -> admin_limits")

    await callback.answer()

    await change_admin_menu(
        callback,
        state,
        Admin.limits,
    )


@router.callback_query(Admin.limits, F.data == "admin_change_max_queries")
async def admin_change_max_queries(callback: CallbackQuery, state: FSMContext):
    Logger.info(
        callback.from_user.id,
        "/admin -> admin_change_max_queries",
    )

    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    await state.set_state(Admin.waiting_for_limits)

    await callback.message.edit_text(
        "Введите лимиты в формате:\n\n"
        "<code>chat_id max_queries</code>\n\n"
        "Например:\n"
        "<code>111111111 3</code>\n"
        "<code>123456789 5</code>\n\n"
        "Можно указать несколько пользователей.",
        parse_mode="HTML",
    )


@router.message(Admin.waiting_for_limits)
async def process_query_limits(message: Message, state: FSMContext):
    if message.text is None:
        await message.answer("❌ Нужно отправить текстовое сообщение.")
        return

    lines = message.text.strip().splitlines()
    limits = []

    for line_number, line in enumerate(lines, 1):
        parts = line.split()

        if len(parts) != 2:
            await message.answer(
                f"❌ Ошибка в строке {line_number}:\n"
                f"<code>{line}</code>\n\n"
                "Формат: <code>chat_id max_queries</code>",
                parse_mode="HTML",
            )
            return

        try:
            chat_id, max_queries = map(int, parts)
        except ValueError:
            await message.answer(
                f"❌ В строке {line_number} " "chat_id и лимит должны быть числами."
            )
            return

        if chat_id < 0 or max_queries < 0:
            await message.answer(
                f"❌ В строке {line_number} "
                "chat_id и лимит не могут быть отрицательными."
            )
            return

        limits.append((chat_id, max_queries))

    for chat_id, max_queries in limits:
        try:
            query_manager.set_max_queries(chat_id, max_queries)
        except Exception as exc:
            Logger.error(
                message.chat.id,
                f"Ошибка при изменении лимита: "
                f"chat_id={chat_id}, max_queries={max_queries}: {exc}",
            )
            continue

        Logger.info(
            message.chat.id,
            f"/admin -> изменён лимит запросов: " f"{chat_id} = {max_queries}",
        )

    await state.set_state(Admin.main)

    await message.answer(
        f"✅ Лимиты успешно обновлены: {len(limits)}",
        reply_markup=admin_keyboard(),
    )


@router.callback_query(Admin.main, F.data == "admin_configuration")
async def admin_configuration(callback: CallbackQuery):
    Logger.info(
        callback.from_user.id,
        "/admin -> admin_configuration",
    )

    await callback.answer()

    config_path = config_manager.path

    try:
        if not config_path.exists():
            Logger.error(
                callback.from_user.id,
                f"Не найден файл конфигурации: {config_path}",
            )
            await callback.message.answer(  # type: ignore
                "❌ Файл конфигурации не найден."
            )
            return

        await callback.message.answer_document(  # type: ignore
            FSInputFile(config_path),
            caption="📋 Текущая конфигурация",
        )

        Logger.info(
            callback.from_user.id,
            "Конфигурация отправлена администратору",
        )

    except Exception as exc:
        Logger.error(
            callback.from_user.id,
            f"Ошибка при отправке конфигурации: " f"[{type(exc).__name__}] {exc}",
        )

        await callback.message.answer(  # type: ignore
            "❌ Не удалось отправить конфигурацию."
        )


@router.callback_query(Admin.main, F.data == "admin_logs")
async def admin_logs(callback: CallbackQuery, state: FSMContext):
    Logger.info(callback.from_user.id, "/admin -> logs")

    await callback.answer()

    await change_admin_menu(
        callback,
        state,
        Admin.log_format,
    )


@router.callback_query(Admin.log_format, F.data == "admin_log_latest")
async def admin_log_latest(callback: CallbackQuery):
    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    try:
        log = log_manager.get_latest_log()

        if log is None:
            await callback.message.answer("❌ Логов пока нет.")
            return

        await callback.message.answer_document(
            FSInputFile(log),
            caption=f"📜 {log.name}",
        )

        Logger.info(
            callback.from_user.id,
            f"Отправлен последний лог: {log.name}",
        )

    except Exception as exc:
        Logger.error(
            callback.from_user.id,
            f"Ошибка отправки последнего лога " f"[{type(exc).__name__}]: {exc}",
        )

        await callback.message.answer("❌ Не удалось отправить лог.")


@router.callback_query(Admin.log_format, F.data == "admin_log_last_5")
async def admin_log_last_5(callback: CallbackQuery):
    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    archive_path = None

    try:
        logs = log_manager.get_last_logs(5)

        if not logs:
            await callback.message.answer("❌ Логов пока нет.")
            return

        archive_path = log_manager.create_archive(logs)

        await callback.message.answer_document(
            FSInputFile(archive_path),
            caption=f"📦 Последние {len(logs)} логов",
        )

        Logger.info(
            callback.from_user.id,
            f"Отправлены последние логи: {len(logs)} файлов",
        )

    except Exception as exc:
        Logger.error(
            callback.from_user.id,
            f"Ошибка отправки последних логов " f"[{type(exc).__name__}]: {exc}",
        )

        await callback.message.answer("❌ Не удалось отправить логи.")

    finally:
        if archive_path is not None:
            log_manager.delete_archive(archive_path)


@router.callback_query(Admin.log_format, F.data == "admin_log_today")
async def admin_log_today(callback: CallbackQuery):
    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    archive_path = None

    try:
        logs = log_manager.get_today_logs()

        if not logs:
            await callback.message.answer("❌ За сегодня логов нет.")
            return

        archive_path = log_manager.create_archive(logs)

        await callback.message.answer_document(
            FSInputFile(archive_path),
            caption=f"📦 Логи за сегодня: {len(logs)} файлов",
        )

        Logger.info(
            callback.from_user.id,
            f"Отправлено логов за сегодня: {len(logs)}",
        )

    except Exception as exc:
        Logger.error(
            callback.from_user.id,
            f"Ошибка отправки логов за сегодня " f"[{type(exc).__name__}]: {exc}",
        )

        await callback.message.answer("❌ Не удалось отправить логи.")

    finally:
        if archive_path is not None:
            log_manager.delete_archive(archive_path)


@router.callback_query(Admin.log_format, F.data == "admin_log_all")
async def admin_log_all(callback: CallbackQuery):
    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    archive_path = None

    try:
        logs = log_manager.get_logs()

        if not logs:
            await callback.message.answer("❌ Логов пока нет.")
            return

        archive_path = log_manager.create_archive(logs)

        await callback.message.answer_document(
            FSInputFile(archive_path),
            caption=f"📦 Все Python-логи\nФайлов: {len(logs)}",
        )

        Logger.info(
            callback.from_user.id,
            f"Отправлен архив всех логов: {len(logs)} файлов",
        )

    except Exception as exc:
        Logger.error(
            callback.from_user.id,
            f"Ошибка отправки всех логов " f"[{type(exc).__name__}]: {exc}",
        )

        await callback.message.answer("❌ Не удалось подготовить архив логов.")

    finally:
        if archive_path is not None:
            log_manager.delete_archive(archive_path)


@router.callback_query(
    StateFilter(
        Admin.users,
        Admin.queries,
        Admin.limits,
        Admin.log_format,
        Admin.backups,
        Admin.backup_restore_confirm,
    ),
    F.data == "admin_back",
)
async def admin_back(callback: CallbackQuery, state: FSMContext):
    Logger.info(callback.from_user.id, "/admin -> back")

    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    await state.set_state(Admin.main)

    await update_admin_menu(
        callback.message,
        state,
        user_manager,
        query_manager,
        config_manager,
        log_manager,
    )


@router.callback_query(Admin.main, F.data == "admin_backup")
async def admin_backup(callback: CallbackQuery):
    await callback.answer("Создаю резервную копию...")

    try:
        backup_path = await backup_manager.create_backup()
        Logger.info(callback.from_user.id, f"Создан ручной бэкап: {backup_path}")

        if isinstance(callback.message, Message):
            await callback.message.answer(
                f"✅ Резервная копия создана.\n" f"📁 {backup_path.name}"
            )

    except Exception as error:
        Logger.error(callback.from_user.id, f"Ошибка ручного бэкапа: {error}")
        if isinstance(callback.message, Message):
            await callback.message.answer("❌ Не удалось создать резервную копию.")


@router.callback_query(Admin.main, F.data == "admin_backups")
async def admin_backups(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    await state.set_state(Admin.backups)

    await callback.message.edit_text(
        "💾 Управление резервными копиями",
        reply_markup=admin_backups_keyboard(),
    )


@router.callback_query(Admin.backups, F.data == "admin_backup_list")
async def admin_backup_list(callback: CallbackQuery):
    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    backups = backup_manager.get_backups()

    if not backups:
        await callback.message.answer("📂 Резервных копий пока нет.")
        return

    text = "📂 <b>Доступные резервные копии:</b>\n\n"

    for i, backup in enumerate(backups, 1):
        try:
            date = datetime.strptime(backup.name, "%Y-%m-%d_%H-%M-%S_%f")
            text += f"{i}. <code>{date:%d.%m.%Y %H:%M:%S}</code>\n"
        except ValueError:
            text += f"{i}. <code>{backup.name}</code>\n"

    await callback.message.answer(text, parse_mode="HTML")


@router.callback_query(Admin.backups, F.data == "admin_backup_create")
async def admin_backup_create(callback: CallbackQuery):
    await callback.answer("Создаю резервную копию...")

    if not isinstance(callback.message, Message):
        return

    try:
        backup_path = await backup_manager.create_backup()
        Logger.info(callback.from_user.id, f"Создан ручной бэкап: {backup_path}")
        await callback.message.answer(
            f"✅ Резервная копия создана.\n📁 <code>{backup_path.name}</code>",
            parse_mode="HTML",
        )

    except Exception as error:
        Logger.error(callback.from_user.id, f"Ошибка ручного бэкапа: {error}")
        await callback.message.answer("❌ Не удалось создать резервную копию.")


@router.callback_query(
    StateFilter(Admin.backups, Admin.backup_restore_confirm),
    F.data == "admin_backups_menu",
)
async def admin_backups_menu(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    await state.set_state(Admin.backups)

    await callback.message.edit_text(
        "💾 Управление резервными копиями",
        reply_markup=admin_backups_keyboard(),
    )


@router.callback_query(Admin.backups, F.data == "admin_backup_restore")
async def admin_backup_restore(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    backups = backup_manager.get_backups()

    if not backups:
        await callback.message.answer("📂 Нет доступных бэкапов для восстановления.")
        return

    await callback.message.edit_text(
        "♻️ Выбери резервную копию для восстановления:",
        reply_markup=admin_backup_restore_keyboard([backup.name for backup in backups]),
    )


@router.callback_query(Admin.backups, F.data.startswith("admin_backup_select:"))
async def admin_backup_select(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    if not isinstance(callback.message, Message) or callback.data is None:
        return

    backup_name = callback.data.split(":", 1)[1]

    # Проверяем, что выбранная копия всё ещё существует.
    if not any(backup.name == backup_name for backup in backup_manager.get_backups()):
        await callback.message.answer("❌ Бэкап не найден.")
        return

    await state.update_data(backup_name=backup_name)
    await state.set_state(Admin.backup_restore_confirm)

    try:
        date = datetime.strptime(backup_name, "%Y-%m-%d_%H-%M-%S_%f")
        display_name = date.strftime("%d.%m.%Y %H:%M:%S")
    except ValueError:
        display_name = backup_name

    await callback.message.edit_text(
        "⚠️ <b>Подтверждение восстановления</b>\n\n"
        f"Выбран бэкап: <code>{display_name}</code>\n\n"
        "Текущая база данных и конфигурация будут заменены. "
        "Перед этим будет автоматически создана резервная копия "
        "текущего состояния.\n\n"
        "Продолжить?",
        reply_markup=admin_backup_confirm_keyboard(),
        parse_mode="HTML",
    )


@router.callback_query(
    Admin.backup_restore_confirm,
    F.data == "admin_backup_confirm",
)
async def admin_backup_confirm(callback: CallbackQuery, state: FSMContext):
    await callback.answer("Восстанавливаю данные...")

    if not isinstance(callback.message, Message):
        return

    data = await state.get_data()
    backup_name = data.get("backup_name")

    if not backup_name:
        await callback.message.answer("❌ Не удалось определить выбранный бэкап.")
        await state.set_state(Admin.backups)
        return

    try:
        rollback_path = await backup_manager.restore_backup(backup_name)

        Logger.info(
            callback.from_user.id,
            f"Выполнено восстановление из {backup_name}. "
            f"Резервная копия предыдущего состояния: {rollback_path.name}",
        )

        await state.set_state(Admin.backups)

        await callback.message.edit_text(
            "✅ <b>Восстановление завершено!</b>\n\n"
            f"Восстановлена копия: <code>{backup_name}</code>\n"
            f"Предыдущее состояние сохранено: <code>{rollback_path.name}</code>\n\n"
            "🔄 Теперь перезапусти Docker-контейнер, "
            "чтобы загрузить восстановленную конфигурацию.",
            reply_markup=admin_backups_keyboard(),
            parse_mode="HTML",
        )

    except Exception as error:
        Logger.error(
            callback.from_user.id,
            f"Ошибка восстановления бэкапа {backup_name}: {error}",
        )

        await state.set_state(Admin.backups)

        await callback.message.answer(
            "❌ Не удалось восстановить бэкап. " "Проверь логи для подробностей."
        )


@router.callback_query(Admin.backup_restore_confirm, F.data == "admin_backup_cancel")
async def admin_backup_cancel(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    if not isinstance(callback.message, Message):
        return

    await state.set_state(Admin.backups)
    await state.update_data(backup_name=None)
    await callback.message.edit_text(
        "💾 Управление резервными копиями", reply_markup=admin_backups_keyboard()
    )
