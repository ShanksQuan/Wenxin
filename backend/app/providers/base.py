from abc import ABC, abstractmethod
from typing import List, Optional, Tuple


class ModelProvider(ABC):
    """AI 模型提供商抽象接口"""

    @abstractmethod
    def chat(
        self,
        messages: List[dict],
        tools: Optional[List[dict]] = None,
        stream: bool = False
    ) -> Tuple[str, Optional[List[dict]]]:
        """
        发送对话请求。

        返回: (reply_text, tool_calls)
          - reply_text: AI 回复文本
          - tool_calls: 工具调用列表，无调用时为 None
            每项格式: {'id': str, 'function': {'name': str, 'arguments': str}}
        """

    @abstractmethod
    def vision(self, image_path: str, prompt: str) -> str:
        """
        图片理解。

        返回: AI 对图片的描述文本
        """
