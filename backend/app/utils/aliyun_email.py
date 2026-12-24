import os

from alibabacloud_dm20151123.client import Client as DmClient
from alibabacloud_dm20151123.models import SingleSendMailRequest
from alibabacloud_tea_openapi import models as open_api_models

REQUIRED_KEYS = ("ALIYUN_ACCESS_KEY_ID", "ALIYUN_ACCESS_KEY_SECRET", "ALIYUN_MAIL_FROM")


def is_email_configured() -> bool:
    """是否已配置阿里云邮件推送所需的三项环境变量。"""
    return all((os.getenv(key) or "").strip() for key in REQUIRED_KEYS)


def send_email_code(email: str, code: str):
    if not is_email_configured():
        raise RuntimeError("阿里云邮件服务未配置（ALIYUN_ACCESS_KEY_ID / ALIYUN_ACCESS_KEY_SECRET / ALIYUN_MAIL_FROM）")

    config = open_api_models.Config(
        access_key_id=os.getenv("ALIYUN_ACCESS_KEY_ID"),
        access_key_secret=os.getenv("ALIYUN_ACCESS_KEY_SECRET"),
        endpoint="dm.aliyuncs.com",
    )
    client = DmClient(config)

    request = SingleSendMailRequest(
        account_name=os.getenv("ALIYUN_MAIL_FROM"),
        address_type=1,
        to_address=email,
        reply_to_address=True,
        subject="【二手车智能平台】登录验证码",
        html_body=f"""
        <p>您的登录验证码是：</p>
        <h2>{code}</h2>
        <p>5 分钟内有效，请勿泄露。</p>
        """,
    )

    try:
        client.single_send_mail(request)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"验证码邮件发送失败: {exc}") from exc
