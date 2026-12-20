# Готовые решения для оставшихся пунктов (20.12.2026)

Поиск по GitHub и интернету. Открытые пункты взяты из `docs/ROADMAP.md` и заметок аудита и PR 20.
Звёзды и даты репозиториев не проверены: доступ GitHub API из облака открыт только к нашему репозиторию.

## Можно делать сразу, без договоров

| Пункт | Готовое решение | Как встроить |
|---|---|---|
| Второй фактор для админов и модераторов | `pyotp` (TOTP, Google Authenticator), `webauthn` от duo-labs (passkeys, ключи) | TOTP-секрет в профиле сотрудника, QR через уже подключённый `segno`, проверка после SMS-кода для ролей из `core/rbac.py`; 10 резервных кодов. Passkeys вторым этапом |
| Лимиты в Redis при нескольких воркерах | `limits` (alisaifee/limits): moving window, хранилище `redis://`, есть async | Заменить хранилище в `core/ratelimit.py` на `limits.storage` по `SAUDA_REDIS_URL`; без адреса остаётся память, тесты не меняются. Redis добавить в `deploy/docker-compose` |
| Поиск по карте | Вариант 1: 2GIS MapGL JS + плагин Clusterer (лучшие карты по Казахстану, нужен ключ, есть бесплатный тариф). Вариант 2: Leaflet + Leaflet.markercluster + свои тайлы Protomaps PMTiles (без ключа и лимитов) | У объявлений сейчас только город и район: добавить точку района (центр района из `core/geo.py`, точный адрес скрыт по правилам). API `GET /listings/map?bbox=` и кластеры на сервере по сетке. CSP: добавить домен тайлов |
| Отступ в казахском заголовке на ПК | Приём «grid stacking»: все фразы ротатора в одной ячейке `grid-area:1/1`, высота по самой длинной, без резерва двух строк | Правка CSS ротатора, проверка kk/ru 1024–1440 px |
| Версия GlitchTip | Закрепить тег образа `glitchtip/glitchtip:<версия>` в compose | Одна строка |

## Нужен договор, но код-адаптер можно готовить заранее

| Пункт | Что есть | Вывод |
|---|---|---|
| Kaspi Pay с удержанием | Открытого API оплаты для сторонних сайтов у Kaspi нет: на guide.kaspi.kz документирован API магазина Kaspi.kz, Kaspi QR и POS; онлайн-приём выдаётся по договору. Библиотек с удержанием на GitHub нет | Параллельно взять провайдера с двухстадийной оплатой: **Freedom Pay** (`pg_auto_clearing=0`, затем clearing; тестовый стенд `test-api.freedompay.kz`, тестовые карты) или ioka/epayment.kz. Наш адаптер `payments.py` уже рассчитан на удержание |
| Доставка | СДЭК работает в Казахстане, API v2 с SDK: `cdek` на PyPI (Python), `aiocdek` (async). Казпочта: API для магазинов по договору, трекинг через агрегаторы (TrackingMore, Ship24) | Первым СДЭК: расчёт тарифа, ПВЗ, заказ, вебхук статусов; есть тестовая учётка СДЭК |
| История авто по VIN | Сервис «История ТС» на egov.kz и в ЦОН (данные МВД), Autocheck.kz и Mycar (до 70 параметров, отчёт платный). Публичного API нет; NHTSA vPIC даёт только расшифровку VIN | Сейчас: бесплатная расшифровка VIN (марка, год, завод) и кнопка «Проверить на eGov» со ссылкой. Полный отчёт: партнёрство с Autocheck/Mycar |
| Настоящий eGov | QR-подписание через eGov Mobile: заявка на Smart Bridge (sb.egov.kz), сервис «QR подписания посредством Egov Mobile». Открытый клиент `sigex-kz/sigex-qr-signing-client` с демо, работает через SIGEX без Smart Bridge. Проверка подписи и ИИН из сертификата: NCANode (`malikzh/ncanode` в Docker) | Быстрый путь: SIGEX (договор проще) + NCANode у себя. ИИН берётся из сертификата подписи. Адаптер `core/egov.py` уже есть, меняется только реализация |
| Шаги владельца (сервер, домен, S3, сторы) | Только действия владельца по `docs/LAUNCH.md` | Код не нужен |

## Источники
- https://guide.kaspi.kz/partner/ru/shop/api , https://guide.kaspi.kz/partner/ru/cashier/integration
- https://freedompay.kz/docs-en/gateway-api/pay , https://docs.freedompay.kz
- https://developerhub.8b.world/docs/kz-bank-card-payments , https://epayment.kz
- https://pypi.org/project/cdek/ , https://pypi.org/project/aiocdek/
- https://www.trackingmore.com/kazpost-tracking-api.html
- https://docs.2gis.com/en/mapgl/plugins/clusterer/overview
- https://pypi.org/project/limits/ , https://limits.readthedocs.io/en/stable/api.html
- https://pypi.org/project/webauthn , https://duo.com/blog/going-passwordless-with-py-webauthn
- https://habr.com/en/articles/711388 (QR-подписание eGov Mobile, SIGEX), https://sigex.kz/en
- https://hub.docker.com/r/malikzh/ncanode
- https://egov.kz/cms/ru/news/service_vehicle_history , https://forbes.kz/articles/autocheckkz-kak-proverit-avto-iz-kazahstana-i-rossii-pered-pokupkoy-9e1bbe
