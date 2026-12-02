"""自动巡检 Webhook 推送器（支持企业微信 / 钉钉 / 飞书 / 通用 JSON Webhook）。

仅主动向用户配置的 Webhook 发送质量告警摘要，不写入 MOM。
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)


def validate_webhook_url(url: str | None) -> tuple[bool, str]:
    clean = (url or "").strip()
    if not clean:
        return True, ""
    if any(ch in clean for ch in ("\r", "\n", "\x00", " ")):
        return False, "Webhook 地址不能包含空格或换行符"
    try:
        parsed = urlparse(clean)
    except Exception:
        return False, "Webhook 地址格式无效"
    if parsed.scheme not in {"http", "https"}:
        return False, "Webhook 地址仅支持 http:// 或 https://"
    if not parsed.netloc:
        return False, "Webhook 地址缺少主机名"
    return True, ""


def detect_webhook_channel(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if "qyapi.weixin.qq.com" in host:
        return "wecom"
    if "oapi.dingtalk.com" in host:
        return "dingtalk"
    if "open.feishu.cn" in host or "open.larksuite.com" in host:
        return "feishu"
    return "generic"


def format_webhook_payload(
    url: str,
    *,
    title: str,
    markdown_text: str,
    metadata: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """按目标平台自动封装 Webhook JSON 报文，返回 `(channel, payload)`。"""
    channel = detect_webhook_channel(url)
    clean_title = (title or "质量巡检告警").strip()[:120]
    clean_body = (markdown_text or "").strip()[:3500]

    if channel == "wecom":
        return channel, {
            "msgtype": "markdown",
            "markdown": {"content": f"### {clean_title}\n{clean_body}"},
        }
    if channel == "dingtalk":
        return channel, {
            "msgtype": "markdown",
            "markdown": {"title": clean_title, "text": f"### {clean_title}\n\n{clean_body}"},
        }
    if channel == "feishu":
        plain = f"【{clean_title}】\n{clean_body}".replace("**", "")
        return channel, {
            "msgtype": "text",
            "content": {"text": plain},
        }
    return channel, {
        "source": "quality-ai-copilot",
        "title": clean_title,
        "text": clean_body,
        "markdown": f"### {clean_title}\n{clean_body}",
        "metadata": metadata or {},
    }


def send_webhook_notification(
    url: str,
    *,
    title: str,
    markdown_text: str,
    metadata: dict[str, Any] | None = None,
    timeout_sec: float = 8.0,
) -> dict[str, Any]:
    """发送 Webhook 通知，永不抛出未捕获异常，如实返回投递状态。"""
    ok_url, reason = validate_webhook_url(url)
    if not ok_url or not (url or "").strip():
        return {
            "ok": False,
            "channel": "invalid",
            "status_code": None,
            "message": reason or "Webhook 地址为空",
        }
    channel, body = format_webhook_payload(url.strip(), title=title, markdown_text=markdown_text, metadata=metadata)
    try:
        with httpx.Client(timeout=timeout_sec) as client:
            resp = client.post(url.strip(), json=body)
        if 200 <= resp.status_code < 300:
            # 企微/钉钉/飞书可能在 HTTP 200 下返回 errcode/code != 0
            try:
                resp_json = resp.json()
            except Exception:
                resp_json = None
            if isinstance(resp_json, dict):
                errcode = resp_json.get("errcode")
                code = resp_json.get("code")
                if (errcode is not None and int(errcode) != 0) or (code is not None and int(code) != 0):
                    errmsg = resp_json.get("errmsg") or resp_json.get("msg") or str(resp_json)[:120]
                    return {
                        "ok": False,
                        "channel": channel,
                        "status_code": resp.status_code,
                        "message": f"平台拒绝推送：{errmsg}",
                    }
            return {
                "ok": True,
                "channel": channel,
                "status_code": resp.status_code,
                "message": f"Webhook 推送成功（{channel}，HTTP {resp.status_code}）",
            }
        return {
            "ok": False,
            "channel": channel,
            "status_code": resp.status_code,
            "message": f"Webhook 推送失败（HTTP {resp.status_code}）",
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("Webhook 推送异常 (%s): %s", channel, exc)
        return {
            "ok": False,
            "channel": channel,
            "status_code": None,
            "message": f"Webhook 网络异常：{exc.__class__.__name__}",
        }
