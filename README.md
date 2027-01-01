# Sauda: маркетплейс объявлений с умным поиском

Каркас маркетплейса для Казахстана: продажа, запросы покупателей и обмен, а также бот,
который сопоставляет запросы с объявлениями. «Sauda» — рабочее название.

Исходные документы лежат в [docs/source](docs/source): концепция, ТЗ v0.1 и техническое проектирование v0.1.

## Состав

| Папка | Что внутри |
|---|---|
| `backend/` | Python, FastAPI. Модульный монолит: API `/api/v1` и веб-страницы сайта |
| `backend/app/modules/` | Модули из проектирования: auth, profile, catalog, listings, search, bot |
| `backend/app/templates`, `static/` | Адаптивный сайт: главная с анимациями, каталог, объявление, подача, вход, бот, профиль |
| `mobile/` | Приложение на Flutter для Android, iOS и веба, работает с тем же API |
| `docs/adr/` | Архитектурные решения (ADR) |

Данные пока хранятся в памяти: это демо-набор, при перезапуске он сбрасывается.
SMS не отправляются: в режиме разработки код входа `1234`. У демо-продавцов есть аккаунты: +77000000001, +77000000002 и далее
(по порядку продавцов в `core/seed.py`), через них можно ответить покупателю или отметить «Передал товар».

## Запуск сайта и API

Проще всего из VS Code (папка проекта открыта целиком):
- **F5**: запуск с отладчиком, браузер откроется сам;
- **Ctrl+Shift+B**: запуск в терминале без отладчика;
- или двойной клик по `start-site.bat` (при первом запуске сам создаст окружение и поставит зависимости).

Если сайт показывает «Нет соединения», значит сервер не запущен: запустите его одним из способов выше.

Вручную:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\uvicorn app.main:app --reload --reload-dir app --port 8010
```

- Сайт: http://localhost:8010
- Документация API (OpenAPI): http://localhost:8010/docs

Тесты:

```powershell
cd backend
.venv\Scripts\python -m pytest -q
```

Проверка сайта в настоящем браузере (Playwright, сервер должен быть запущен): смоук всех открытых страниц на двух
языках и двух ширинах (ошибки консоли, неудачные запросы, битые картинки, горизонтальная прокрутка, кнопки без
подписи) и замер скорости (TTFB, LCP, CLS, вес страницы). Если пакет Playwright ждёт другую сборку Chromium,
укажите уже установленную в `SAUDA_CHROME`.

```powershell
backend\.venv\Scripts\pip install playwright
backend\.venv\Scripts\python tools\e2e\smoke_web.py http://127.0.0.1:8010
backend\.venv\Scripts\python tools\e2e\perf_web.py http://127.0.0.1:8010
backend\.venv\Scripts\python tools\e2e\buyer_journey.py http://127.0.0.1:8010
```

Каждая кнопка и каждый фильтр (ADR-0024): только на одноразовой базе, роботы меняют и удаляют данные. Сервер запускать
с `SAUDA_ADMIN_PHONES=+77010000001` и `SAUDA_POW_AFTER=0`; приложение собрать `flutter build web` и раздать с порта 8090.

```powershell
backend\.venv\Scripts\python tools\e2e\setup_roles.py http://localhost:8010 setup.json
backend\.venv\Scripts\python tools\e2e\click_everything.py http://localhost:8010 setup.json buyer phone
backend\.venv\Scripts\python tools\e2e\filters_audit.py http://localhost:8010
backend\.venv\Scripts\python tools\e2e\app_press.py http://localhost:8090 <токен> profile
```

## Запуск мобильного приложения (Flutter)

```powershell
cd mobile
flutter pub get
flutter run -d chrome
```

Адрес API задаётся при сборке: `flutter run --dart-define=API_URL=http://192.168.x.x:8010/api/v1`.
Эмулятор Android ходит на компьютер по `10.0.2.2`, это учтено по умолчанию.

## База данных и хранилище

По умолчанию бэкенд пишет в SQLite (`backend/sauda.db`, создаётся сам с демо-данными).
Для PostgreSQL и S3-хранилища фото:

```powershell
docker compose up -d
$env:SAUDA_DATABASE_URL="postgresql+psycopg://sauda:sauda_dev@localhost:5433/sauda"
cd backend
.venv\Scripts\alembic upgrade head
```

Новая миграция после изменения таблиц в `app/core/db.py`: `.venv\Scripts\alembic revision --autogenerate -m "..."`.
Настройки описаны в `backend/.env.example`.

## Что дальше

1. Загрузка фото в S3-хранилище, статусы объявлений, модерация.
2. Подключение SMS-провайдера, чат, уведомления, избранное и слежение за ценой.
3. Казахская локализация интерфейса.
4. Настоящий NLP-парсер для бота вместо правил (этап E).
