import logging
import os
from datetime import datetime, timedelta, timezone

import requests

from config import MONTH, YEAR, activity_id, flow_id, sd_id
from module.signer import NZSigner


ACCOUNT_SLOTS = range(1, 5)
BEIJING = timezone(timedelta(hours=8))
ALREADY_SIGNED = ("已经领取", "已领取", "已经签到", "已签到")
ACTIVITY_ERRORS = {
    "101": "Cookie 失效，请更新",
    "99998": "请在 App 绑定区服和角色，再更新 Cookie",
    "300": "签到活动尚未开始",
    "301": "签到活动已结束，请同步上游配置",
}


def sign_daily(signer):
    data, url, headers = signer.get_request_meta(activity_id, flow_id, sd_id, "-1")
    try:
        response = signer.session.post(
            url, headers=headers, data=data, timeout=30, allow_redirects=False
        )
        response.raise_for_status()
    except requests.exceptions.SSLError:
        return False, "腾讯活动接口证书校验失败"
    except requests.exceptions.RequestException:
        return False, "腾讯活动接口请求失败"
    try:
        payload = response.json()
    except ValueError:
        return False, "腾讯活动接口返回了无效数据"

    if not isinstance(payload, dict):
        return False, "腾讯活动接口返回了无效数据"

    code = str(payload.get("ret", ""))
    flow_result = payload.get("flowRet") or {}
    message = str(flow_result.get("sMsg", "")) if isinstance(flow_result, dict) else ""
    message += str(payload.get("msg", ""))
    if code in ACTIVITY_ERRORS:
        return False, ACTIVITY_ERRORS[code]
    if code == "600" or any(phrase in message for phrase in ALREADY_SIGNED):
        return True, "今日已签到"
    mod_result = payload.get("modRet")
    gift = mod_result.get("jData") if isinstance(mod_result, dict) else None
    if isinstance(gift, dict) and gift.get("sPackageName"):
        return True, "签到成功"
    return False, "腾讯未确认签到结果，请核对 App 签到页"


def main():
    # 上游调试日志含请求参数和角色信息。公开工作流只输出账号编号和状态。
    logging.disable(logging.CRITICAL)
    today = datetime.now(BEIJING).date()
    if (today.year, today.month) != (int(YEAR), int(MONTH)):
        print("当前活动配置不适用于今天，请同步上游 config.py。")
        return 1

    signers = {}
    owners = {}
    for slot in ACCOUNT_SLOTS:
        name = f"COOKIES_{slot}"
        cookie = os.environ.get(name, "").strip()
        if not cookie or "\n" in cookie or "\r" in cookie:
            print(f"账号 {slot}：请在 {name} 填写完整的单行 Cookie。")
            continue
        signer = NZSigner(cookies=cookie, activity_id=activity_id, flow_id=flow_id)
        token = signer.parse_token_params()
        user_id = token.get("userId")
        if not user_id or not token.get("token"):
            print(f"账号 {slot}：Cookie 缺少签到登录信息，请重新抓取。")
            continue
        if user_id in owners:
            print(f"账号 {slot}：Cookie 与账号 {owners[user_id]} 属于同一账号。")
            continue
        owners[user_id] = slot
        signers[slot] = signer

    if len(signers) != len(ACCOUNT_SLOTS):
        print("请补齐 4 个不同账号的 Cookie 后重试。")
        return 1

    signed = 0
    for slot, signer in signers.items():
        success, message = sign_daily(signer)
        print(f"账号 {slot}：{message}")
        signed += success
    print(f"已确认今日签到：{signed}/{len(ACCOUNT_SLOTS)}。")
    return int(signed != len(ACCOUNT_SLOTS))


if __name__ == "__main__":
    raise SystemExit(main())
