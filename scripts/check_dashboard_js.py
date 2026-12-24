from __future__ import annotations

import ast
import html.parser
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "libraryai" / "main.py"

class ScriptExtractor(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_script = False
        self.parts: list[str] = []
        self.current: list[str] = []
    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script":
            self.in_script = True
            self.current = []
    def handle_data(self, data):
        if self.in_script:
            self.current.append(data)
    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.in_script:
            self.parts.append("".join(self.current))
            self.in_script = False

def main() -> int:
    node = shutil.which("node")
    if not node:
        print("Node.js unavailable; dashboard JavaScript syntax check skipped.")
        return 0
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    dashboard = next(
        node.value for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "DASHBOARD" for target in node.targets)
    )
    html = ast.literal_eval(dashboard)
    parser = ScriptExtractor()
    parser.feed(html)
    if not parser.parts:
        raise SystemExit("No inline dashboard script found.")
    with tempfile.TemporaryDirectory() as folder:
        for index, source in enumerate(parser.parts):
            path = Path(folder) / f"dashboard-{index}.js"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            if result.returncode:
                print(result.stdout)
                print(result.stderr)
                raise SystemExit(f"Dashboard script {index} has a JavaScript syntax error.")
    print(f"Dashboard JavaScript syntax OK ({len(parser.parts)} script block(s)).")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
