from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, read from environment variables or backend/.env."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="SAUDA_", extra="ignore")

    app_name: str = "Sauda"
    # PAY-002: who receives payments for access, printed on receipts (filled in once the company is registered)
    operator_name: str = ""
    operator_bin: str = ""
    operator_address: str = ""
    environment: str = "development"
    api_prefix: str = "/api/v1"
    # In development the SMS provider is not connected: every code is accepted if it equals this value.
    dev_sms_code: str = "1234"
    default_language: str = "ru"
    # SQLite file for quick local runs; PostgreSQL in docker-compose:
    # SAUDA_DATABASE_URL=postgresql+psycopg://sauda:sauda_dev@localhost:5433/sauda
    database_url: str = "sqlite:///./sauda.db"
    seed_demo_data: bool = True

    # Listing photos. "local" keeps files in media_dir and serves them at /media; "s3" uses the settings below
    # (SeaweedFS from docker-compose: endpoint http://localhost:8333, any keys).
    media_backend: str = "local"
    media_dir: str = "./media"
    max_photo_mb: int = 10
    max_photos: int = 10
    daily_publications: int = 5  # ADV-001: publications per account in 24 hours (preliminary, ТЗ section 18)
    s3_endpoint: str = ""
    s3_region: str = "us-east-1"
    s3_bucket: str = "sauda-media"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_public_url: str = ""

    # Delivery channels. "console" only writes to the log (development); real providers need keys in .env.
    # Notifications are sent in a background thread; tests switch it off to check results at once.
    notify_async: bool = True
    sms_provider: str = "console"        # console | mobizon
    mobizon_api_key: str = ""
    mobizon_api_url: str = "https://api.mobizon.kz"
    mobizon_sender: str = ""             # registered alpha name; empty = account default
    # Sign-in codes (no domain needed, see ADR-0005). Channels are tried in this order; one that is not set up
    # is skipped, and the person can ask for the code through another one on the sign-in page.
    otp_channels: str = "telegram,whatsapp,sms"
    telegram_bot_token: str = ""        # from @BotFather; the bot reads updates by long polling, no webhook
    telegram_bot_username: str = ""     # without @, for the t.me link on the sign-in page
    telegram_polling: bool = True       # run the bot loop in this process (one process per bot token)
    telegram_gateway_token: str = ""    # Telegram Gateway (gateway.telegram.org): codes by phone number, paid
    whatsapp_token: str = ""            # WhatsApp Cloud API access token (Meta)
    whatsapp_phone_number_id: str = ""
    whatsapp_template: str = "auth_code"  # approved authentication template with a copy-code button
    whatsapp_lang: str = "ru"
    whatsapp_api_version: str = "v21.0"
    push_provider: str = "console"       # console | fcm
    fcm_project_id: str = ""
    fcm_credentials_file: str = ""       # path to the Firebase service account JSON
    email_provider: str = "console"      # console | smtp
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Sauda <no-reply@sauda.kz>"
    android_package: str = "kz.sauda.sauda"  # deep links: /.well-known/assetlinks.json
    android_sha256: str = ""  # signing certificate fingerprint(s), comma separated; empty = no file
    ios_app_id: str = ""  # TEAMID.bundle.id for apple-app-site-association; empty = no file
    public_url: str = "http://127.0.0.1:8010"  # used in links inside email and push

    # Paid access to "Покупка", "Обмен" and the bot (concept 9). Off until prices are approved:
    # then everyone has access. Month price 0 = the monthly plan is not offered yet.
    db_pool_size: int = 10  # per worker process; PostgreSQL max_connections must cover workers × (size + overflow)
    db_max_overflow: int = 20
    # Search Console / Yandex Webmaster ownership checks: the content value of their <meta> tag
    google_site_verification: str = ""
    yandex_verification: str = ""
    hero_3d: bool = True  # film (3D scene) behind the home hero; false keeps the plain CSS background
    vapid_private_key: str = ""  # Web Push key (PEM); made automatically in development
    vapid_subject: str = "mailto:support@sauda.kz"
    identity_required: bool = False  # ID-001: require a confirmed identity to publish (rules not approved yet)
    identity_webhook_secret: str = ""
    egov_provider: str = ""  # "" = the eGov Mobile stand-in in development, off elsewhere; "sigex" = a real signature
    sigex_url: str = "https://sigex.kz"  # shows the QR for eGov Mobile and returns the signature (core/egov.py)
    ncanode_url: str = "http://ncanode:14579"  # our own service that checks the signature and reads the certificate
    vin_report_url: str = ""  # a partner's paid car history, its address with {vin}; empty = no button
    webrtc_stun: str = "stun:stun.l.google.com:19302"  # comma-separated; calls in the chat (modules/calls.py)
    webrtc_turn_url: str = ""  # with a TURN relay the two sides never see each other's IP address
    webrtc_turn_user: str = ""
    webrtc_turn_password: str = ""
    translate_url: str = ""  # LibreTranslate-compatible server with Kazakh, e.g. self-hosted in Kazakhstan
    translate_key: str = ""
    # «Описание по фото»: an optional vision model reads the photo; without a key a local draft is made from
    # similar listings and the picture's colour (core/describe.py). The key is the operator's, never the user's.
    vision_api_key: str = ""
    vision_model: str = "claude-opus-5-5"
    max_video_mb: int = 50
    max_video_sec: int = 60
    watermark_text: str = "Sauda"  # put on every listing photo and video; empty turns it off
    ffmpeg_path: str = "ffmpeg"  # video is converted to H.264 MP4 with the watermark when ffmpeg is installed
    pow_after: int = 3  # sign-in codes from one address in 15 minutes before a proof of work is asked (0: never)
    # Staff sign-in (ADR-0017). Phones listed here become admins when they sign in (comma separated).
    admin_phones: str = ""
    # Second factor for support, moderators and admins: a code from an authenticator app after the SMS code.
    # auto = required everywhere except development; on / off force it.
    staff_2fa: str = "auto"
    staff_otp_key: str = ""  # encrypts TOTP secrets; empty = derived from SAUDA_PAYMENT_WEBHOOK_SECRET
    # Map search (/map). Tiles: OpenStreetMap is fine for development and small traffic (its usage policy forbids
    # heavy use); for launch point this to own tiles (Protomaps/OpenMapTiles in KZ) or a paid provider.
    map_tiles_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    map_attribution: str = "© OpenStreetMap"
    # Own vector map: one PMTiles file of Kazakhstan next to the site (deploy/get-map.sh), e.g. /tiles/kazakhstan.pmtiles.
    # When set, the map asks no outside server and map_tiles_url is not used (ADR-0025).
    map_pmtiles_url: str = ""
    # Delivery to a pickup point (core/delivery.py). "cdek" needs a contract, "stub" is the stand-in for development.
    delivery_provider: str = ""
    cdek_account: str = ""
    cdek_secret: str = ""
    cdek_api_url: str = "https://api.cdek.ru/v2"  # the company's test contour: https://api.edu.cdek.ru/v2
    cdek_tariff: int = 136  # «Посылка склад-склад»: office to office; the contract may name another one
    # Shared rate-limit counters for several workers or servers, e.g. redis://redis:6379/0; empty = memory
    redis_url: str = ""
    metrics_token: str = ""  # bearer token for /metrics; empty = only in development
    search_backend: str = "sql"  # sql | opensearch (ADR-0003)
    opensearch_url: str = "http://localhost:9200"
    opensearch_index: str = "listings"
    tasks_interval_sec: int = 300  # background search tasks; 0 turns the loop off (tests, one-off scripts)
    paywall_enabled: bool = False
    price_day: int = 50
    # Paid features (ТЗ 12). The prices are preliminary (ТЗ 18) and are changed in the admin panel (ADM-002);
    # 0 switches a feature off (closing becomes free, a plan is not sold).
    price_month: int = 990
    price_shop_month: int = 0  # shop subscription; 0 until the price is approved (ТЗ 18)
    shop_daily_publications: int = 50
    price_close: int = 100  # final closing of a sale listing without a sale; «Продано» is always free (concept 9)
    price_close_multi: int = 200  # the same for a whole multi-listing, whatever the number of positions
    price_pack_s: int = 990  # seller package: a higher daily publication limit for 30 days, nothing else
    price_pack_l: int = 1990
    pack_s_daily: int = 20
    pack_l_daily: int = 50
    payment_provider: str = "test"       # test = built-in checkout page for development only
    payment_webhook_secret: str = "dev-webhook-secret"  # HMAC key of provider callbacks; set a real one

    # Launch prep (ADR-0014). Error monitoring: DSN of GlitchTip (our server in KZ) or Sentry; empty = off.
    sentry_dsn: str = ""
    sentry_traces_rate: float = 0.0  # share of requests traced for performance; 0 keeps only errors
    release: str = ""  # image version, set by the deploy (git commit); errors are grouped by it
    # One phone number for App Store / Google Play reviewers: the code is fixed and nothing is sent.
    review_phone: str = ""  # +77XXXXXXXXX, an unused number
    review_code: str = ""   # six random digits, written only in the store consoles


settings = Settings()
