from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from datetime import datetime


def admin_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🤖 Статус бота", callback_data="admin_status")
    builder.button(text="👥 Пользователи", callback_data="admin_users")
    builder.button(text="🔎 Запросы", callback_data="admin_queries")
    builder.button(text="⚙️ Лимиты", callback_data="admin_limits")
    builder.button(text="📋 Конфигурация", callback_data="admin_configuration")
    builder.button(text="📜 Логи", callback_data="admin_logs")
    builder.button(text="💾 Backups", callback_data="admin_backups")
    builder.adjust(1)
    return builder.as_markup()


def admin_backups_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📂 Список бэкапов", callback_data="admin_backup_list")
    builder.button(text="💾 Создать бэкап", callback_data="admin_backup_create")
    builder.button(text="♻️ Восстановить из бэкапа", callback_data="admin_backup_restore")
    builder.button(text="🔙 Назад", callback_data="admin_back")
    builder.adjust(1)
    return builder.as_markup()


def admin_backup_restore_keyboard(backups: list[str]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    for backup in backups:
        try:
            date = datetime.strptime(backup, "%Y-%m-%d_%H-%M-%S_%f")
            title = date.strftime("%d.%m.%Y %H:%M:%S")
        except ValueError:
            title = backup

        builder.button(
            text=f"📦 {title}",
            callback_data=f"admin_backup_select:{backup}",
        )

    builder.button(text="🔙 Назад", callback_data="admin_backups_menu")
    builder.adjust(1)
    return builder.as_markup()


def admin_backup_confirm_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Да, восстановить", callback_data="admin_backup_confirm")
    builder.button(text="❌ Отмена", callback_data="admin_backup_cancel")
    builder.adjust(1)
    return builder.as_markup()

def admin_back_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🔙 назад", callback_data="admin_back")
    return builder.as_markup()


def admin_limits_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="⚙️ изменить/добавить лимит",
        callback_data="admin_change_max_queries",
    )
    builder.button(text="🔙 назад", callback_data="admin_back")
    builder.adjust(1, 1)
    return builder.as_markup()


def admin_log_format_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📄 Последний лог", callback_data="admin_log_latest")
    builder.button(text="📚 Последние 5 логов", callback_data="admin_log_last_5")
    builder.button(text="📅 Логи за сегодня", callback_data="admin_log_today")
    builder.button(text="📦 Все логи", callback_data="admin_log_all")
    builder.button(text="🔙 Назад", callback_data="admin_back")
    builder.adjust(1)
    return builder.as_markup()
