"""Credential-free integration checks against the installed Hermes host."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

HOST_TEST = r"""
import json
from pathlib import Path
from types import SimpleNamespace

from agent.subagent_lifecycle import bind_subagent_parent
from hermes_cli.lifecycle import invoke_hook
from hermes_cli.plugin_command_dispatch import invoke_plugin_command
from hermes_cli.plugins import discover_plugins, get_plugin_command_handler
from model_tools import handle_function_call
from tui_gateway import server


discover_plugins()
command = get_plugin_command_handler("ask")
assert command is not None, "plugin discovery did not register /ask"

# The Desktop/TUI path owns the binding: the UI ID is not the model's session ID.
sid = "stored-session-a"
route = "agent:tui:test-a"
server._sessions["ui-a"] = {
    "session_key": route,
    "agent": SimpleNamespace(session_id=sid),
    "cwd": str(Path.cwd()),
}
response = server._methods["command.dispatch"](
    "test-rpc", {"name": "ask", "arg": "on", "session_id": "ui-a"}
)
assert response["result"]["type"] == "plugin", response
assert "Ask mode is on" in response["result"]["output"], response

owner = SimpleNamespace(session_id=sid, api_mode="chat_completions")
with bind_subagent_parent(owner):
    decision = invoke_hook("pre_llm_call", session_id=sid, turn_id="test-turn")
assert any(isinstance(item, dict) and "path:line" in item.get("context", "") for item in decision), decision
for mode in ("codex_app_server", "unknown"):
    owner.api_mode = mode
    with bind_subagent_parent(owner):
        decision = invoke_hook("pre_llm_call", session_id=sid, turn_id="blocked-turn-" + mode)
    assert any(isinstance(item, dict) and item.get("action") == "block" for item in decision), decision
owner.api_mode = "codex_responses"
owner._voice_turn_pending = True
with bind_subagent_parent(owner):
    decision = invoke_hook("pre_llm_call", session_id=sid, turn_id="voice-turn")
assert any(isinstance(item, dict) and item.get("action") == "block" for item in decision), decision

source = Path("sample.txt").resolve()
source.write_text("ask-integration-marker\n", encoding="utf-8")
target = Path("no-write.txt").resolve()

def call(name, args, turn="test-turn", session=sid):
    return json.loads(handle_function_call(name, args, task_id="ask-mode-test", session_id=session, turn_id=turn))

read = call("read_file", {"path": str(source)})
assert "ask-integration-marker" in read.get("content", ""), read
search = call("search_files", {"pattern": "ask-integration-marker", "path": str(source.parent)})
assert "sample.txt" in json.dumps(search) and "error" not in search, search
blocked = call("write_file", {"path": str(target), "content": "no"})
assert "Ask mode blocked" in blocked.get("error", ""), blocked
assert not target.exists(), "the write handler ran while Ask was active"

from hermes_cli.plugins import get_pre_tool_call_directive
for name in ("web_search", "web_extract"):
    directive, _ = get_pre_tool_call_directive(name, {}, session_id=sid, turn_id="test-turn")
    assert directive is None, (name, directive)

# Verify that /ask off cannot relax a turn that started under Ask.
assert "Ask mode is off" in invoke_plugin_command(command, "off", session_id=sid, session_key=route)
blocked = call("write_file", {"path": str(target), "content": "no"})
assert "Ask mode blocked" in blocked.get("error", ""), blocked
assert not target.exists()
invoke_hook("post_llm_call", session_id=sid, turn_id="test-turn")
allowed = call("write_file", {"path": str(target), "content": "regular turn"}, turn="after-off")
assert target.read_text(encoding="utf-8") == "regular turn", allowed

assert "Ask mode is on" in invoke_plugin_command(command, "on", session_id=sid, session_key=route)
other = invoke_plugin_command(command, "status", session_id="stored-session-b", session_key="other-route")
assert "Ask mode is off" in other, other
invoke_hook("on_session_reset", old_session_id=sid, new_session_id="new-sid")
assert "Ask mode is off" in invoke_plugin_command(command, "status", session_id=sid, session_key=route)
assert "Ask mode is off" in invoke_plugin_command(command, "status", session_id="new-sid", session_key=route)

