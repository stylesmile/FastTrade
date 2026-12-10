"""验证测试临时 SQLite 库生成在 backend/.tem 目录下，避免污染 backend 根目录。

背景: conftest 此前用 NamedTemporaryFile(suffix='.db', delete=False) 且未指定 dir，
      临时库直接落在当前工作目录 backend/ 并长期堆积（backend/tmp*.db）。
"""

import ast
from pathlib import Path

CONFTEST = Path(__file__).parent / "conftest.py"


def _find_named_temp_db_dir(path: Path) -> tuple[ast.Module, ast.AST | None]:
    """静态解析 conftest，定位 suffix='.db' 的 NamedTemporaryFile 调用及其 dir 实参。"""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else (func.id if isinstance(func, ast.Name) else "")
        if name != "NamedTemporaryFile":
            continue
        suffix = next((k.value for k in node.keywords if k.arg == "suffix"), None)
        is_db = isinstance(suffix, ast.Constant) and suffix.value == ".db"
        if is_db:
            dir_node = next((k.value for k in node.keywords if k.arg == "dir"), None)
            return tree, dir_node
    return tree, None


def _resolve_dir_expr(tree: ast.Module, dir_node: ast.AST | None) -> str:
    """解析 dir 实参源码：直接字符串、变量名（追到赋值表达式）或 str(...) 包装。"""
    if dir_node is None:
        return ""
    if isinstance(dir_node, ast.Call) and isinstance(dir_node.func, ast.Name) and dir_node.func.id == "str":
        dir_node = dir_node.args[0]
    if isinstance(dir_node, ast.Name):
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == dir_node.id:
                        return ast.unparse(node.value)
    return ast.unparse(dir_node)


def test_temp_db_created_under_tem_dir() -> None:
    """conftest 创建 .db 临时库时必须把 dir 指向 backend/.tem。"""
    tree, dir_node = _find_named_temp_db_dir(CONFTEST)
    assert tree is not None, "未能解析 conftest"

    assert dir_node is not None, "NamedTemporaryFile(.db) 未指定 dir，临时库会落在 backend 根目录"
    resolved = _resolve_dir_expr(tree, dir_node)
    assert resolved, "无法解析 dir 实参"
    assert ".tem" in resolved, f"dir 应指向 backend/.tem，实际表达式: {resolved!r}"


def test_tem_dir_is_created_by_conftest() -> None:
    """conftest 必须在创建临时库前创建 .tem 目录（mkdir）。"""
    tree = ast.parse(CONFTEST.read_text(encoding="utf-8"), filename=str(CONFTEST))
    has_mkdir_tem = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        # 匹配 _TEM_DIR.mkdir(...) 或 Path(...)/'.tem' 上的 .mkdir(...) 调用
        if isinstance(func, ast.Attribute) and func.attr == "mkdir":
            resolved = _resolve_dir_expr(tree, func.value)
            if ".tem" in resolved:
                has_mkdir_tem = True
    assert has_mkdir_tem, "conftest 未创建 .tem 目录，NamedTemporaryFile(dir=...) 会失败"


def test_temp_db_cleanup_registered() -> None:
    """conftest 必须注册 atexit 清理，避免临时库长期堆积。"""
    tree = ast.parse(CONFTEST.read_text(encoding="utf-8"), filename=str(CONFTEST))
    has_atexit = any(
        isinstance(node, ast.Attribute) and node.attr == "register"
        and isinstance(node.value, ast.Name) and node.value.id == "atexit"
        for node in ast.walk(tree)
    )
    assert has_atexit, "conftest 未注册 atexit 清理临时库"
