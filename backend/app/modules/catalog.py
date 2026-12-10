"""Catalog module: category tree, attributes and cities."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..core import store
from ..core.models import Category

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("/categories", response_model=list[Category])
def categories():
    return store.CATEGORIES


@router.get("/categories/{slug}", response_model=Category)
def category(slug: str):
    found = store.category_by_slug(slug)
    if not found:
        raise HTTPException(404, "Категория не найдена")
    return found


@router.get("/cities", response_model=list[str])
def cities():
    return store.CITIES
