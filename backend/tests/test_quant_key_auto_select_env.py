"""自动选密钥的 env 严格匹配测试（G12）。

背景：显式 key_id 路径已校验 env（U4），但自动选择路径在无匹配时回退到任意
启用密钥（`matched or usable`），会把实盘密钥发往 demo-api（或反之），造成
密钥跨环境暴露。修复：无匹配时明确报错。
"""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import CustomException
from app.modules.quant_account.model import QuantExchangeKeyModel
from app.modules.quant_account.service import _pick_key


@pytest.mark.asyncio
async def test_auto_select_rejects_mismatched_env() -> None:
    """只有实盘密钥却请求 paper 快照时，必须报错而非回退到实盘密钥。"""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(QuantExchangeKeyModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        db.add(QuantExchangeKeyModel(
            name="live-key", broker="binance", market="web3",
            api_key="k", api_secret="s", env="live", status=1,
        ))
        await db.commit()
        with pytest.raises(CustomException, match="env|环境|paper"):
            await _pick_key(db, "web3", "paper", None)


@pytest.mark.asyncio
async def test_auto_select_matches_correct_env() -> None:
    """存在匹配 env 的密钥时正常返回。"""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(QuantExchangeKeyModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        db.add(QuantExchangeKeyModel(
            name="paper-key", broker="binance", market="web3",
            api_key="k", api_secret="s", env="paper", status=1,
        ))
        await db.commit()
        key = await _pick_key(db, "web3", "paper", None)
        assert key.env == "paper"
