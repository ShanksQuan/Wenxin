import os
import base64
from typing import List, Optional, Tuple
from app.providers.base import ModelProvider


class DashScopeProvider(ModelProvider):
    """DashScope 提供商（仅用于图片识别 qwen-vl-ocr）"""

    def __init__(self):
        self.api_key = os.getenv('DASHSCOPE_API_KEY')

    def chat(
        self,
        messages: List[dict],
        tools: Optional[List[dict]] = None,
        stream: bool = False
    ) -> Tuple[str, Optional[List[dict]]]:
        raise NotImplementedError('DashScope provider 仅用于图片识别，文本对话请使用 MiniMax provider')

    def vision(self, image_path: str, prompt: str) -> str:
        import dashscope
        from dashscope import Generation

        dashscope.api_key = self.api_key

        if os.name == 'nt':
            file_url = f'file:///{image_path}'
        else:
            file_url = f'file://{image_path}'

        messages = [
            {
                'role': 'user',
                'content': [
                    {'text': prompt},
                    {'image': file_url}
                ]
            }
        ]
        response = Generation.call(
            model='qwen-vl-ocr',
            messages=messages,
            result_format='message',
            temperature=0.7,
            top_p=0.8,
            top_k=50,
            max_tokens=1500,
            repetition_penalty=1.05
        )
        return response.output.choices[0].message.content.strip()
