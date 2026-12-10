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
| `mobile/` | Каркас приложения на React Native (Expo) для iOS и Android, работает с тем же API |
| `docs/adr/` | Архитектурные решения (ADR) |

Данные пока хранятся в памяти: это демо-набор, при перезапуске он сбрасывается.
SMS не отправляются: в режиме разработки код входа `1234`.

## Запуск сайта и API

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\uvicorn app.main:app --reload --port 8010
```

- Сайт: http://localhost:8010
- Документация API (OpenAPI): http://localhost:8010/docs

Тесты:

```powershell
cd backend
.venv\Scripts\python -m pytest -q
```

## Запуск мобильного приложения

```powershell
cd mobile
npm install
npx expo install --fix
npx expo start
```

На телефоне с Expo Go задайте адрес компьютера в локальной сети:
`$env:EXPO_PUBLIC_API_URL="http://192.168.x.x:8010/api/v1"`, а сервер запустите с `--host 0.0.0.0`.

## Что дальше

1. PostgreSQL и миграции вместо хранения в памяти, медиа в S3-совместимом хранилище.
2. Подключение SMS-провайдера, чат, уведомления, избранное и слежение за ценой.
3. Казахская локализация интерфейса.
4. Настоящий NLP-парсер для бота вместо правил (этап E).
