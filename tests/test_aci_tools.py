from __future__ import annotations

import json
from pathlib import Path
from bagel.aci.navigation import ViewFileTool, SearchDirTool, SearchFileTool, FindFileTool
from bagel.aci.editing import StrReplaceTool, InsertTool
from bagel.aci.repo_analysis import RepoMapTool, GetDepsTool
from bagel.aci.execution import RunCommandTool


def test_navigation_tools(tmp_path):
    # Setup files
    file_a = tmp_path / "file_a.py"
    file_a.write_text("line 1\nline 2\nline 3\nline 4\nline 5\n", encoding="utf-8")
    
    file_b = tmp_path / "subdir" / "file_b.py"
    file_b.parent.mkdir(parents=True, exist_ok=True)
    file_b.write_text("another line\nmagic token here\n", encoding="utf-8")

    # 1. ViewFileTool
    view_tool = ViewFileTool()
    res = view_tool.run(tmp_path, {"path": "file_a.py", "start_line": 2, "end_line": 4})
    assert res.success is True
    assert "2: line 2" in res.output
    assert "3: line 3" in res.output
    assert "4: line 4" in res.output
    assert "more lines" in res.output

    # 2. SearchDirTool
    search_dir_tool = SearchDirTool()
    res = search_dir_tool.run(tmp_path, {"pattern": "magic"})
    assert res.success is True
    assert "file_b.py" in res.output
    assert "1 matches" in res.output

    # 3. SearchFileTool
    search_file_tool = SearchFileTool()
    res = search_file_tool.run(tmp_path, {"path": "subdir/file_b.py", "pattern": "magic"})
    assert res.success is True
    assert "2: magic token here" in res.output

    # 4. FindFileTool
    find_tool = FindFileTool()
    res = find_tool.run(tmp_path, {"pattern": "*_b.py"})
    assert res.success is True
    assert "subdir/file_b.py" in res.output


def test_editing_tools(tmp_path):
    target = tmp_path / "target.py"
    # Write syntactically valid code
    target.write_text("def run():\n    print('hello')\n", encoding="utf-8")

    # 1. StrReplaceTool unique match
    replace_tool = StrReplaceTool()
    res = replace_tool.run(tmp_path, {"path": "target.py", "old_str": "hello", "new_str": "world"})
    assert res.success is True
    assert "world" in target.read_text(encoding="utf-8")
    assert "hello" not in target.read_text(encoding="utf-8")

    # 2. StrReplaceTool uniqueness failure
    # duplicate content to trigger occurrences count > 1
    target.write_text("def run():\n    print('dup')\n    print('dup')\n", encoding="utf-8")
    res = replace_tool.run(tmp_path, {"path": "target.py", "old_str": "dup", "new_str": "unique"})
    assert res.success is False
    assert "occurrences matched" in res.error or "matched" in res.error

    # 3. StrReplaceTool syntax validation check (compile check)
    target.write_text("def run():\n    print('dup')\n", encoding="utf-8")
    res = replace_tool.run(tmp_path, {"path": "target.py", "old_str": "print('dup')", "new_str": "print(invalid syntax (("})
    assert res.success is False
    assert "Reverted edit due to compilation/syntax error" in res.error
    # Original must be restored
    assert "dup" in target.read_text(encoding="utf-8")

    # 4. InsertTool
    insert_tool = InsertTool()
    target.write_text("def run():\n    print('a')\n", encoding="utf-8")
    res = insert_tool.run(tmp_path, {"path": "target.py", "after_line": 2, "new_str": "    print('b')"})
    assert res.success is True
    content = target.read_text(encoding="utf-8")
    assert "print('b')" in content
    # Invalid insert
    res = insert_tool.run(tmp_path, {"path": "target.py", "after_line": 2, "new_str": "    print('c') (("})
    assert res.success is False
    assert "Reverted edit" in res.error



def test_repo_analysis_tools(tmp_path):
    target = tmp_path / "module.py"
    target.write_text("class MyParser:\n    def parse(self, data):\n        pass\n\n    async def process(self, context):\n        pass\n", encoding="utf-8")

    # 1. RepoMapTool AST signatures
    map_tool = RepoMapTool()
    res = map_tool.run(tmp_path, {})
    assert res.success is True
    assert "class MyParser:" in res.output
    assert "def parse(self, data):" in res.output
    assert "async def process(self, context):" in res.output

    # 2. GetDepsTool
    target_b = tmp_path / "main.py"
    target_b.write_text("import module\nfrom module import MyParser\n", encoding="utf-8")
    
    deps_tool = GetDepsTool()
    res = deps_tool.run(tmp_path, {"path": "module.py"})
    assert res.success is True
    assert "main.py" in res.output


def test_run_command_tool(tmp_path):
    cmd_tool = RunCommandTool()
    res = cmd_tool.run(tmp_path, {"command": "echo 'hello world'"})
    assert res.success is True
    assert "hello world" in res.output
