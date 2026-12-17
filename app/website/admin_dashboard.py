"""HYDRA Underground 管理員 Dashboard 與弱驗證權限提升挑戰。

提供 /site/admin/dashboard 使用者管理頁面：
- 使用無簽章的 Base64 JSON Cookie (`hydra_auth`) 模擬弱驗證權限提升關卡。
- 非管理員存取時回傳 403 提示頁與回應標頭線索；竄改為 admin 即可解鎖並取得 FLAG。
"""

import base64
import json
import os
import secrets

from flask import (
    abort,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.website.database import DEFAULT_ADMIN_USERNAME, Database

# 管理員 Dashboard 解鎖 FLAG，可由環境變數 HYDRA_ADMIN_FLAG 覆寫
ADMIN_DASHBOARD_FLAG = os.environ.get(
    "HYDRA_ADMIN_FLAG", "FLAG{Weak_Token_Admin_Dashboard_Pwned}"
)


def encode_hydra_auth_cookie(user) -> str:
    """將登入身分編碼為無簽章 Base64 JSON（供弱驗證權限提升教學使用）。"""
    is_admin = bool(user["is_admin"])
    payload = {
        "uid": user["id"],
        "username": user["UserName"],
        "role": "admin" if is_admin else user["user_role"],
        "is_admin": is_admin,
    }
    raw_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return base64.b64encode(raw_json.encode("utf-8")).decode("ascii")


def decode_hydra_auth_cookie(raw_token: str | None) -> dict | None:
    """寬鬆解析 Base64 JSON Cookie（刻意不驗證 HMAC／簽章）。"""
    if not raw_token:
        return None
    cleaned = raw_token.strip().strip('"')
    if not cleaned:
        return None

    padded = cleaned + "=" * (-len(cleaned) % 4)
    for decoder in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            decoded_bytes = decoder(padded.encode("ascii"))
            data = json.loads(decoded_bytes.decode("utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            continue
    return None


def _get_admin_csrf_token() -> str:
    token = session.get("admin_dashboard_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["admin_dashboard_csrf"] = token
    return token


def _verify_admin_csrf() -> None:
    expected = session.get("admin_dashboard_csrf", "")
    submitted = request.form.get("admin_csrf", "")
    if not expected or not secrets.compare_digest(expected, submitted):
        abort(400, description="表單 CSRF 驗證失敗，請重新整理後再試")


def _evaluate_admin_access(current_site_user) -> tuple[bool, str, dict]:
    """檢查目前請求是否具備管理員 Dashboard 權限。"""
    raw_cookie = request.cookies.get("hydra_auth")
    decoded = decode_hydra_auth_cookie(raw_cookie)

    if current_site_user and bool(current_site_user["is_admin"]):
        claims = decoded or {
            "uid": current_site_user["id"],
            "username": current_site_user["UserName"],
            "role": "admin",
            "is_admin": True,
        }
        return True, "session_admin", claims

    # 弱驗證漏洞：直接信任未簽章的 hydra_auth Base64 JSON 內容
    if isinstance(decoded, dict):
        token_role = str(decoded.get("role", "")).strip().lower()
        token_is_admin = decoded.get("is_admin") is True or (
            isinstance(decoded.get("is_admin"), str)
            and decoded.get("is_admin", "").strip().lower() in ("true", "1", "yes")
        )
        if token_is_admin or token_role in ("admin", "root", "superadmin"):
            return True, "hydra_auth_token", decoded

    fallback_claims = decoded or {
        "uid": current_site_user["id"] if current_site_user else None,
        "username": current_site_user["UserName"] if current_site_user else "anonymous",
        "role": current_site_user["user_role"] if current_site_user else "guest",
        "is_admin": False,
    }
    return False, "denied", fallback_claims


def register_admin_routes(website_bp, db: Database, load_site_user, login_required):
    """將管理員 Dashboard 與使用者管理路由註冊到 website_bp。"""

    @website_bp.get("/admin")
    @login_required
    def admin_index():
        return redirect(url_for("website.admin_dashboard"))

    @website_bp.get("/admin/dashboard")
    @login_required
    def admin_dashboard():
        current_site_user = load_site_user()
        allowed, access_source, claims = _evaluate_admin_access(current_site_user)
        raw_token = request.cookies.get("hydra_auth") or encode_hydra_auth_cookie(
            current_site_user
        )

        if not allowed:
            resp = make_response(
                render_template(
                    "website/admin_locked.html",
                    current_user=current_site_user,
                    claims=claims,
                    raw_token=raw_token,
                ),
                403,
            )
            resp.headers["X-Hydra-Auth-Hint"] = (
                "cookie=hydra_auth; encoding=base64(json); signature=none"
            )
            if "hydra_auth" not in request.cookies and current_site_user:
                resp.set_cookie("hydra_auth", raw_token, samesite="Lax")
            return resp

        users = [dict(row) for row in db.list_users()]
        stats = {
            "total": len(users),
            "admins": sum(1 for u in users if u["is_admin"]),
            "sellers": sum(
                1 for u in users if not u["is_admin"] and u["user_role"] == "seller"
            ),
            "buyers": sum(
                1 for u in users if not u["is_admin"] and u["user_role"] == "buyer"
            ),
            "active": sum(1 for u in users if u["is_active"]),
        }

        flag = os.environ.get("HYDRA_ADMIN_FLAG", ADMIN_DASHBOARD_FLAG)
        resp = make_response(
            render_template(
                "website/admin_dashboard.html",
                current_user=current_site_user,
                users=users,
                stats=stats,
                claims=claims,
                access_source=access_source,
                admin_dashboard_flag=flag,
                default_admin_username=DEFAULT_ADMIN_USERNAME,
                admin_csrf_token=_get_admin_csrf_token(),
            )
        )
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @website_bp.post("/admin/users/<int:user_id>/toggle-active")
    @login_required
    def admin_toggle_user_active(user_id):
        current_site_user = load_site_user()
        allowed, _, _ = _evaluate_admin_access(current_site_user)
        if not allowed:
            abort(403, description="需要管理員權限才能操作使用者帳號")

        _verify_admin_csrf()
        if current_site_user and current_site_user["id"] == user_id:
            flash("無法停用目前正在登入的操作帳號。", "admin_error")
            return redirect(url_for("website.admin_dashboard"))

        if not db.toggle_user_active(user_id):
            flash("無法變更此帳號狀態（預設管理員受系統保護或帳號不存在）。", "admin_error")
        else:
            flash("使用者啟用狀態已更新。", "admin_success")
        return redirect(url_for("website.admin_dashboard"))

    @website_bp.post("/admin/users/<int:user_id>/role")
    @login_required
    def admin_change_user_role(user_id):
        current_site_user = load_site_user()
        allowed, _, _ = _evaluate_admin_access(current_site_user)
        if not allowed:
            abort(403, description="需要管理員權限才能變更使用者角色")

        _verify_admin_csrf()
        new_role = request.form.get("user_role", "").strip()
        if new_role not in ("buyer", "seller"):
            abort(400, description="無效的使用者角色")

        if not db.update_user_role(user_id, new_role):
            flash("無法變更此帳號角色（預設管理員受系統保護或帳號不存在）。", "admin_error")
        else:
            flash(f"使用者角色已更新為 {new_role}。", "admin_success")
        return redirect(url_for("website.admin_dashboard"))
