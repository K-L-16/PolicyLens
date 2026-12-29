from app.core.exceptions import ApplicationError


class ChatThreadNotFound(ApplicationError):
    """当前会话不存在 或者 不属于current user"""

    status_code = 404
    code: str = "CHAT_THREAD_NOT_FOUND"
    message = "Conversation not found"
