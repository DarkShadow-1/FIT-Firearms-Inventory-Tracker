from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..services.search import search_all
from ..web import render

router = APIRouter()


@router.get("/search")
def search_page(request: Request, q: str = "", db: Session = Depends(get_db)):
    q = q.strip()
    back = "/search?q=" + quote(q)
    groups = search_all(db, q, back=quote(back, safe="")) if q else {}
    total = sum(len(v) for v in groups.values())
    return render(request, "search.html", {"q": q, "groups": groups, "total": total})
