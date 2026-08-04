import base64
import hashlib
import struct
import time
import random
import string
import xml.etree.ElementTree as ET
from Crypto.Cipher import AES


class WXBizMsgCrypt:
    """
    企业微信消息加解密（AES-256-CBC）
    参考企业微信官方加解密规范实现
    """

    def __init__(self, token: str, encoding_aes_key: str, corp_id: str):
        self.token = token
        self.key = base64.b64decode(encoding_aes_key + '=')
        self.corp_id = corp_id

    # ------------------------------------------------------------------ #
    # 公开接口
    # ------------------------------------------------------------------ #

    def verify_url(self, msg_signature: str, timestamp: str, nonce: str, echostr: str) -> tuple[bool, str]:
        """
        验证企业微信回调 URL（GET 请求）
        返回 (success, echostr明文 or 错误信息)
        """
        signature = self._gen_signature(timestamp, nonce, echostr)
        if signature != msg_signature:
            return False, '签名验证失败'
        try:
            plain = self._decrypt(echostr)
            return True, plain
        except Exception as e:
            return False, f'解密失败: {e}'

    def decrypt_message(self, msg_signature: str, timestamp: str, nonce: str, xml_body: str) -> tuple[bool, str]:
        """
        解密企业微信推送的消息（POST 请求）
        返回 (success, 明文XML or 错误信息)
        """
        try:
            root = ET.fromstring(xml_body)
            encrypt = root.findtext('Encrypt', '')
        except ET.ParseError as e:
            return False, f'XML解析失败: {e}'

        signature = self._gen_signature(timestamp, nonce, encrypt)
        if signature != msg_signature:
            return False, '签名验证失败'

        try:
            plain = self._decrypt(encrypt)
            return True, plain
        except Exception as e:
            return False, f'解密失败: {e}'

    def encrypt_message(self, reply_msg: str, timestamp: str, nonce: str) -> tuple[bool, str]:
        """
        加密回复消息，返回 (success, 加密后XML or 错误信息)
        """
        try:
            encrypt = self._encrypt(reply_msg)
            signature = self._gen_signature(timestamp, nonce, encrypt)
            xml = (
                '<xml>'
                f'<Encrypt><![CDATA[{encrypt}]]></Encrypt>'
                f'<MsgSignature><![CDATA[{signature}]]></MsgSignature>'
                f'<TimeStamp>{timestamp}</TimeStamp>'
                f'<Nonce><![CDATA[{nonce}]]></Nonce>'
                '</xml>'
            )
            return True, xml
        except Exception as e:
            return False, f'加密失败: {e}'

    # ------------------------------------------------------------------ #
    # 内部方法
    # ------------------------------------------------------------------ #

    def _gen_signature(self, timestamp: str, nonce: str, encrypt: str) -> str:
        parts = sorted([self.token, timestamp, nonce, encrypt])
        return hashlib.sha1(''.join(parts).encode('utf-8')).hexdigest()

    def _decrypt(self, ciphertext: str) -> str:
        data = base64.b64decode(ciphertext)
        cipher = AES.new(self.key, AES.MODE_CBC, self.key[:16])
        plain = cipher.decrypt(data)
        # 去除 PKCS7 padding
        pad = plain[-1]
        plain = plain[:-pad]
        # 去除 16 字节随机前缀和 4 字节长度
        content = plain[20:]
        xml_len = struct.unpack('>I', plain[16:20])[0]
        xml_content = content[:xml_len]
        from_corp_id = content[xml_len:].decode('utf-8')
        if from_corp_id != self.corp_id:
            raise ValueError(f'CorpId 不匹配: {from_corp_id}')
        return xml_content.decode('utf-8')

    def _encrypt(self, text: str) -> str:
        random_str = ''.join(random.choices(string.ascii_letters + string.digits, k=16))
        text_bytes = text.encode('utf-8')
        msg_len = struct.pack('>I', len(text_bytes))
        corp_id_bytes = self.corp_id.encode('utf-8')
        content = random_str.encode('utf-8') + msg_len + text_bytes + corp_id_bytes
        # PKCS7 padding
        block_size = 32
        pad = block_size - len(content) % block_size
        content += bytes([pad] * pad)
        cipher = AES.new(self.key, AES.MODE_CBC, self.key[:16])
        return base64.b64encode(cipher.encrypt(content)).decode('utf-8')
