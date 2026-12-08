import asyncio
import json
import os
import subprocess
import sys

import pytest
from mcp import Client, StdioServerParameters


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "repolens", *map(str, args)],
        text=True,
        capture_output=True,
        timeout=25,
    )


def test_cli_index_inspect_search_and_errors(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text('def greet():\n    return "hello"\n')
    db = tmp_path / "db.sqlite3"
    indexed = run_cli("--root", root, "--db", db, "index")
    assert indexed.returncode == 0, indexed.stderr
    assert json.loads(indexed.stdout)["symbols"] == 1
    inspected = run_cli("--root", root, "--db", db, "inspect")
    assert json.loads(inspected.stdout)["symbols"][0]["symbol"] == "greet"
    found = run_cli("--root", root, "--db", db, "search", "greet")
    assert json.loads(found.stdout)["results"][0]["path"] == "app.py"
    bad = run_cli("--root", root, "--db", db, "read", "../oops.py")
    assert bad.returncode == 2
    assert "Traceback" not in bad.stderr


def test_invalid_root_creates_no_default_database(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(target, target_is_directory=True)
    result = run_cli("--root", alias, "index")
    assert result.returncode == 2
    assert not (target / ".repolens").exists()


def test_home_parent_alias_creates_no_default_database(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "child").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    result = run_cli("--root", home / "child" / "..", "index")
    assert result.returncode == 2
    assert not (home / ".repolens").exists()


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_real_stdio_client_negotiates_lists_and_calls_tools(tmp_path, mode):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text(
        'def greet():\n    return "hello"\n\ndef caller():\n    return greet()\n'
    )
    (root / ".env").write_text("DUMMY=synthetic-not-secret")
    (root / "link.py").symlink_to(tmp_path / "outside.py")
    (root / "huge.py").write_text("x" * 131073)

    async def exercise():
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "repolens",
                "--root",
                str(root),
                "--db",
                str(tmp_path / "db.sqlite3"),
                "serve",
            ],
            env={"PYTHONPATH": os.environ["PYTHONPATH"], "PYTHONDONTWRITEBYTECODE": "1"},
        )
        async with Client(params, read_timeout_seconds=15, mode=mode) as client:
            assert client.protocol_version
            assert client.server_info.name == "RepoLens"
            listed = await client.list_tools()
            tools = {t.name: t for t in listed.tools}
            assert set(tools) == {"search_code", "read_file", "find_references"}
            assert tools["search_code"].input_schema["properties"]["limit"]["maximum"] == 20
            assert tools["read_file"].input_schema["properties"]["path"]["maxLength"] == 1024
            assert tools["find_references"].input_schema["properties"]["symbol"]["pattern"]
            for tool in tools.values():
                assert tool.annotations.read_only_hint
                assert not tool.annotations.open_world_hint
                assert tool.output_schema
            found = await client.call_tool("search_code", {"query": "greet", "limit": 5})
            assert not found.is_error
            assert found.structured_content["results"][0]["symbol"] == "greet"
            read = await client.call_tool(
                "read_file", {"path": "app.py", "start_line": 4, "end_line": 5}
            )
            assert read.structured_content["text"] == "def caller():\n    return greet()\n"
            refs = await client.call_tool("find_references", {"symbol": "greet"})
            assert refs.structured_content["results"][0]["line"] == 5
            for tool, arguments in [
                ("search_code", {"query": "greet", "limit": 0}),
                ("search_code", {"query": "greet", "limit": "5"}),
                ("search_code", {"query": "x" * 257}),
                ("find_references", {"symbol": "a.b"}),
                ("read_file", {"path": "../outside.py"}),
                ("read_file", {"path": "/etc/passwd"}),
                ("read_file", {"path": ".env"}),
                ("read_file", {"path": "link.py"}),
                ("read_file", {"path": "huge.py"}),
                ("read_file", {"path": "app.py", "start_line": 0}),
                ("read_file", {"path": "app.py", "end_line": 250}),
            ]:
                rejected = await client.call_tool(tool, arguments)
                assert rejected.is_error, (tool, arguments)
            (root / "app.py").unlink()
            stale = await client.call_tool("search_code", {"query": "greet"})
            assert stale.structured_content["results"] == []

    asyncio.run(exercise())
