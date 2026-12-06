"""数据集读取路径白名单测试：与导入侧防护保持一致。

背景：resolve_dataset_csv 仅校验文件存在，DB 中 file_path 若为绝对路径
（历史数据/手工写入），图表与回测可读项目内任意 CSV。本测试锁定：
读取侧必须拒绝允许目录之外的路径。
"""

import pytest

from app.config.path_conf import PROJECT_ROOT, QUANT_DATA_DIR
from app.core.exceptions import CustomException
from app.modules.quant.data.service import resolve_dataset_csv


def test_resolve_allowed_relative_path() -> None:
    """允许目录内的相对路径可解析。"""
    allowed = QUANT_DATA_DIR / "guard_ok.csv"
    allowed.parent.mkdir(parents=True, exist_ok=True)
    allowed.write_text("date,open,high,low,close,volume\n", encoding="utf-8")
    try:
        rel = str(allowed.relative_to(PROJECT_ROOT))
        assert resolve_dataset_csv(rel) == allowed.resolve()
    finally:
        allowed.unlink(missing_ok=True)


def test_resolve_rejects_absolute_outside_data_dir() -> None:
    """允许目录外的绝对路径被拒绝（即使文件存在）。"""
    outside = PROJECT_ROOT / "backend" / "main.py"  # 存在但在数据目录外
    with pytest.raises(CustomException, match="允许目录"):
        resolve_dataset_csv(str(outside))


def test_resolve_rejects_relative_traversal() -> None:
    """相对路径穿越到数据目录外同样被拒绝。"""
    with pytest.raises(CustomException, match="允许目录"):
        resolve_dataset_csv("backend/data/../main.py")
