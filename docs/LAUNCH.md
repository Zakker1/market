# Боевой запуск: пошаговый план

Что уже готово в коде (18.12.2026, ADR-0014): сервер в Docker (`deploy/`), HTTPS, проверка настроек при старте,
резервные копии с проверкой и копией на вторую площадку, мониторинг ошибок (GlitchTip) и оповещения в Telegram,
сборка Android и iOS в GitHub Actions с выгрузкой в магазины, тексты и анкеты магазинов (`mobile/store/`),
вход для проверяющих магазина, публичная страница удаления аккаунта.

Ниже шаги, которые может сделать только владелец: нужны договоры, оплата и личные аккаунты.
Цены ориентировочные, проверить на сайтах перед оплатой.

## 0. Решения до оплаты
- [ ] Юрлицо или ИП: от него зависят договоры с хостингом, платёжным провайдером, SMS и аккаунт Google Play.
  Аккаунт Google Play на организацию (нужен номер D-U-N-S, бесплатно) не требует закрытого теста с 12 людьми.
- [ ] Цены платных функций (сейчас предварительные, меняются в админке).
- [ ] Юрист: политика конфиденциальности и соглашение (`/legal/...`), уведомление о сборе персональных данных,
  хранение данных в Казахстане.

## 1. Сервер в Казахстане
Закон о персональных данных требует хранить базы граждан РК в Казахстане, правила зоны .kz требуют, чтобы сайт
на домене .kz работал на сервере в Казахстане. Кандидаты: Yandex Cloud (регион Казахстан), VK Cloud / QazCloud,
PS.kz, Hoster.kz, Pro-Data.
- [ ] Заказать VDS: Ubuntu 24.04, 4 vCPU, 8 ГБ памяти, 100 ГБ SSD (с мониторингом GlitchTip; без него хватит 4 ГБ).
  Ориентир: 15–40 тыс. ₸ в месяц.
- [ ] Заказать S3-хранилище в другом ЦОДе Казахстана для копий (десятки ГБ, обычно сотни тенге в месяц за ГБ).
- [ ] На своём компьютере: `ssh-keygen -t ed25519` (если ключа ещё нет).
- [ ] На сервере под root: `sh setup-server.sh "<ваш публичный ключ>"` (`deploy/setup-server.sh`:
  Docker, firewall, fail2ban, автообновления, вход только по ключу).

## 2. Домен
- [ ] Купить домен (.kz у аккредитованного регистратора: PS.kz, Hoster.kz и др.; несколько тысяч ₸ в год).
- [ ] DNS: A-записи `@`, `www` и `errors` на IP сервера.

## 3. Запуск сайта
- [ ] `ssh sauda@<IP>`, `cd market`, `cp deploy/env.example deploy/.env`, заполнить. Случайные ключи:
  `openssl rand -hex 32`. Каналы кодов входа: минимум один (Mobizon SMS, Telegram-бот или WhatsApp).
- [ ] `sh deploy/deploy.sh`. Если настройки опасные (демо-данные, SQLite, нет https, тестовый ключ платежей),
  сервер не стартует и пишет причину: `docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env logs app`.
- [ ] Карта: `deploy.sh` при первом запуске сам вырезает Казахстан из карты OpenStreetMap (`deploy/get-map.sh`) и кладёт
  файл в `deploy/maps/`. Откройте `https://<домен>/map`: улицы и подписи должны появиться. Серо: повторите
  `sh deploy/get-map.sh`. Обновлять карту раз в полгода или год той же командой.
- [ ] Проверить: `https://<домен>/api/v1/health/ready` отвечает `{"status":"ready"}`.
- [ ] Админка: впишите свой номер в `deploy/.env` (`SAUDA_ADMIN_PHONES=+77XXXXXXXXX`), откройте
  `https://<домен>/admin` и войдите по SMS. Второй шаг: отсканируйте QR в Google Authenticator (или Aegis,
  Microsoft Authenticator), введите код и сохраните 10 резервных кодов (ADR-0017).
  Другой способ назначить роль: `docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env exec app python -m app.cli role +77XXXXXXXXX admin`.
  Потеряли телефон с приложением: `... exec app python -m app.cli reset-2fa +77XXXXXXXXX`.
