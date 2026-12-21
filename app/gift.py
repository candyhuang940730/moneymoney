"""同一主站的公開彩蛋。與僅限本機的客服設定分開。"""

from io import BytesIO
from ipaddress import ip_address
import os
from urllib.parse import urlsplit

from flask import (
    Blueprint, abort, current_app, has_request_context, make_response,
    render_template, request, send_file, url_for,
)

from app.flag_settings import get_prologue_flag


gift_bp = Blueprint("gift", __name__, url_prefix="/gift")


def _origin():
    configured = current_app.config.get("HYDRA_PUBLIC_URL") or os.getenv("HYDRA_PUBLIC_URL")
    base = configured or (request.host_url if has_request_context() else "http://127.0.0.1:5000")
    try:
        url = urlsplit(base)
        host, port = url.hostname, url.port
        if (url.scheme not in {"http", "https"} or not host or url.username is not None
                or url.path not in {"", "/"} or url.query or url.fragment or port == 0
                or any(c.isspace() or c == "\\" for c in base)):
            raise ValueError
        local = host == "localhost"
        if not local:
            try:
                address = ip_address(host)
            except ValueError:
                # 未指定公開網址時，不以外來的任意 Host 產生 QR Code。
                if not configured:
                    raise
            else:
                if address.is_unspecified:
                    raise ValueError
                local = address.is_loopback
        return f"{url.scheme}://{url.netloc}", local
    except ValueError:
        abort(400, description="請使用可連線的 IP，或設定正確的 HYDRA_PUBLIC_URL。")


def gift_url() -> str:
    origin, _ = _origin()
    path = url_for("gift.page") if has_request_context() else "/gift"
    return origin + path


@gift_bp.get("")
def page():
    origin, local = _origin()
    html = render_template(
        "gift.html", local=local, origin=origin, prologue_flag=get_prologue_flag()
    )
    response = make_response(html)
    response.cache_control.no_store = True
    return response


@gift_bp.get("/qr.png")
def qr():
    # 延遲載入，舊環境尚未更新時仍可開啟網站其他頁面。
    import segno

    origin, _ = _origin()
    buf = BytesIO()
    code = segno.make_qr(origin + url_for("gift.image"), error="m")
    code.save(buf, kind="png", scale=12, border=4)
    buf.seek(0)
    response = send_file(buf, mimetype="image/png")
    response.headers["Cache-Control"] = "no-store"
    return response


@gift_bp.get("/image.png")
def image():
    return send_file("static/gift.png", mimetype="image/png")
