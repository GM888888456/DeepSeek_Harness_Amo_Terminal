import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_refactor_python_modules_parse():
    paths = (
        "amo_core/capability_router.py",
        "amo_core/context.py",
        "amo_core/web_api.py",
        "amo_core/media.py",
        "amo_core/media_image/engine.py",
        "main.py",
    )
    for relative in paths:
        source = (ROOT / relative).read_text(encoding="utf-8")
        ast.parse(source, filename=relative)
