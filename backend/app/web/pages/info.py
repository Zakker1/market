"""Help, legal documents, consents, feedback."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ...core import i18n, legal
from ..ui import need_user, render, safe_path, user_of

router = APIRouter(include_in_schema=False)


FAQ = [
    ("Объявления", [
        ("Как подать объявление?", ("Нажмите «Подать объявление», выберите тип, категорию и заполните поля. Перед публикацией "
                                   "можно посмотреть, как объявление увидят покупатели.")),
        ("Сколько объявлений можно опубликовать?", ("До пяти публикаций за сутки. Черновики в лимит не входят: сохраните "
                                                   "объявление как черновик и опубликуйте позже.")),
        ("Почему объявление на проверке?", ("Новые объявления и существенные изменения проверяются автоматически. Если "
                                           "результат неоднозначен, объявление смотрит модератор. Решение придёт в уведомлении.")),
        ("Как работает резерв?", ("Резерв действует 72 часа, его можно один раз продлить ещё на 72 часа. Потом объявление "
                                 "снова становится активным.")),
    ]),
    ("Умный поиск и оплата", [
        ("Что умеет умный поиск?", ("Опишите, что ищете, своими словами на русском или казахском. Бот найдёт подходящие "
                                   "объявления и будет присылать новые совпадения, пока задание активно.")),
        ("Сколько стоит доступ?", "Доступ к умному поиску, «Покупке» и «Обмену» оплачивается за период. Автопродления нет."),
        ("Можно ли платно поднять объявление?", ("Нет, платного продвижения на Sauda нет. Порядок зависит только от "
                                                "совпадения с запросом и свежести.")),
    ]),
    ("Безопасность", [
        ("Продавец просит предоплату. Что делать?", ("Не переводите деньги продавцу напрямую и не переходите по ссылкам на оплату. "
                                                    "Если в объявлении есть кнопка «Купить», платите только ею: продавец получит "
                                                    "деньги, когда вы получите товар. Пожаловаться можно на странице объявления.")),
        ("Как увидеть, где выполнен вход?", ("Откройте профиль, раздел «Безопасность»: там список устройств, и любой сеанс "
                                            "можно завершить.")),
        ("Как сменить номер или email?", ("В разделе «Безопасность». Номер меняется только с подтверждённым email: код "
                                         "придёт в письме и в SMS на новый номер.")),
    ]),
    ("Аккаунт и данные", [
        ("Как скачать свои данные?", "Профиль, раздел «Мои данные», кнопка «Скачать мои данные». Придёт архив ZIP."),
        ("Как удалить аккаунт?", ("Профиль, раздел «Мои данные». Удаление выполняется через 30 дней; если за это время "
                                 "войти, оно отменится.")),
        ("Как временно скрыть объявления?", ("Приостановите аккаунт в разделе «Мои данные»: объявления скроются, поиски "
                                            "остановятся. Чтобы вернуться, просто войдите снова.")),
    ]),
]


@router.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return render(request, "help.html", faq=FAQ, legal_docs=legal.DOCS)


@router.get("/account-deletion", response_class=HTMLResponse)
def account_deletion(request: Request):
    """Public how-to for deleting an account: the URL Google Play asks for in the Data safety form."""
    return render(request, "account_deletion.html")


@router.get("/legal/{doc}", response_class=HTMLResponse)
def legal_page(request: Request, doc: str):
    if doc not in legal.DOCS:
        raise HTTPException(404)
    title, version = legal.DOCS[doc]
    return render(request, f"legal/{doc}.html", doc=doc, doc_title=title, doc_version=version, legal_docs=legal.DOCS)


@router.post("/consent")
def consent_accept(request: Request, next: str = Form("/profile")):
    user = need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    legal.accept(user.id, legal.missing(user.id))
    return RedirectResponse(safe_path(next), status_code=303)



@router.get("/feedback", response_class=HTMLResponse)
def feedback_page(request: Request, sent: int = 0, err: str = ""):
    page = (request.headers.get("referer") or "")[:200]
    return render(request, "feedback.html", sent=sent, err=err[:200], page=page)


@router.post("/feedback")
def feedback_submit(request: Request, kind: str = Form("other"), text: str = Form(""), page: str = Form("")):
    from ...modules import feedback as fb

    user = user_of(request)
    from ...core.ratelimit import client_ip

    client = user.id if user else client_ip(request)
    try:
        body = fb.FeedbackIn(kind=kind if kind in fb.KINDS else "other", text=text[:2000], page=page[:200])
        fb.send(body, user.id if user else None, client[:40])
    except HTTPException as exc:
        return RedirectResponse(f"/feedback?err={quote(str(exc.detail))}", status_code=303)
    except ValueError:
        return RedirectResponse(f"/feedback?err={quote(i18n.gettext('Сообщение слишком короткое'))}", status_code=303)
    return RedirectResponse("/feedback?sent=1", status_code=303)
