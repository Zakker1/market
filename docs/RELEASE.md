# Выпуск приложения в Google Play и App Store

Состояние на 11.12.2026: проект готов к сборке, но на этой машине нет Android SDK и Xcode,
а ключи подписи и аккаунты разработчика есть только у владельца. Шаги ниже выполняет владелец
(или CI с секретами).

## Что уже настроено
- Идентификатор приложения `kz.sauda.sauda` (Android и iOS), имя «Sauda», версия из `pubspec.yaml`
  (`1.0.0+1`: версия + номер сборки, номер увеличивать при каждой загрузке).
- Android: подпись релиза из `mobile/android/key.properties` (в .gitignore), без него сборка подписывается
  debug-ключом (только для теста). Разрешение INTERNET добавлено в основной манифест (раньше было только
  в debug, релизная сборка не достучалась бы до API).
- App Links: хост задаётся `-PsaudaHost=<домен>`, файл `/.well-known/assetlinks.json` отдаёт сервер
  при заданных `SAUDA_ANDROID_SHA256`. iOS: FlutterDeepLinkingEnabled, нужен Associated Domains.
- Адрес API: `--dart-define=API_URL=https://<домен>/api/v1`.

## Android (Google Play)
1. Установить Android Studio (SDK, build-tools), `flutter doctor` без ошибок по Android.
2. Создать ключ загрузки:
   `keytool -genkey -v -keystore upload-keystore.jks -keyalg RSA -keysize 2048 -validity 10000 -alias upload`
   Хранить ключ и пароли вне репозитория (менеджер паролей, секреты CI).
3. `mobile/android/key.properties`:
   ```
   storeFile=C:/keys/upload-keystore.jks
   storePassword=...
   keyAlias=upload
   keyPassword=...
   ```
4. Сборка: `flutter build appbundle --release --dart-define=API_URL=https://<домен>/api/v1 -PsaudaHost=<домен>`
   (файл `build/app/outputs/bundle/release/app-release.aab`).
5. Play Console: приложение, политика конфиденциальности (URL), анкета Data safety (телефон, сообщения,
   фото, приблизительное местоположение по городу), возрастной рейтинг, скриншоты, закрытое тестирование
   (Closed testing) для пилота.
6. SHA-256 ключа подписи приложения из Play Console (App signing) записать в `SAUDA_ANDROID_SHA256`.

## iOS (App Store)
1. Нужен Mac с Xcode и аккаунт Apple Developer (Team ID).
2. В Xcode: Signing & Capabilities, команда, Associated Domains `applinks:<домен>`, Push Notifications
   (для FCM/APNs).
3. `flutter build ipa --release --dart-define=API_URL=https://<домен>/api/v1`, загрузка через Transporter.
4. `SAUDA_IOS_APP_ID=<TEAMID>.kz.sauda.sauda` на сервере. TestFlight для пилота.

## Перед пилотом (сервер)
- `SAUDA_ENVIRONMENT=production`, свой `SAUDA_PUBLIC_URL`, HTTPS, PostgreSQL, `SAUDA_METRICS_TOKEN`.
- Мониторинг: Prometheus собирает `/metrics` (Bearer-токен), алерты на 5xx и p95; балансировщик проверяет
  `/api/v1/health/ready`. Логи запросов с ошибками и медленных (>1 с) пишутся в JSON с `rid`
  (тот же `X-Request-ID` возвращается клиенту).
- Обратная связь: сайт `/feedback`, приложение «Профиль → Обратная связь», чтение `GET /api/v1/feedback`
  (поддержка и администратор).
