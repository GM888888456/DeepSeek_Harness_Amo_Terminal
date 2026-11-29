import ast
import copy
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]


def _tree():
    return ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))


def _function(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{name} not found")


def _sticker_detector():
    node = copy.deepcopy(_function(_tree(), "_is_sticker_message"))
    node.decorator_list = []
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {}
    exec(compile(ast.fix_missing_locations(module), "<sticker-detector>", "exec"), namespace)
    return namespace["_is_sticker_message"]


def test_explicit_sticker_markers_are_detected():
    detect = _sticker_detector()
    for marker in ("[CQ:face,id=123]", "[CQ:mface,url=x]", "[表情包]", "[动画表情]", "[emoji]"):
        event = SimpleNamespace(message_str=marker, message_obj=None)
        assert detect(event), marker


def test_sticker_segment_types_are_detected():
    detect = _sticker_detector()
    for kind in ("face", "mface", "sticker", "emoji", "marketface"):
        seg = SimpleNamespace(type=kind, data={})
        event = SimpleNamespace(message_str="", message_obj=SimpleNamespace(message=[seg]))
        assert detect(event), kind


def test_regular_photo_is_not_misclassified_as_sticker():
    detect = _sticker_detector()
    event = SimpleNamespace(message_str="[图片]", message_obj=SimpleNamespace(
        message=[SimpleNamespace(type="image", data={})]
    ))
    assert not detect(event)


def test_caption_pipeline_strips_sticker_images_before_any_vision_call():
    method = _function(_tree(), "_caption_images")
    source = ast.unparse(method)
    assert "self._is_sticker_message(event)" in source
    assert "req.image_urls = []" in source
    assert source.index("self._is_sticker_message(event)") < source.index("provider.text_chat")


def test_pure_sticker_is_skipped_but_text_plus_sticker_can_continue():
    method = _function(_tree(), "on_message")
    source = ast.unparse(method)
    assert "self._is_sticker_message(event)" in source
    assert "if not _no_text:" in source
    assert "纯表情包，跳过模型与视觉读取" in source
