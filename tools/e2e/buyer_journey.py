"""A buyer's whole path, the way a person does it: starts on a computer, finishes on a phone.

Computer (1440x900): search «айфон» on the home page, open the listing, add it to favourites as a guest, sign in from
«Написать продавцу», ask the seller a question, press «Купить» and leave the payment page. Phone (iPhone 14), the
same number: the viewed listing and the open order are there, pay, the seller (demo account) marks «Передал товар»,
the buyer enters the code from the notification and leaves a review. Needs a fresh demo database and the dev code.

    backend\\.venv\\Scripts\\python tools\\e2e\\buyer_journey.py http://127.0.0.1:8010
"""
import os
import random
import re
import sys

from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8010").rstrip("/")
BUYER = f"70155{random.randint(10000, 99999)}"  # a new number each run: one number soon hits the code limit
SELLER = "7000000001"  # first demo seller (core/seed.py demo_phone)
problems: list[str] = []


def watch(page, where: str) -> None:
    page.on("pageerror", lambda e: problems.append(f"{where}: JS error {e}"))
    page.on("response", lambda r: r.status >= 500 and problems.append(f"{where}: HTTP {r.status} {r.url}"))


def login(page, phone: str, nxt: str) -> None:
    if "/login" not in page.url:
        page.goto(f"{BASE}/login?next={nxt}")
    page.locator("input[name=phone]").first.fill(phone)
    page.get_by_role("button", name="Получить код").click()
    code = re.search(r"код (\d{4,6})", page.locator("main").inner_text()).group(1)
    page.locator("input[name=code]").fill(code)
    if page.locator("input[type=checkbox]").count():
        page.locator("input[type=checkbox]").first.check()
    page.get_by_role("button", name="Войти").last.click()
    page.wait_for_load_state("networkidle")


def check(cond: bool, text: str) -> None:
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        problems.append(text)


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get("SAUDA_CHROME") or None)

    desk = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ru-RU").new_page()
    watch(desk, "computer")
    desk.goto(BASE + "/")
    desk.get_by_placeholder("iPhone 15 Pro", exact=False).first.fill("айфон")
    with desk.expect_navigation():
        desk.keyboard.press("Enter")
    href = desk.locator("a[href^='/listing/']").first.get_attribute("href")
    check(bool(href), "поиск «айфон» находит объявление")
    desk.goto(BASE + href)
    desk.get_by_role("button", name="В избранное").first.click()
    desk.get_by_role("button", name="Написать продавцу").first.click()
    login(desk, BUYER, href)
    check(desk.url.split("?")[0].split("#")[0].endswith(href), "после входа покупатель вернулся в объявление")
    check(desk.get_by_role("button", name="В избранном").count() > 0, "избранное гостя перенеслось в аккаунт")
    desk.get_by_role("button", name="Какой минимальный торг?").first.click()
    desk.wait_for_load_state("networkidle")
    check("/chats/" in desk.url, "вопрос продавцу ушёл в чат")
    desk.goto(BASE + href)
    desk.get_by_role("button", name="Купить").first.click()
    desk.wait_for_load_state("networkidle")
    check("/pay/" in desk.url and "iPhone" in desk.locator("main").inner_text(), "касса открылась с названием товара")

    phone = browser.new_context(**p.devices["iPhone 14"], locale="ru-RU").new_page()
    watch(phone, "phone")
    login(phone, BUYER, "/")
    check("Вы недавно смотрели" in phone.locator("main").inner_text(), "на телефоне видно просмотренное")
    phone.goto(BASE + href)
    phone.locator("text=Ваш заказ").first.click()
    phone.wait_for_load_state("networkidle")
    order = phone.url.split("?")[0]
    check(phone.get_by_role("button", name="Написать продавцу").count() > 0, "из заказа можно написать продавцу")
    phone.locator("form[action$='/pay'] button").click()
    phone.get_by_role("button", name="Оплатить").first.click()
    phone.wait_for_load_state("networkidle")
    check("Оплата прошла" in phone.locator("main").inner_text(), "оплата на телефоне прошла")

    seller = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    watch(seller, "seller")
    login(seller, SELLER, order.replace(BASE, ""))
    seller.get_by_role("button", name="Передал товар").click()
    seller.wait_for_load_state("networkidle")

    phone.goto(BASE + "/notifications")
    code = re.search(r"Код получения: (\d+)", phone.locator("main").inner_text())
    check(bool(code), "код получения пришёл в уведомления")
    phone.goto(order)
    phone.locator("input[name=code]").fill(code.group(1) if code else "000000")
    phone.get_by_role("button", name="Товар получен").click()
    phone.wait_for_load_state("networkidle")
    check("Сделка завершена" in phone.locator("main").inner_text(), "сделка завершена по коду")
    browser.close()

print("\n".join(problems) if problems else "Путь покупателя пройден без ошибок")
sys.exit(1 if problems else 0)
