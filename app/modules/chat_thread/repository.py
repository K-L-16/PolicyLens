from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import ChatThread


class ChatThreadRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self,chat_thread: ChatThread) -> ChatThread:
        """添加客服会话"""
        self.session.add(chat_thread)
        return chat_thread

    async def list_by_user_id(self, user_id: int) -> list[ChatThread]:
        """根据用户ID查询客服会话"""
        threads = await self.session.scalars(
            select(ChatThread)
            .where(ChatThread.user_id == user_id)
            .order_by(
                ChatThread.updated_at.desc(),
                ChatThread.created_at.desc()
            )
        )
        return threads.all()

    async def required_owner(self, user_id: int, id: str) -> ChatThread | None:
        """校验指定会话是否属于指定用户"""

        return await self.session.scalar(
            # SELECT * FROM chat_thread WHERE user_id = 1 AND id = '32'
            select(ChatThread)
            .where(ChatThread.id == id, ChatThread.user_id == user_id)
        )

    async def delete(self, chat_thread: ChatThread) -> None:
        """删除指定客服会话"""
        await self.session.delete(chat_thread)