- [ ] Обновления дальше: GitHub → Actions → Deploy (секреты `DEPLOY_HOST`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`)
  или `sh deploy/deploy.sh` на сервере. Откат: `sh deploy/deploy.sh <прошлый коммит>`.

## 4. Резервные копии
- [ ] Заполнить в `deploy/.env` блок `RCLONE_CONFIG_OFFSITE_*` и `BACKUP_REMOTE` (данные S3 из шага 1).
- [ ] Через сутки: `sh deploy/restore.sh` показывает копии; `sh deploy/restore.sh <дата> --check` разворачивает
  копию во временную базу и считает строки. Повторять раз в месяц, результат в журнал.

## 5. Мониторинг ошибок и оповещения
- [ ] Создать Telegram-бота у @BotFather для оповещений, токен в `ALERT_TELEGRAM_TOKEN`, добавить бота в чат команды.
- [ ] `cp deploy/monitoring/alertmanager.yml.example deploy/monitoring/alertmanager.yml`, вписать chat id.
- [ ] `sh deploy/deploy.sh`: теперь поднимутся GlitchTip, Prometheus, Alertmanager.
- [ ] Первый вход в GlitchTip: `docker compose -f deploy/docker-compose.prod.yml -f deploy/docker-compose.monitoring.yml --env-file deploy/.env exec glitchtip ./manage.py createsuperuser`,
  открыть `https://errors.<домен>`, создать организацию и проект «sauda» (платформа Python),
  DSN из Settings → Client Keys вписать в `SAUDA_SENTRY_DSN`, ещё раз `sh deploy/deploy.sh`.
- [ ] Внешняя проверка доступности (любой бесплатный uptime-сервис) на `/api/v1/health/ready` раз в минуту.
- Активные оповещения Prometheus: `docker compose -f deploy/docker-compose.prod.yml -f deploy/docker-compose.monitoring.yml --env-file deploy/.env exec prometheus wget -qO- localhost:9090/api/v1/alerts`
  (порт наружу не открыт).

## 6. Google Play
- [ ] Аккаунт разработчика: play.google.com/console, разовый взнос 25 $, проверка личности или организации.
- [ ] Ключ загрузки: `keytool -genkey -v -keystore upload-keystore.jks -keyalg RSA -keysize 2048 -validity 10000 -alias upload`.
  Ключ и пароли хранить в менеджере паролей: без них обновлять приложение нельзя.
- [ ] GitHub → Settings → Secrets: `ANDROID_KEYSTORE_B64` (base64 файла), `ANDROID_STORE_PASSWORD`,
  `ANDROID_KEY_PASSWORD`, `ANDROID_KEY_ALIAS`; Variables: `SAUDA_API_URL`, `SAUDA_HOST`.
- [ ] Play Console: создать приложение `kz.sauda.sauda`, заполнить по `mobile/store/README.md`
  (Data safety, удаление аккаунта `https://<домен>/account-deletion`, рейтинг, доступ для проверяющих).
- [ ] Первую сборку загрузить руками: Actions → Android → Run workflow (без галочки) → скачать `.aab` →
  Play Console → Internal testing.
- [ ] Для автоматической выгрузки: сервисный аккаунт Google Cloud с JSON-ключом, пригласить его в Play Console
  (Users and permissions, права на выпуск), JSON в секрет `PLAY_SERVICE_ACCOUNT_JSON`.
- [ ] Личный аккаунт: закрытое тестирование минимум с 12 тестировщиками 14 дней подряд, потом заявка на production.
- [ ] SHA-256 ключа подписи из Play Console → App integrity в `SAUDA_ANDROID_SHA256` (ссылки открывают приложение).

## 7. App Store
- [ ] Apple Developer Program: 99 $ в год. На организацию нужен D-U-N-S.
- [ ] Дальше по `docs/RELEASE.md`, раздел iOS: Bundle ID, ключ App Store Connect API, секреты GitHub,
  Actions → iOS → «Sign and upload to TestFlight».
- [ ] App Store Connect: тексты из `mobile/store/ios/`, App Privacy и вход для проверяющих по `mobile/store/README.md`,
  скриншоты iPhone 6,9".
- [ ] `SAUDA_IOS_APP_ID=<TEAMID>.kz.sauda.sauda` в `deploy/.env`.

## 8. Перед открытием для людей

- [ ] Договоры с доставкой, eGov, VIN и банком: что сделать и какие ключи вписать, по шагам в `docs/CONTRACTS.md`.
  Открыться можно и без них.- [ ] Убрать `SAUDA_REVIEW_PHONE` и `SAUDA_REVIEW_CODE` после одобрения магазинами.
- [ ] Нагрузочный тест на боевом сервере: `backend/scripts/load_test.py`.
- [ ] Проверка качества на боевом адресе: скил `web-quality-audit` (скорость, доступность, SEO).
- [ ] Записать обычные значения из Prometheus (доля ошибок, время ответа p95): с ними сравнивать после обновлений.
- [ ] Пробное восстановление копии (шаг 4) и одна намеренная ошибка, чтобы увидеть её в GlitchTip и Telegram.

## 9. Открытие и первые дни
- [ ] Открывать постепенно: сначала свои (день), потом один город или одна категория (неделя), потом реклама на всех.
  Дальше идти, только если нет новых ошибок в GlitchTip.
- [ ] Первый час после запуска и после каждого крупного обновления: `/api/v1/health/ready`, GlitchTip, время ответа,
  а потом руками весь путь: вход по SMS, объявление с фото, поиск, чат, покупка.
- [ ] Большие обновления не выкатывать в пятницу вечером и когда некому смотреть за сайтом.
- Откатывать сразу, если ошибок вдвое больше обычного, время ответа выросло в полтора раза, люди массово жалуются,
  портятся данные или найдена уязвимость: `sh deploy/deploy.sh <прошлый коммит>`.
- Перед каждым обновлением `deploy.sh` сам снимает копию базы и фото. Если обновление испортило данные:
  `sh deploy/restore.sh` покажет копии, вернуть нужную: `sh deploy/restore.sh <дата>`. Записи после копии пропадут.
