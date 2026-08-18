"""通过 SMTP 把日报发到邮箱（仅标准库）。

配置见 config.py 底部的环境变量说明。Gmail 需要「应用专用密码」，
在 https://myaccount.google.com/apppasswords 生成（要求账号已开启两步验证）。
"""

import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

import config


def mail_configured() -> bool:
    return bool(config.MAIL_TO and config.SMTP_USER and config.SMTP_PASS)


def send_report(subject: str, body_html: str, attachment: Path) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = config.SMTP_USER
    msg["To"] = ", ".join(config.MAIL_TO)
    msg.set_content("本邮件为 HTML 正文，完整日报见附件 Markdown。")
    msg.add_alternative(body_html, subtype="html")
    # 用 octet-stream 而非 text/markdown：后者不带 charset，部分客户端
    # 下载附件后会把中文显示成乱码。
    msg.add_attachment(
        attachment.read_bytes(),
        maintype="application",
        subtype="octet-stream",
        filename=attachment.name,
    )

    with smtplib.SMTP_SSL(
        config.SMTP_HOST, config.SMTP_PORT, context=ssl.create_default_context()
    ) as smtp:
        smtp.login(config.SMTP_USER, config.SMTP_PASS)
        smtp.send_message(msg)
