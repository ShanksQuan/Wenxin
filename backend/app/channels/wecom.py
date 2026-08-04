import os
import time
import requests

# access_token 内存缓存：{'token': str, 'expires_at': float}
_token_cache: dict = {}


def get_access_token() -> str:
    """
    获取企业微信 access_token，自动缓存 1.5 小时。
    """
    now = time.time()
    if _token_cache.get('token') and now < _token_cache.get('expires_at', 0):
        return _token_cache['token']

    corpid = os.getenv('WECOM_CORPID')
    corpsecret = os.getenv('WECOM_CORPSECRET')
    url = 'https://qyapi.weixin.qq.com/cgi-bin/gettoken'
    resp = requests.get(url, params={'corpid': corpid, 'corpsecret': corpsecret}, timeout=10)
    data = resp.json()

    if data.get('errcode', 0) != 0:
        raise RuntimeError(f"获取 access_token 失败: {data}")

    _token_cache['token'] = data['access_token']
    _token_cache['expires_at'] = now + 5400  # 缓存 1.5 小时
    return _token_cache['token']


def send_wecom_message(to_user: str, content: str) -> bool:
    """
    通过企业微信应用向指定成员发送文本消息。
    to_user: 企业微信成员账号（userid）
    content: 消息文本内容
    返回是否发送成功
    """
    try:
        token = get_access_token()
        agent_id = int(os.getenv('WECOM_AGENT_ID', '0'))
        url = f'https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={token}'
        payload = {
            'touser': to_user,
            'msgtype': 'text',
            'agentid': agent_id,
            'text': {'content': content},
            'safe': 0
        }
        resp = requests.post(url, json=payload, timeout=10)
        data = resp.json()
        if data.get('errcode', 0) != 0:
            print(f"企业微信发消息失败: {data}")
            return False
        return True
    except Exception as e:
        print(f"企业微信发消息异常: {e}")
        return False
