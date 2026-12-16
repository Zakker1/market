# ADR-0009. Секреты на устройстве: Keychain и Keystore вместо SharedPreferences

Дата: 16.12.2026. Статус: принято.

## Контекст
Проверка скилом static-security (Very Good AI Flutter) показала: токен сессии, хэш PIN-кода и его соль приложение
хранило в SharedPreferences. Это обычный файл без шифрования. PIN из 4 цифр с солью перебирается за секунды, если
файл попал в чужие руки, а Android по умолчанию разрешал копировать данные приложения через `adb backup`.

## Решение
- Токен сессии, хэш PIN и соль лежат в `flutter_secure_storage` (Keychain на iOS, Keystore на Android,
  WebCrypto в браузере). Обёртка `mobile/lib/secure_store.dart`.
- При первом чтении значение из старых сборок переносится из SharedPreferences и удаляется оттуда, поэтому
  обновление не разлогинивает людей и не сбрасывает PIN.
- В SharedPreferences остаются только настройки без секретов: язык, тема, включена ли биометрия.
- В `AndroidManifest.xml` выключены `allowBackup` и `fullBackupContent`.

## Последствия
- Новая зависимость `flutter_secure_storage` (лицензия BSD-3-Clause). На Android ей нужен minSdk 23 и выше,
  у Flutter по умолчанию больше.
- Пиннинг сертификатов (тоже совет скила) пока не делаем: нет домена и боевого сертификата. Вернуться при
  запуске (docs/DEPLOY.md).
