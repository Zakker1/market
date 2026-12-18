# Выпуск приложения в Google Play и App Store

Общий план запуска: [LAUNCH.md](LAUNCH.md). Тексты и анкеты магазинов: `mobile/store/`.
Android собирается и выгружается в Google Play из GitHub Actions: `.github/workflows/android.yml`.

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
1. Android SDK на компьютере DEV уже стоит (14.12.2026): `C:\Android\Sdk`, JDK 17, подробности и обходы ошибок
   в JOURNAL.md. Перед сборкой в новом терминале: `$env:JAVA_TOOL_OPTIONS="-Djdk.net.unixdomain.tmpdir=C:\Android\tmp"`.
   Тестовый APK против API на этом компьютере:
   `flutter build apk --release --dart-define=API_URL=http://<IP компьютера>:8010/api/v1 --android-project-arg=saudaCleartext=true`.
   Для Google Play: `flutter build appbundle --dart-define=API_URL=https://<домен>/api/v1 --android-project-arg=saudaHost=<домен>` (без cleartext).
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
Уже в проекте (14.12.2026): иконка и экран запуска в фирменных цветах, подписи к запросам камеры, фото и Face ID
на русском и казахском (`ios/Runner/ru.lproj`, `kk.lproj`), Universal Links через `Runner.entitlements`
(`applinks:$(SAUDA_HOST)`, домен в `ios/Flutter/*.xcconfig`), отметка об отсутствии собственного шифрования
(TestFlight не спрашивает про экспорт), минимальная iOS 15.

Mac не нужен: сборка идёт на macOS-машине GitHub (`.github/workflows/ios.yml`, запуск вручную во вкладке Actions).
1. Аккаунт Apple Developer (99 $ в год), Team ID в Membership.
2. App Store Connect → Apps → «+»: новое приложение с Bundle ID `kz.sauda.sauda` (сначала зарегистрировать его в
   Certificates, Identifiers & Profiles, включить Associated Domains).
3. App Store Connect → Users and Access → Integrations → App Store Connect API: ключ с ролью Admin. Скачать `.p8`
   (скачивается один раз), записать Key ID и Issuer ID.
4. GitHub → Settings → Secrets and variables → Actions. Secrets: `APPLE_TEAM_ID`, `APPSTORE_KEY_ID`,
   `APPSTORE_ISSUER_ID`, `APPSTORE_KEY_P8` (содержимое `.p8` в base64: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("AuthKey_XXXX.p8"))`).
   Variables: `SAUDA_API_URL=https://<домен>/api/v1`, `SAUDA_HOST=<домен>`.
5. Actions → iOS → Run workflow, галочка «Sign and upload to TestFlight». Номер сборки = номер запуска.
   Без галочки: проверка, что приложение собирается, без аккаунта Apple.
6. `SAUDA_IOS_APP_ID=<TEAMID>.kz.sauda.sauda` на сервере (файл apple-app-site-association для ссылок).
7. TestFlight: добавить тестировщиков, установить приложение TestFlight на iPhone.

Push-уведомления на телефон пока не подключены (нет Firebase/APNs): когда появятся, добавить в entitlements
`aps-environment` и включить Push Notifications у идентификатора приложения.

## Перед пилотом (сервер)
- `SAUDA_ENVIRONMENT=production`, свой `SAUDA_PUBLIC_URL`, HTTPS, PostgreSQL, `SAUDA_METRICS_TOKEN`.
- Мониторинг: Prometheus собирает `/metrics` (Bearer-токен), алерты на 5xx и p95; балансировщик проверяет
  `/api/v1/health/ready`. Логи запросов с ошибками и медленных (>1 с) пишутся в JSON с `rid`
  (тот же `X-Request-ID` возвращается клиенту).
- Обратная связь: сайт `/feedback`, приложение «Профиль → Обратная связь», чтение `GET /api/v1/feedback`
  (поддержка и администратор).
