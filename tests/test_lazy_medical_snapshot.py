import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _tree(path):
    return ast.parse((ROOT / path).read_text(encoding="utf-8"))


def _method(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{name} not found")


def test_endocrine_snapshot_is_optional():
    tree = _tree("amo_core/human_state.py")
    snapshot = _method(tree, "snapshot")
    assert any(
        arg.arg == "include_physiology"
        for arg in snapshot.args.args
    )
    source = ast.unparse(snapshot)
    assert "self.physiology_info() if include_physiology else {}" in source


def test_chat_context_gates_full_medical_snapshot_by_intent_or_existing_illness():
    tree = _tree("amo_core/context.py")
    method = _method(tree, "_dynamic_context")
    assert any(
        isinstance(node, ast.Name) and node.id == "known_sick"
        for node in ast.walk(method)
    )
    assert any(
        isinstance(node, ast.Attribute) and node.attr == "health_info"
        for node in ast.walk(method)
    )
    call = next(
        node for node in ast.walk(method)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "snapshot"
    )
    keyword = next(kw for kw in call.keywords if kw.arg == "include_physiology")
    assert isinstance(keyword.value, ast.BoolOp)
    assert any(
        isinstance(node, ast.Name) and node.id == "known_sick"
        for node in ast.walk(keyword.value)
    )
    assert any(
        isinstance(node, ast.Compare)
        and any(isinstance(op, ast.In) for op in node.ops)
        and any(isinstance(item, ast.Name) and item.id == "capabilities" for item in node.comparators)
        for node in ast.walk(keyword.value)
    )


def test_period_status_uses_short_cache():
    tree = _tree("amo_core/human_state.py")
    source = ast.unparse(_method(tree, "period_info"))
    assert "self._period_cache_at" in source
    assert "now - float(self._period_cache_at or 0) < 600" in source
