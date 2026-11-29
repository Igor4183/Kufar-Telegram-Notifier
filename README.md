# Kufar Telegram Notifier

Telegram-бот для автоматического поиска объявлений на Kufar и отправки уведомлений. Бот периодически проверяет активные поисковые запросы, а управлять ими можно прямо в Telegram.

Если у вас есть претензии к проекту как у администрации Kufar, пожалуйста, напишите в [Issues](https://github.com/Igor4183/Kufar-Telegram-Notifier/issues).

<p align="center">
  <img src="https://user-images.githubusercontent.com/83237609/180989226-ec24b7d5-63ea-4ed5-9830-dd40d27ee30d.png" width="600" alt="Kufar Telegram Notifier">
</p>

## Возможности

- Поиск новых объявлений на Kufar и отправка уведомлений в Telegram.
- Создание нескольких поисковых запросов с отдельными параметрами.
- Хранение пользователей и настроек в SQLite.
- Обратная связь с разработчиком через команду `/feedback`.
- Административная панель: список пользователей и их запросов, изменение лимитов, просмотр настроек и логов.
- Ответ разработчика на обращения через reply в группе поддержки.

## Требования

- Docker Engine и Docker Compose.
- Telegram Bot Token от [@BotFather](https://t.me/BotFather).
- ID группы поддержки и ID администратора.

## Запуск через Docker Compose

1. Склонируйте репозиторий и перейдите в его каталог:

   ```bash
   git clone https://github.com/Igor4183/Kufar-Telegram-Notifier.git
   cd Kufar-Telegram-Notifier
   ```

2. Откройте `data/config.json` и заполните значения `bot-token`, `support-chat-id` и `admin-chat-id`. Замените значения `env` своими данными.
3. Убедитесь, что бот добавлен в группу поддержки.
4. Соберите образ и запустите бота:

   ```bash
   docker compose up -d --build
   ```

Посмотреть журнал работы:

```bash
docker compose logs -f
```

Остановить бота:

```bash
docker compose down
```

Compose запускает сервис из `python/main.py` и подключает локальную папку `data/` к контейнеру. Конфигурация, база данных и файлы данных сохраняются при пересоздании контейнера.

## Конфигурация

Основной файл настроек — `data/config.json`.

| Параметр | Назначение |
| --- | --- |
| `bot-token` | Токен Telegram-бота |
| `support-chat-id` | ID группы для обращений из `/feedback` |
| `admin-chat-id` | ID пользователя, которому доступна команда `/admin` |
| `kufar-api` | Адрес API Kufar |
| `limit-coefficient` | Коэффициент лимитов поисковых запросов |
| `constants.default-delay` | Задержка по умолчанию между проверками |
| `constants.default-max-queries` | Максимальное число запросов по умолчанию |
| `constants.default-limit` | Лимит объявлений по умолчанию |
| `constants.kufar-default-max-price` | Максимальная цена по умолчанию |
| `constants.kufar-timeout` | Таймаут запроса к Kufar |
| `constants.kufar-min-execution-time` | Минимальный интервал выполнения поиска |

Поисковые запросы настраиваются через `/settings`. Панель администратора открывается командой `/admin`.

### Параметры поискового запроса

Все параметры необязательны. Запросы создаются и редактируются через бота.

| Параметр | Назначение |
| --- | --- |
| `tag` | Поисковая фраза |
| `only-title-search` | Искать фразу только в заголовках |
| `price.min`, `price.max` | Минимальная и максимальная цена в BYN |
| `language`, `currency` | Язык и валюта |
| `limit` | Максимальное число объявлений за один запрос |
| `condition` | Состояние товара |
| `seller-type` | Тип продавца |
| `kufar-delivery-required` | Только объявления с Kufar Доставкой |
| `kufar-payment-required` | Только объявления с Kufar Оплатой |
| `kufar-halva-required` | Только объявления с оплатой частями (Халва) |
| `only-with-photos`, `only-with-videos` | Объявления с фотографиями и/или видео |
| `only-with-exchange-available` | Только объявления с возможностью обмена |
| `sort-type` | Сортировка по цене: 1 — убывание, 2 — возрастание |
| `category`, `sub-category` | Категория и подкатегория |
| `region`, `areas` | Регион и области для поиска |
| `start-time` | Unix-время, раньше которого объявления игнорируются |
| `delay` | Интервал перед повторной проверкой запроса |
| `url` | Готовый URL поиска вместо параметров запроса |

## Команды бота

- `/start` — начать работу.
- `/help` — список команд.
- `/settings` — настройки поисковых запросов и уведомлений.
- `/feedback` — отправить сообщение разработчику.
- `/admin` — административная панель.

## Данные и логи

Папка `data/` подключается к контейнеру и сохраняется между запусками:

- `config.json` — параметры бота;
- `bot.db` — SQLite-база пользователей и настроек, создаётся автоматически;
- `queries.json` и `filters.json` — данные запросов и фильтров;
- `logs_python/` и `admin_logs/` — журналы работы;
- `kufar_jsons/` — сохранённые ответы API Kufar.

## Структура проекта

```text
.
├── data/             # конфигурация, база данных, данные и логи
├── python/           # Telegram-бот и сервис поиска
├── Dockerfile        # образ приложения
├── compose.yaml      # запуск и сохранение данных
└── README.md
```

## Запуск без Docker

Установите Python 3.12 или новее, затем запустите бота из каталога `python/`:

```bash
cd python
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

<p align="center">
  <img src="https://user-images.githubusercontent.com/83237609/181288185-7f9c23b0-32bf-4a1a-a3fd-168ed38255e1.png" alt="Интерфейс бота">
</p>
