"""Catalog module: category tree, attributes and cities."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..core import repo
from ..core.models import Category

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("/categories", response_model=list[Category])
def categories():
    return repo.categories()


@router.get("/categories/{slug}", response_model=Category)
def category(slug: str):
    found = repo.category_by_slug(slug)
    if not found:
        raise HTTPException(404, "Категория не найдена")
    return found


@router.get("/cities", response_model=list[str])
def cities():
    return repo.CITIES
