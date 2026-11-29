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



def test_wardrobe_state_is_injected_only_when_changed_or_requested():
    tree = _tree("amo_core/context.py")
    node = _method(tree, "_outfit_change_line")
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {}
    exec(compile(module, "<outfit-change-line>", "exec"), namespace)
    helper = namespace["_outfit_change_line"]

    class FakeDB:
        def __init__(self):
            self.values = {}

        def kv_get(self, key, default=None):
            return self.values.get(key, default)

        def kv_set(self, key, value):
            self.values[key] = value

    class Host:
        def __init__(self):
            self.db = FakeDB()

    host = Host()
    # 第一次只建立基线，不把衣服塞进普通聊天。
    assert helper(host, "u1", "藏青JK", allowed=True) == ""
    # 未变化时保持静默。
    assert helper(host, "u1", "藏青JK", allowed=True) == ""
    # 换装后只注入一次。
    changed = helper(host, "u1", "白色连衣裙", allowed=True)
    assert "穿搭更新" in changed and "白色连衣裙" in changed
    assert helper(host, "u1", "白色连衣裙", allowed=True) == ""
    # 用户明确问穿搭时，即使没有变化也给当前事实。
    requested = helper(host, "u1", "白色连衣裙", allowed=True, force=True)
    assert "当前穿搭" in requested and "白色连衣裙" in requested
