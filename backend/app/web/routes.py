"""Server-rendered web pages. They call the same module functions as the API.

Each area has its own file in app/web/pages; what they share is in app/web/ui.py.
"""
from fastapi import APIRouter

from .pages import (
    admin,
    catalog,
    chats,
    favorites,
    identity,
    info,
    listing,
    login,
    moderation,
    notifications,
    orders,
    payments,
    people,
    post,
    profile,
    security,
    site_files,
    tasks,
)

router = APIRouter(include_in_schema=False)
for area in (
    admin,
    catalog,
    chats,
    favorites,
    identity,
    info,
    listing,
    login,
    moderation,
    notifications,
    orders,
    payments,
    people,
    post,
    profile,
    security,
    site_files,
    tasks,
):
    router.include_router(area.router)
