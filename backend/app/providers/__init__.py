from app.providers.base import ModelProvider

def get_provider(provider_name: str = None) -> ModelProvider:
    """根据配置返回对应的 ModelProvider 实例"""
    import os
    name = provider_name or os.getenv('MODEL_PROVIDER', 'minimax')
    if name == 'minimax':
        from app.providers.minimax import MiniMaxProvider
        return MiniMaxProvider()
    elif name == 'dashscope':
        from app.providers.dashscope import DashScopeProvider
        return DashScopeProvider()
    else:
        raise ValueError(f'未知的模型提供商: {name}')
