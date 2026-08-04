"""
企业微信消息处理（Webhook 回调模式）。

配置步骤：
  1. 在企业微信后台「应用管理」→ 应用 → 「接收消息」中填写回调 URL：
       https://your-domain.com/api/wecom/callback
  2. 填写 Token 和 EncodingAESKey，与 .env 中的值保持一致
  3. 点击「保存」时企业微信会发 GET 请求验证 URL
"""

from __future__ import annotations

import logging
import os
import time
import xml.etree.ElementTree as ET

from flask import Blueprint, request, jsonify

logger = logging.getLogger(__name__)

wecom_bp = Blueprint("wecom", __name__)


# ---------------------------------------------------------------------------
# Webhook 回调（企业微信推送消息入口）
# ---------------------------------------------------------------------------

@wecom_bp.route("/api/wecom/callback", methods=["GET", "POST"])
def wecom_callback():
    """企业微信回调 URL：GET 用于验证，POST 用于接收消息。"""
    from app.channels.wxcrypt import WXBizMsgCrypt

    token       = os.getenv("WECOM_TOKEN", "")
    aes_key     = os.getenv("WECOM_ENCODING_AES_KEY", "")
    corp_id     = os.getenv("WECOM_CORPID", "")
    crypt       = WXBizMsgCrypt(token, aes_key, corp_id)

    msg_signature = request.args.get("msg_signature", "")
    timestamp     = request.args.get("timestamp", "")
    nonce         = request.args.get("nonce", "")

    # ── GET：URL 验证 ────────────────────────────────────────────
    if request.method == "GET":
        echostr = request.args.get("echostr", "")
        ok, result = crypt.verify_url(msg_signature, timestamp, nonce, echostr)
        if not ok:
            logger.warning("[WeCom] URL 验证失败: %s", result)
            return "验证失败", 403
        return result, 200

    # ── POST：接收消息 ───────────────────────────────────────────
    xml_body = request.data.decode("utf-8")
    ok, plain_xml = crypt.decrypt_message(msg_signature, timestamp, nonce, xml_body)
    if not ok:
        logger.warning("[WeCom] 消息解密失败: %s", plain_xml)
        return "success", 200  # 返回 success 避免企业微信重试

    try:
        root = ET.fromstring(plain_xml)
    except ET.ParseError as e:
        logger.warning("[WeCom] XML 解析失败: %s", e)
        return "success", 200

    msg_type  = root.findtext("MsgType", "").lower()
    from_user = root.findtext("FromUserName", "")
    agent_id  = root.findtext("AgentID", "")

    if msg_type != "text":
        return "success", 200

    text = (root.findtext("Content") or "").strip()
    if not text or not from_user:
        return "success", 200

    # 放入后台线程处理，立即返回 success（企业微信要求 5s 内响应）
    import threading
    threading.Thread(
        target=_handle_and_reply,
        args=(from_user, text),
        daemon=True,
    ).start()

    return "success", 200


def _handle_and_reply(wecom_userid: str, text: str) -> None:
    """后台线程：调用 AI，把回复发回给用户。"""
    from app import create_app
    app = _get_app()
    with app.app_context():
        try:
            reply = _process_message(wecom_userid, wecom_userid, text)
            if reply:
                from app.channels.wecom import send_wecom_message
                send_wecom_message(wecom_userid, reply)
        except Exception as e:
            logger.error("[WeCom] 后台处理异常: %s", e, exc_info=True)


def _get_app():
    """获取当前 Flask app 实例（复用已有的，不重新创建）。"""
    from flask import current_app
    try:
        return current_app._get_current_object()
    except RuntimeError:
        from app import create_app
        return create_app()


# ---------------------------------------------------------------------------
# 共享消息处理管道
# ---------------------------------------------------------------------------

def handle_wecom_message(msg: dict) -> str:
    """兼容接口，供其他模块直接调用（如测试）。"""
    sender_id = msg.get("sender_id", "")
    chat_id   = msg.get("chat_id", "")
    text      = msg.get("text", "").strip()
    if not text or not sender_id:
        return ""
    try:
        return _process_message(sender_id, chat_id, text)
    except Exception as e:
        logger.error("[WeCom] 消息处理异常: %s", e, exc_info=True)
        return "抱歉，处理您的消息时出现错误，请稍后再试。"


def _process_message(wecom_userid: str, chat_id: str, content: str) -> str:
    """查找/创建用户和对话，调用 AI，持久化消息，返回回复。"""
    from app.extensions import db
    from app.models.user_info import User, Conversation, Message, beijing_time
    from app.utils.ai_process import generate_enhanced_ai_response, truncate_context

    # 1. 查找或创建用户
    user = User.query.filter_by(wecom_userid=wecom_userid).first()
    if not user:
        user = User(
            username=f"wecom_{wecom_userid}",
            email=f"{wecom_userid}@wecom.auto",
            wecom_userid=wecom_userid,
        )
        user.set_password(os.urandom(16).hex())
        db.session.add(user)
        db.session.flush()

    # 2. 找最近对话（2 小时内视为同一会话）
    conversation = (
        Conversation.query
        .filter_by(user_id=user.id)
        .order_by(Conversation.updated_at.desc())
        .first()
    )
    recent_cutoff = time.time() - 7200
    if not conversation or (
        conversation.updated_at and
        conversation.updated_at.timestamp() < recent_cutoff
    ):
        conversation = Conversation(user_id=user.id, title=content[:50])
        db.session.add(conversation)
        db.session.flush()

    # 3. 保存用户消息
    user_msg = Message(
        conversation_id=conversation.id,
        user_id=user.id,
        role="user",
        content=content,
    )
    db.session.add(user_msg)

    # 4. 取最近 20 条历史
    history = (
        Message.query
        .filter_by(conversation_id=conversation.id)
        .order_by(Message.created_at.desc())
        .limit(20)
        .all()
    )
    history.reverse()
    context = [{"role": m.role, "content": m.content} for m in history]
    context = truncate_context(context, max_tokens=8000)

    # 5. 调用 AI
    reply_text, _, file_paths = generate_enhanced_ai_response(
        content, user.id, context=context, conversation_id=conversation.id
    )

    # 6. 保存 AI 回复
    assistant_msg = Message(
        conversation_id=conversation.id,
        user_id=user.id,
        role="assistant",
        content=reply_text,
    )
    db.session.add(assistant_msg)
    conversation.updated_at = beijing_time()
    db.session.commit()

    # 7. 文件发送（如有生成文件）
    if file_paths:
        import threading
        from app.channels.wecom import send_wecom_message
        def _send_files():
            for fp in file_paths:
                try:
                    # 企业微信 Webhook 模式暂不支持文件上传，记录日志
                    logger.info("[WeCom] 生成文件待发送: %s → %s", wecom_userid, fp)
                except Exception as e:
                    logger.warning("[WeCom] 文件处理失败 %s: %s", fp, e)
        threading.Thread(target=_send_files, daemon=True).start()

    return reply_text
