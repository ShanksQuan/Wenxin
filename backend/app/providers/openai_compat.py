import os
import re
from typing import List, Optional, Tuple
from app.providers.base import ModelProvider

_client_cache: dict = {}


def _strip_think(text: str) -> str:
    return re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()


class OpenAICompatProvider(ModelProvider):
    """通用 OpenAI 兼容接口 Provider（支持本地代理如 Hyperspace）"""

    def __init__(self):
        self.api_key  = os.getenv('OPENAI_COMPAT_API_KEY', 'sk-placeholder')
        self.base_url = os.getenv('OPENAI_COMPAT_BASE_URL', 'http://localhost:6655/v1')
        self.model    = os.getenv('OPENAI_COMPAT_MODEL', 'gpt-4o')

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
        raise NotImplementedError('请使用 DashScope provider 处理图片')
