"""价格护栏真正生效：max_price_deviation 从配置注入执行器。

此前 LiveExecutor 有 max_price_deviation 校验代码，但实例模型无字段、getattr 恒取 0，
生产路径保护永不生效。最小修复：全局配置 QUANT_MAX_PRICE_DEVIATION（无迁移），
service 构建执行器时读取。
"""

from app.config.setting import settings
from app.modules.quant.runtime.service import resolve_max_price_deviation


def test_setting_has_default() -> None:
    """配置默认值存在且为 0（关闭，保守兼容）。"""
    assert hasattr(settings, "QUANT_MAX_PRICE_DEVIATION")
    assert float(settings.QUANT_MAX_PRICE_DEVIATION) >= 0.0


def test_resolve_prefers_instance_value() -> None:
    """实例有值时优先用实例值（未来加字段时兼容）。"""
    assert resolve_max_price_deviation(0.02) == 0.02


def test_resolve_falls_back_to_setting() -> None:
    """实例无值（None/0）时回退到全局配置。"""
    value = resolve_max_price_deviation(None)
    assert value == float(settings.QUANT_MAX_PRICE_DEVIATION)
