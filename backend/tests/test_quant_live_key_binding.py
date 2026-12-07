"""实例创建/更新可从密钥表选密钥（双表打通，无迁移）。

设计：schema 新增 key_id（请求参数，不落库），解析后把密钥表行的密文
原样复制到实例 api_key/api_secret 字段，_build_executor 解密路径不变。
本测试锁定纯解析助手 resolve_instance_credentials 的契约。
"""

import pytest

from app.core.exceptions import CustomException
from app.modules.quant.runtime.service import resolve_instance_credentials


class FakeKey:
    """密钥表行桩（密文）。"""

    def __init__(self, api_key="ENC_KEY", api_secret="ENC_SECRET", env="live"):
        self.api_key = api_key
        self.api_secret = api_secret
        self.env = env


def test_plaintext_credentials_unchanged() -> None:
    """未传 key_id 时用表单明文（加密由调用方负责）。"""
    out = resolve_instance_credentials(key_id=None, api_key="plain_k", api_secret="plain_s", lookup=None, mode="live")
    assert out == {"api_key": "plain_k", "api_secret": "plain_s"}


def test_key_id_copies_ciphertext() -> None:
    """传 key_id 时复制密钥表密文，不二次加密。"""
    def lookup(kid, mode):
        assert kid == 7
        return FakeKey()

    out = resolve_instance_credentials(key_id=7, api_key=None, api_secret=None, lookup=lookup, mode="live")
    assert out == {"api_key": "ENC_KEY", "api_secret": "ENC_SECRET"}


def test_key_id_and_plaintext_mutually_exclusive() -> None:
    """key_id 与明文同时传按业务异常拒绝。"""
    with pytest.raises(CustomException, match="二选一"):
        resolve_instance_credentials(
            key_id=7, api_key="plain", api_secret=None,
            lookup=lambda *_: FakeKey(), mode="live",
        )


def test_incomplete_key_rejected() -> None:
    """密钥表行缺 Key/Secret 时拒绝。"""
    with pytest.raises(CustomException, match="完整"):
        resolve_instance_credentials(
            key_id=7, api_key=None, api_secret=None,
            lookup=lambda *_: FakeKey(api_key=None), mode="live",
        )
