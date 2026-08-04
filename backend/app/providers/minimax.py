import re
import os
from typing import List, Optional, Tuple
from app.providers.base import ModelProvider

_client_cache: dict = {}

REASONING_MODEL = os.getenv('MINIMAX_MODEL', 'MiniMax-M2.7')
FAST_MODEL      = os.getenv('MINIMAX_FAST_MODEL', 'MiniMax-M2.7-highspeed')


def _strip_think(text: str) -> str:
    """移除 MiniMax 推理模型输出的 <think>...</think> 思考过程"""
    return re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()


class MiniMaxProvider(ModelProvider):
    """MiniMax 模型提供商（OpenAI 兼容接口）"""

    def __init__(self):
        self.api_key  = os.getenv('MINIMAX_API_KEY')
        self.group_id = os.getenv('MINIMAX_GROUP_ID')
        self.model    = REASONING_MODEL
        self.base_url = 'https://api.minimaxi.com/v1/'

    def _get_client(self):
        from openai import OpenAI
        key = (self.api_key, self.base_url)
        if key not in _client_cache:
            _client_cache[key] = OpenAI(
                api_key=self.api_key,
                base_url=self.base_url,
            )
        return _client_cache[key]

    def chat(
        self,
        messages: List[dict],
        tools: Optional[List[dict]] = None,
        stream: bool = False,
        model: Optional[str] = None,
    ) -> Tuple[str, Optional[List[dict]]]:
        client = self._get_client()
        use_model = model or self.model

        kwargs = {
            'model': use_model,
            'messages': messages,
            'max_tokens': 2048,
        }
        if tools:
            kwargs['tools'] = tools

        response = client.chat.completions.create(**kwargs)
        choice  = response.choices[0]
        message = choice.message

        reply_text = _strip_think(message.content or '')
        tool_calls = None

        if message.tool_calls:
            tool_calls = [
                {
                    'id': tc.id,
                    'type': 'function',
                    'function': {
                        'name': tc.function.name,
                        'arguments': tc.function.arguments,
                    }
                }
                for tc in message.tool_calls
            ]

        return reply_text, tool_calls

    def vision(self, image_path: str, prompt: str) -> str:
        raise NotImplementedError('MiniMax 暂不支持图片识别，请使用 DashScope provider')