# Check the real persistence lineage used by both commands and turns. A compression
# segment inherits Ask; a separately branched session does not.
from hermes_state import SessionDB
from persistence.conversation.sessions import SessionLineageKind
with SessionDB() as db:
    db.create_session(sid, "cli")
    db.end_session(sid, "compression")
    db.create_session("continued-sid", "cli", parent_session_id=sid)
    db.create_session("branch-sid", "cli", parent_session_id=sid, lineage_kind=SessionLineageKind.BRANCH)
assert "Ask mode is on" in invoke_plugin_command(command, "on", session_id=sid, session_key=route)
assert "Ask mode is on" in invoke_plugin_command(command, "status", session_id="continued-sid", session_key=route)
assert "Ask mode is off" in invoke_plugin_command(command, "status", session_id="branch-sid", session_key=route)
assert "Ask mode blocked" in call("write_file", {}, session="continued-sid", turn="continued")["error"]

# Also exercise the shared gateway authority, the normal Desktop/Ink RPC server.
# No credentials, HTTP server, external adapter or model request is involved.
import asyncio
import os
from gateway.run import GatewayRunner
from gateway.session_authority import initialize_session_authority
from gateway.session_controls import AuthorityConnection

async def gateway_probe():
    runner = GatewayRunner()
    authority = await initialize_session_authority(runner, profile_id=os.environ["HERMES_HOME"], instance_id="ask-test")
    client = AuthorityConnection(authority, object(), {"user_id": "owner", "provider": "fixture"}, operator=True)
    try:
        async def rpc(method, **params):
            return await client.dispatch({"id": method, "method": method, "params": params})

        created = await rpc("session.create", request_id="ask-gui", source="gui", toolsets=[], cwd=str(Path.cwd()))
        gui = created["result"]["session_id"]
        turned_on = await rpc("slash.exec", session_id=gui, command="ask Where does config load?")
        assert "send your question as the next message" in turned_on["result"]["output"], turned_on
        status = await rpc("slash.exec", session_id=gui, command="ask status")
        assert "Ask mode is on" in status["result"]["output"], status
        physical = await runner.async_session_store.lookup_by_session_key(authority.sessions[gui].route)
        directive, _ = get_pre_tool_call_directive("write_file", {}, session_id=physical.session_id)
        assert directive == "block"

        for shortcut, expected in (("w", "off"), ("a", "on"), ("wm", "off"), ("am", "on")):
            reply = await rpc("slash.exec", session_id=gui, command=shortcut)
            assert f"Ask mode is {expected}" in reply["result"]["output"], reply
            directive, _ = get_pre_tool_call_directive("write_file", {}, session_id=physical.session_id)
            assert directive == ("block" if expected == "on" else None), reply
    finally:
        await client.close()

asyncio.run(gateway_probe())
"""


def test_installed_hermes_command_and_tool_dispatch(tmp_path):
    source = os.getenv("HERMES_TEST_SOURCE")
    python = os.getenv("HERMES_TEST_PYTHON")
    if not source or not python:
        pytest.skip(
            "set HERMES_TEST_SOURCE and HERMES_TEST_PYTHON to exercise the Hermes host"
        )

    home = tmp_path / "hermes"
    installed = home / "plugins" / "ask-mode"
    installed.parent.mkdir(parents=True)
    shutil.copytree(
        ROOT, installed, ignore=shutil.ignore_patterns(".*", "__pycache__", "tests")
    )
    (home / "config.yaml").write_text(
        json.dumps(
            {
                "plugins": {"enabled": ["ask-mode"], "isolation": "in_process"},
                "terminal": {"backend": "local"},
            }
        ),
        encoding="utf-8",
    )
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    env = {
        "HOME": str(tmp_path),
        "HERMES_HOME": str(home),
        "HERMES_DISABLE_LAZY_INSTALLS": "1",
        "PATH": os.defpath + ":" + os.environ.get("PATH", ""),
        "PYTHONPATH": os.path.abspath(source),
        "TMPDIR": str(tmp_path),
    }
    probe = tmp_path / "probe.py"
    probe.write_text(HOST_TEST, encoding="utf-8")
    result = subprocess.run(
        [python, str(probe)],
        env=env,
        cwd=workdir,
        text=True,
        capture_output=True,
        timeout=45,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
