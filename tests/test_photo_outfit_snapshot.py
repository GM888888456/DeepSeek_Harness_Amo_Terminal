import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _tree(path):
    return ast.parse((ROOT / path).read_text(encoding="utf-8"))


def _function(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{name} not found")


def test_photo_engine_uses_captured_outfit_instead_of_rereading_schedule():
    tree = _tree("amo_core/media_image/engine.py")
    final_prompt = _function(tree, "_final_prompt")
    source = ast.unparse(final_prompt)
    assert "snapshot_locked else" in source
    assert "outfit or ''" in source
    assert 'self._scheduled_outfit()' in source

    draw_for = _function(tree, "draw_for")
    prompt_call = next(
        node for node in ast.walk(draw_for)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "_final_prompt"
    )
    assert any(
        keyword.arg == "outfit" and isinstance(keyword.value, ast.Name)
        and keyword.value.id == "outfit"
        for keyword in prompt_call.keywords
    )
    assert any(
        keyword.arg == "snapshot_locked"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True
        for keyword in prompt_call.keywords
    )


def test_locked_photo_snapshot_does_not_fall_back_to_live_scene_state():
    tree = _tree("amo_core/media_image/engine.py")
    final_prompt = _function(tree, "_final_prompt")
    source = ast.unparse(final_prompt)
    assert "if snapshot_locked:" in source
    assert "place = explicit" in source
    assert "zone_key = str(zone or" in source
    assert ".strip()" in source
    assert "if snapshot_locked" in source
    assert "activity or" in source and "snapshot_locked" in source


def test_terminal_photo_paths_pass_the_same_scene_outfit_snapshot():
    tree = _tree("amo_core/media.py")
    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "draw_for"
    ]
    assert len(calls) >= 2
    for call in calls:
        outfit = next((kw for kw in call.keywords if kw.arg == "outfit"), None)
        assert outfit is not None

def test_locked_photo_does_not_randomly_fill_missing_outfit():
    tree = _tree("amo_core/media_image/engine.py")
    final_prompt = _function(tree, "_final_prompt")
    source = ast.unparse(final_prompt)
    assert "look = scheduled if snapshot_locked else" in source
    assert "self._daily_look()" in source


def test_explicit_photo_scene_cannot_be_overridden_by_prompt_keyword_guess():
    tree = _tree("amo_core/media_image/engine.py")
    final_prompt = _function(tree, "_final_prompt")
    guards = [
        node.test for node in ast.walk(final_prompt)
        if isinstance(node, ast.If)
        and any(
            isinstance(child, ast.Name) and child.id == "prompt_scene"
            for child in ast.walk(node.test)
        )
    ]
    assert guards
    assert any(
        isinstance(child, ast.UnaryOp)
        and isinstance(child.op, ast.Not)
        and isinstance(child.operand, ast.Name)
        and child.operand.id == "snapshot_locked"
        for guard in guards for child in ast.walk(guard)
    )
    assert any(
        isinstance(child, ast.UnaryOp)
        and isinstance(child.op, ast.Not)
        and isinstance(child.operand, ast.Name)
        and child.operand.id == "scene"
        for guard in guards for child in ast.walk(guard)
    )



def test_outfit_is_not_duplicated_inside_natural_language_photo_prompt():
    tree = _tree("amo_core/media.py")
    method = _function(tree, "_image_share_prompt")
    source = ast.unparse(method)
    assert ".replace('{outfit}', '')" in source
    assert "current['outfit'] = outfit" in source


def test_manual_photo_path_completes_outfit_before_sending_snapshot():
    tree = _tree("amo_core/media.py")
    method = _function(tree, "_image_bytes")
    source = ast.unparse(method)
    assert "outfit = self._complete_outfit" in source
    assert "scene['outfit'] = outfit" in source


def test_locked_photo_snapshot_does_not_overwrite_global_scene_state():
    tree = _tree("amo_core/media_image/engine.py")
    final_prompt = _function(tree, "_final_prompt")
    source = ast.unparse(final_prompt)
    assert "match_scene(place, zone=zone_key) if snapshot_locked" in source
    assert "self._remember_scene(place, strict=bool(explicit), zone=zone_key)" in source


def test_photo_archive_receives_the_same_outfit_snapshot_used_for_generation():
    tree = _tree("amo_core/media_image/engine.py")
    draw_for = _function(tree, "draw_for")
    archive_call = next(
        node for node in ast.walk(draw_for)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "_archive_self_photo"
    )
    assert any(
        keyword.arg == "outfit_snapshot"
        and isinstance(keyword.value, ast.Name)
        and keyword.value.id == "outfit"
        for keyword in archive_call.keywords
    )


def test_panel_photo_captures_and_passes_outfit_to_async_draw():
    tree = _tree("amo_core/media_image/engine.py")
    photo_scene = _function(tree, "_photo_scene")
    scene_source = ast.unparse(photo_scene)
    assert "self._complete_outfit" in scene_source

    photo_self = _function(tree, "photo_self")
    draw_call = next(
        node for node in ast.walk(photo_self)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "draw_for"
    )
    outfit_arg = next(kw.value for kw in draw_call.keywords if kw.arg == "outfit")
    assert isinstance(outfit_arg, ast.Name)
    assert outfit_arg.id == "photo_outfit"

    snapshot = next(
        node for node in ast.walk(photo_self)
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "photo_outfit"
                for target in node.targets)
    )
    assert isinstance(snapshot.value, ast.IfExp)
    assert isinstance(snapshot.value.body, ast.Subscript)
    assert isinstance(snapshot.value.body.value, ast.Name)
    assert snapshot.value.body.value.id == "scene"
