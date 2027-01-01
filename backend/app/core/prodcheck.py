"""Start-up check for production (launch prep): a server with development settings must not open to people.

Fatal problems stop the process with a clear message in `docker compose logs app`; warnings are only logged.
Runs when SAUDA_ENVIRONMENT is anything but "development".
"""
from __future__ import annotations

import logging
import os

from .config import settings

log = logging.getLogger("sauda.prodcheck")
DEV_WEBHOOK_SECRET = "dev-webhook-secret"


class Misconfigured(RuntimeError):
    pass


def weak(secret: str, min_len: int = 32) -> bool:
    """A placeholder from env.example or something short enough to guess: it signs payments and QR codes."""
    s = secret.strip().lower()
    return len(s) < min_len or "change-me" in s or "changeme" in s or len(set(s)) < 6


def problems() -> tuple[list[str], list[str]]:
    """(fatal, warnings) for the current settings."""
    fatal: list[str] = []
    warn: list[str] = []
    if settings.environment == "development":
        return fatal, warn
    if settings.database_url.startswith("sqlite"):
        fatal.append("SAUDA_DATABASE_URL: в продакшене нужна PostgreSQL, а не файл SQLite")
    if settings.seed_demo_data:
        fatal.append("SAUDA_SEED_DEMO_DATA=true: демо-объявления попадут к настоящим людям, поставьте false")
    if not settings.public_url.startswith("https://") or "127.0.0.1" in settings.public_url \
            or "localhost" in settings.public_url:
        fatal.append("SAUDA_PUBLIC_URL: нужен адрес сайта с https://")
    if settings.payment_webhook_secret in ("", DEV_WEBHOOK_SECRET) or weak(settings.payment_webhook_secret):
        fatal.append("SAUDA_PAYMENT_WEBHOOK_SECRET: задайте свой случайный ключ не короче 32 символов "
                     "(openssl rand -hex 32); значение из примера не подходит")
    if settings.identity_webhook_secret and weak(settings.identity_webhook_secret):
        fatal.append("SAUDA_IDENTITY_WEBHOOK_SECRET: случайный ключ не короче 32 символов или пусто")
    if settings.metrics_token and weak(settings.metrics_token, 16):
        fatal.append("SAUDA_METRICS_TOKEN: случайное значение не короче 16 символов; значение из примера не подходит")
    if ":change-me@" in settings.database_url:
        fatal.append("POSTGRES_PASSWORD: замените пароль базы из примера на свой случайный")
    if bool(settings.review_phone) != bool(settings.review_code) or \
            (settings.review_code and (len(settings.review_code) != 6 or settings.review_code == settings.dev_sms_code)):
        fatal.append("SAUDA_REVIEW_PHONE и SAUDA_REVIEW_CODE: задаются вместе, код из 6 случайных цифр")
    if (settings.staff_2fa or "auto").lower() not in ("auto", "on"):
        fatal.append("SAUDA_STAFF_2FA: в продакшене вход сотрудников только с кодом из приложения (auto или on)")
    if settings.staff_otp_key and weak(settings.staff_otp_key):
        fatal.append("SAUDA_STAFF_OTP_KEY: случайный ключ не короче 32 символов или пусто")
    if int(os.environ.get("WORKERS", "1") or 1) > 1 and not settings.redis_url:
        warn.append("WORKERS больше 1 без SAUDA_REDIS_URL: лимиты входа умножатся на число процессов")
    if not settings.metrics_token:
        warn.append("SAUDA_METRICS_TOKEN пуст: /metrics закрыт, Prometheus ничего не соберёт")
    if not settings.sentry_dsn:
        warn.append("SAUDA_SENTRY_DSN пуст: ошибки не попадут в GlitchTip/Sentry, только в логи")
    if settings.payment_provider == "test":
        warn.append("SAUDA_PAYMENT_PROVIDER=test: тестовая касса в продакшене отключена, оплата не работает")
    if settings.sms_provider == "console" and not settings.telegram_bot_token and not settings.whatsapp_token:
        warn.append("Нет ни одного канала для кодов входа (SMS, Telegram, WhatsApp): войти будет нельзя")
    if not settings.map_pmtiles_url and "tile.openstreetmap.org" in settings.map_tiles_url:
        warn.append("Карта берёт плитки с openstreetmap.org, их правила запрещают большую нагрузку: "
                    "sh deploy/get-map.sh и SAUDA_MAP_PMTILES_URL=/tiles/kazakhstan.pmtiles")
    if settings.delivery_provider == "cdek" and not (settings.cdek_account and settings.cdek_secret):
        warn.append("SAUDA_DELIVERY_PROVIDER=cdek без SAUDA_CDEK_ACCOUNT и SAUDA_CDEK_SECRET: доставка выключена")
    if settings.review_phone:
        warn.append("Включён вход для проверяющих магазинов (SAUDA_REVIEW_PHONE): уберите после публикации")
    return fatal, warn


def check() -> None:
    fatal, warn = problems()
    for line in warn:
        log.warning("prodcheck: %s", line)
    if fatal:
        for line in fatal:
            log.error("prodcheck: %s", line)
        raise Misconfigured("Настройки не готовы к продакшену: " + "; ".join(fatal))
