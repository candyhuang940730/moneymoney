"""任務中心與各關卡共用的伺服器端 FLAG 設定。"""

import os


FLAG_2 = os.environ.get("HYDRA_FLAG_2", "FLAG{Logic_Is_Wealth_In_Darkness}")
FLAG_3 = os.environ.get("HYDRA_FLAG_3", "FLAG{Dark_Comms_XSS_Admin_Bot}")


def get_prologue_flag() -> str:
    return os.environ.get("HYDRA_FLAG_0", "FLAG{an_unexpected_gift_from_hydra}")


def get_admin_coupon_flag() -> str:
    return os.environ.get("ADMIN_COUPON_FLAG", "FLAG{Hydra_Admin_Coupon_Verified}")


def get_admin_dashboard_flag() -> str:
    return (
        os.environ.get("HYDRA_ADMIN_FLAG")
        or os.environ.get("HYDRA_FLAG_4")
        or "FLAG{Weak_Token_Admin_Dashboard_Pwned}"
    )


def get_seller_idor_flag() -> str:
    return os.environ.get("SELLER_IDOR_FLAG", "FLAG{Hydra_IDOR_Private_Intel}")


FLAG_4 = get_admin_dashboard_flag()


def get_chapter_flags() -> dict[str, str]:
    return {
        "00": get_prologue_flag(),
        "01": get_admin_coupon_flag(),
        "02": FLAG_2,
        "03": get_seller_idor_flag(),
        "04": FLAG_3,
        "05": get_admin_dashboard_flag(),
    }
