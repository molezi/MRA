"""Agent modules must only import names that exist in sibling agent modules.

A missing name (for example importing a function that was renamed) makes the
Agent child process exit on startup, which disables every custom recognition
and action. This check runs without MaaFramework installed.
"""
import ast
from pathlib import Path
import unittest


AGENT = Path(__file__).resolve().parents[1] / "agent"


def top_level_names(path):
    names = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for item in ast.walk(target):
                    if isinstance(item, ast.Name):
                        names.add(item.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, ast.Try):
            for child in ast.walk(node):
                if isinstance(child, (ast.FunctionDef, ast.ClassDef)):
                    names.add(child.name)
                elif isinstance(child, ast.Assign):
                    for target in child.targets:
                        if isinstance(target, ast.Name):
                            names.add(target.id)
                elif isinstance(child, (ast.Import, ast.ImportFrom)):
                    for alias in child.names:
                        names.add((alias.asname or alias.name).split(".")[0])
    return names


class AgentEntryTests(unittest.TestCase):
    def test_sibling_imports_resolve(self):
        modules = {path.stem: path for path in AGENT.glob("*.py")}
        for path in modules.values():
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and node.module in modules:
                    defined = top_level_names(modules[node.module])
                    for alias in node.names:
                        self.assertIn(alias.name, defined, f"{path.name}: from {node.module} import {alias.name}")


if __name__ == "__main__":
    unittest.main()
