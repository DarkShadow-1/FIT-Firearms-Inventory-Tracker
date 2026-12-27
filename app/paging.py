"""Pages for long lists (4.0): the Firearms and Accessories lists show 100 rows at a time once a
collection is bigger than that, with Prev / Next, the page numbers and "Show all"."""
from urllib.parse import urlencode

PER_PAGE = 100


def paginate(request, items: list, per_default: int = PER_PAGE) -> dict:
    qp = request.query_params
    per_raw = (qp.get("per") or "").strip().lower()
    per = 0 if per_raw == "all" else (int(per_raw) if per_raw.isdigit() and 10 <= int(per_raw) <= 1000 else per_default)
    total = len(items)
    pages = max(1, -(-total // per)) if per else 1
    try:
        page = min(max(1, int(qp.get("page") or 1)), pages)
    except ValueError:
        page = 1
    start = (page - 1) * per if per else 0
    shown = items[start:start + per] if per else items

    def url(**changes) -> str:
        params = {k: v for k, v in qp.items() if k not in ("page", "per")}
        merged = {**params, **{k: v for k, v in changes.items() if v not in (None, "")}}
        if merged.get("page") == 1:
            merged.pop("page")
        return request.url.path + ("?" + urlencode(merged) if merged else "")

    near = sorted({1, pages, *range(max(1, page - 2), min(pages, page + 2) + 1)})
    links, last = [], 0
    for n in near:
        if n - last > 1:
            links.append(None)                     # "…"
        links.append((n, url(page=n, per=per_raw if per_raw and per_raw != str(per_default) else None)))
        last = n
    keep_per = per_raw if per_raw and per_raw != str(per_default) else None
    return {
        "items": shown, "page": page, "pages": pages, "per": per, "total": total,
        "first": start + 1 if total else 0, "last": start + len(shown),
        "prev": url(page=page - 1, per=keep_per) if page > 1 else "",
        "next": url(page=page + 1, per=keep_per) if page < pages else "",
        "links": links, "all": url(per="all"), "paged_url": url(),
        "active": total > per_default,            # show the pager at all
    }
