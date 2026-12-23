"""Test the sandbox boundary without importing the destructive runner."""
import ast
from pathlib import Path


def test_account_guard_survives_optimized_python():
    source = Path(__file__).with_name("realworld.py").read_text()
    tree = ast.parse(source)
    guard = next(n for n in tree.body if "sandbox account only" in ast.unparse(n))
    assert isinstance(guard, ast.If)
    assert any(isinstance(node, ast.Raise) for node in ast.walk(guard))
