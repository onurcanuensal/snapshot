from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app import config, i18n

templates = Jinja2Templates(directory=config.APP_DIR / "templates")
templates.env.filters["local"] = lambda d: d.astimezone(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y %H:%M")


def pick_lang(request: Request, cookie, langs):
    """?lang= wins, then the cookie, then the browser's languages."""
    accepted = [p.split(";")[0].strip()[:2].lower() for p in request.headers.get("accept-language", "").split(",")]
    for lang in (request.query_params.get("lang"), request.cookies.get(cookie), *accepted):
        if lang in langs:
            return lang
    return langs[0]


def render(request, name, worker=False, status=200, **context):
    cookie, texts = ("wl", i18n.WORKER) if worker else ("ui", i18n.CHEF)
    lang = pick_lang(request, cookie, tuple(texts))
    response = templates.TemplateResponse(
        request, name, {"lang": lang, "langs": tuple(texts), "t": texts[lang], **context}, status_code=status
    )
    if request.query_params.get("lang") == lang:
        response.set_cookie(cookie, lang, max_age=365 * 86400, samesite="lax", httponly=True)
    return response


def set_private_cookie(response, key, value, max_age, path="/"):
    response.set_cookie(key, value, max_age=max_age, path=path, httponly=True, samesite="lax",
                        secure=config.BASE_URL.startswith("https://"))


def client_ip(request):
    return request.client.host if request.client else "?"
