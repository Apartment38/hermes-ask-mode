"""Credential-free integration checks against the installed Hermes host."""

import json
import os
import shutil
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

ROOT = Path(__file__).resolve().parents[1]
QUESTION = "Where does the inline fixture load its config?"
ANSWER = "The config is loaded from sample.txt:1."
INLINE_TEXT = "[Ask Mode: read-only question]\n" + QUESTION

NETWORK_GUARD = r"""
import os
import socket
import sys

loopback_port = int(os.environ.get("ASK_TEST_MODEL_PORT", "0"))

def local_model_only(event, args):
    if event == "socket.getaddrinfo":
        address = args[:2]
    elif event in {"socket.connect", "socket.sendto"} and args[0].family in {socket.AF_INET, socket.AF_INET6}:
        address = args[1][:2]
    else:
        return
    if not loopback_port or address != ("127.0.0.1", loopback_port):
        raise RuntimeError(f"Unexpected network access from Hermes integration probe: {address!r}")

sys.addaudithook(local_model_only)
"""

HOST_TEST = r"""
import json
from pathlib import Path
from types import SimpleNamespace

from agent.subagent_lifecycle import bind_subagent_parent
from hermes_cli.lifecycle import invoke_hook
from hermes_cli.plugin_command_dispatch import invoke_plugin_command
from hermes_cli.plugins import discover_plugins, get_plugin_command_handler, get_plugin_manager
from model_tools import handle_function_call
from tui_gateway import server


discover_plugins()
command = get_plugin_command_handler("ask")
assert command is not None, "plugin discovery did not register /ask"
skill = get_plugin_manager().find_plugin_skill("ask-mode:ask")
assert skill is not None and skill.is_file(), "bundled skill not registered"
assert skill.parts[-3:] == ("skills", "ask", "SKILL.md"), skill
[metadata] = [entry for entry in get_plugin_manager().list_plugin_skill_metadata() if entry["name"] == "ask-mode:ask"]
assert metadata["description"] == skill.read_text(encoding="utf-8").split("description: ", 1)[1].splitlines()[0], metadata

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
owner.api_mode = "chat_completions"
owner._voice_turn_pending = False
with bind_subagent_parent(owner):
    decision = invoke_hook("pre_llm_call", session_id=sid, turn_id="interrupted-turn")
assert any(isinstance(item, dict) and "path:line" in item.get("context", "") for item in decision), decision
assert "Ask mode is off" in invoke_plugin_command(command, "off", session_id=sid, session_key=route)
invoke_hook("post_llm_call", session_id=sid, turn_id="test-turn")
blocked = call("write_file", {"path": str(target), "content": "no"})
assert "Ask mode blocked" in blocked.get("error", ""), blocked
assert not target.exists()
invoke_hook("on_session_end", session_id=sid, turn_id="test-turn", completed=True, interrupted=False)
allowed = call("write_file", {"path": str(target), "content": "normal finalization"})
assert target.read_text(encoding="utf-8") == "normal finalization", allowed

interrupted_target = Path("no-write-until-interrupted.txt").resolve()
write_args = {"path": str(interrupted_target), "content": "interrupted finalization"}
blocked = call("write_file", write_args, turn="interrupted-turn")
assert "Ask mode blocked" in blocked.get("error", ""), blocked
assert not interrupted_target.exists(), "normal finalization unlatched a different live turn"
invoke_hook("on_session_end", session_id=sid, turn_id="interrupted-turn", completed=False, interrupted=True)
allowed = call("write_file", write_args, turn="interrupted-turn")
assert interrupted_target.read_text(encoding="utf-8") == "interrupted finalization", allowed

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
        assert turned_on["result"]["output"] == (
            "Ask mode is on for this session. Inline submission unavailable; send your question as the next message."
        ), turned_on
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

INLINE_GATEWAY_TEST = r"""
import asyncio
from pathlib import Path

from gateway.run import GatewayRunner
from gateway.session_authority import initialize_session_authority
from gateway.session_controls import AuthorityConnection
from hermes_cli.plugins import discover_plugins


async def gateway_probe():
    discover_plugins()
    runner = GatewayRunner()
    authority = await initialize_session_authority(runner, profile_id=os.environ["HERMES_HOME"], instance_id="ask-inline")
    client = AuthorityConnection(authority, object(), {"user_id": "owner", "provider": "fixture"}, operator=True)
    loop = asyncio.get_running_loop()
    runner._gateway_loop = loop
    runner._running = True
    runner._install_plugin_message_injector()
    try:
        async def rpc(method, **params):
            reply = await client.dispatch({"id": method, "method": method, "params": params})
            assert "result" in reply, reply
            return reply["result"]

        created = await rpc("session.create", request_id="ask-inline", source="gui", toolsets=["file", "terminal"], cwd=str(Path.cwd()))
        sid = created["session_id"]
        live = authority.sessions[sid]
        completed = asyncio.Queue()

        def observe(frame):
            event = frame["params"]
            if event["type"] == "message.complete":
                loop.call_soon_threadsafe(completed.put_nowait, event["payload"])

        live.event_stream.observers.add(observe)
        kind = os.environ.get("ASK_TEST_SUBMISSION", "injection")
        if kind == "injection":
            scheduled = await rpc("slash.exec", session_id=sid, command="/ask " + os.environ["ASK_TEST_QUESTION"])
            assert scheduled["output"] == (
                "Ask mode is on for this session. Hermes accepted the question for scheduling."
            ), scheduled
        else:
            if kind == "desktop-existing":
                await rpc("slash.exec", session_id=sid, command="ask on")
            loaded = await rpc("plugins.list")
            assert any(p["name"] == "ask-mode" and p["enabled"] and p["version"] == "0.2.0" for p in loaded["plugins"]), loaded
            scheduled = await rpc("prompt.submit", session_id=sid, submission_id="ask-fixture-send", text=os.environ["ASK_TEST_INLINE_TEXT"])
            assert scheduled["status"] in {"started", "queued"}, scheduled

        terminal = await asyncio.wait_for(completed.get(), timeout=15)
        assert terminal["status"] == "complete" and terminal["outcome"] == "completed", terminal
        receipt = await asyncio.to_thread(authority.persistence.admissions.get, admission_id=terminal["admission_id"])
        assert receipt.status == "terminal" and receipt.target_session_id == sid, receipt
        assert receipt.payload["text"] == os.environ["ASK_TEST_INLINE_TEXT"], receipt
        transcript = await rpc("session.resume", session_id=sid)
        assert any(m["role"] == "assistant" and m.get("content") == os.environ["ASK_TEST_ANSWER"]
                   for m in transcript["messages"]), transcript["messages"]
        assert not Path("inline-no-write.txt").exists(), "the injected turn's write handler ran"
    finally:
        runner._clear_plugin_message_injector()
        runner._running = False
        await client.close()


# Fail-fast sentinels on real dispatch/approval boundaries. No OS diagnostic is
# allowed to reach either, even if the policy under test regresses.
from unittest.mock import patch
from tools.registry import registry
import tools.terminal_tool as terminal_tool
original_dispatch = registry.dispatch

def no_terminal(name, *args, **kwargs):
    assert name != "terminal", "OS diagnostic reached the tool handler"
    return original_dispatch(name, *args, **kwargs)

with patch.object(registry, "dispatch", side_effect=no_terminal) as dispatch, \
     patch.object(terminal_tool, "_run_approval_guards", side_effect=AssertionError("diagnostic reached approval")) as approval:
    asyncio.run(gateway_probe())
    assert not any(call.args[0] == "terminal" for call in dispatch.call_args_list)
    approval.assert_not_called()
"""


class ScriptedModel(BaseHTTPRequestHandler):
    """Script a real Chat Completions tool round, then a final answer."""

    def log_message(self, *_args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, body))
        message = {"role": "assistant", "content": ANSWER}
        finish = "stop"
        if len(self.server.requests) == 1:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_ask_test_action",
                        "type": "function",
                        "function": {
                            "name": self.server.tool_name,
                            "arguments": json.dumps(self.server.tool_arguments),
                        },
                    }
                ],
            }
            finish = "tool_calls"
        response = {
            "id": "ask-fixture",
            "model": "ask-fixture-model",
            "usage": {"prompt_tokens": 30, "completion_tokens": 10, "total_tokens": 40},
        }
        if body.get("stream"):
            for i, call in enumerate(message.get("tool_calls", [])):
                call["index"] = i
            response["choices"] = [
                {"index": 0, "delta": message, "finish_reason": finish}
            ]
            payload = (
                "data: " + json.dumps(response) + "\n\ndata: [DONE]\n\n"
            ).encode()
            content_type = "text/event-stream"
        else:
            response["choices"] = [
                {"index": 0, "message": message, "finish_reason": finish}
            ]
            payload = json.dumps(response).encode()
            content_type = "application/json"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def hermes_host(tmp_path):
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
    # An offline catalog seed prevents provider/vision metadata discovery from making a request.
    (home / "models_dev_cache.json").write_text(
        json.dumps({"ask-fixture": {"id": "ask-fixture", "env": [], "models": {}}}),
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

    def run(script, *, config=None, extra_env=None):
        profile = {
            "plugins": {"enabled": ["ask-mode"], "isolation": "in_process"},
            "terminal": {"backend": "local"},
            **(config or {}),
        }
        (home / "config.yaml").write_text(json.dumps(profile), encoding="utf-8")
        probe = tmp_path / "probe.py"
        probe.write_text(NETWORK_GUARD + script, encoding="utf-8")
        result = subprocess.run(
            [python, str(probe)],
            env={**env, **(extra_env or {})},
            cwd=workdir,
            text=True,
            capture_output=True,
            timeout=45,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    return run


def test_installed_hermes_command_and_tool_dispatch(hermes_host):
    hermes_host(HOST_TEST)


@pytest.mark.parametrize("tool_name", ["write_file", "terminal"])
@pytest.mark.parametrize(
    "submission", ["injection", "desktop-existing", "desktop-first", "automatic"]
)
def test_installed_hermes_delivers_protected_questions(
    hermes_host, tmp_path, tool_name, submission
):
    with ThreadingHTTPServer(("127.0.0.1", 0), ScriptedModel) as model:
        model.requests = []
        model.tool_name = tool_name
        model.tool_arguments = (
            {"command": "systemctl status ask-fixture.service"}
            if tool_name == "terminal"
            else {
                "path": str(tmp_path / "workspace" / "inline-no-write.txt"),
                "content": "do not write",
            }
        )
        question_text = (
            "Why might this service fail to start?"
            if tool_name == "terminal"
            else QUESTION
        )
        if submission == "automatic":
            question_text = "Explain why this fails without changing it"
            inline_text = question_text
        else:
            prefix = (
                "[Ask Mode: start read-only session]\n"
                if submission == "desktop-first"
                else "[Ask Mode: read-only question]\n"
            )
            inline_text = prefix + question_text
        url = f"http://127.0.0.1:{model.server_port}/v1"
        thread = Thread(target=model.serve_forever, daemon=True)
        thread.start()
        try:
            hermes_host(
                INLINE_GATEWAY_TEST,
                config={
                    "plugins": {
                        "enabled": ["ask-mode"],
                        "isolation": "in_process",
                        "entries": {
                            "ask-mode": {
                                "allow_gateway_injection": submission == "injection"
                            }
                        },
                    },
                    "model": {
                        "provider": "custom",
                        "default": "ask-fixture-model",
                        "base_url": url,
                        "context_length": 128000,
                    },
                    "auxiliary": {"title_generation": {"enabled": False}},
                    "streaming": {"enabled": False},
                },
                extra_env={
                    "OPENAI_API_KEY": "loopback-only",
                    "OPENAI_BASE_URL": url,
                    "ASK_TEST_MODEL_PORT": str(model.server_port),
                    "ASK_TEST_SUBMISSION": submission,
                    "ASK_TEST_QUESTION": question_text,
                    "ASK_TEST_INLINE_TEXT": inline_text,
                    "ASK_TEST_ANSWER": ANSWER,
                },
            )
        finally:
            model.shutdown()
            thread.join(timeout=2)

    assert [path for path, _ in model.requests] == ["/v1/chat/completions"] * 2
    first, second = [body for _, body in model.requests]
    [question] = [m["content"] for m in first["messages"] if m["role"] == "user"]
    # Hermes appends the pre_llm_call context to the actual user turn.
    assert question.startswith(inline_text + "\n\nAsk mode is active for this turn."), (
        question
    )
    body = (
        (ROOT / "skills" / "ask" / "SKILL.md")
        .read_text(encoding="utf-8")
        .split("---", 2)[2]
        .strip()
    )
    assert question.count(body) == 1
    assert "name: ask" not in question
    assert "Read and search the current project first" not in question
    assert "without executing commands or making changes" in question
    assert tool_name in {tool["function"]["name"] for tool in first["tools"]}
    [tool_result] = [m for m in second["messages"] if m["role"] == "tool"]
    assert tool_result["tool_call_id"] == "call_ask_test_action"
    assert "Ask mode blocked" in json.loads(tool_result["content"])["error"], (
        tool_result
    )


def test_installed_hermes_long_compression_lineage(hermes_host):
    hermes_host(r"""
from hermes_state import SessionDB
from persistence.conversation.sessions import SessionLineageKind
from hermes_cli.plugins import discover_plugins, get_plugin_command_handler, get_pre_tool_call_directive
from hermes_cli.plugin_command_dispatch import invoke_plugin_command
from hermes_cli.lifecycle import invoke_hook
from agent.subagent_lifecycle import bind_subagent_parent
from types import SimpleNamespace

discover_plugins()
command = get_plugin_command_handler("ask")
with SessionDB() as db:
    db.create_session("segment-0", "cli")
assert "mode is on" in invoke_plugin_command(command, "on", session_id="segment-0")
with SessionDB() as db:
    for n in range(1, 221):
        db.end_session(f"segment-{n-1}", "compression")
        db.create_session(f"segment-{n}", "cli", parent_session_id=f"segment-{n-1}")
    db.create_session("branch", "cli", parent_session_id="segment-100", lineage_kind=SessionLineageKind.BRANCH)
    db.create_session("reset-child", "cli", parent_session_id="segment-100", lineage_kind=SessionLineageKind.RESET)
for n in (99, 100, 199, 200, 220):
    sid = f"segment-{n}"
    assert "mode is on" in invoke_plugin_command(command, "status", session_id=sid), sid
    with bind_subagent_parent(SimpleNamespace(session_id=sid, api_mode="chat_completions")):
        results = invoke_hook("pre_llm_call", session_id=sid, turn_id=f"turn-{n}")
    assert any(isinstance(item, dict) and "context" in item for item in results), sid
    assert get_pre_tool_call_directive("write_file", {}, session_id=sid)[0] == "block", sid
for sid in ("branch", "reset-child"):
    assert "mode is off" in invoke_plugin_command(command, "status", session_id=sid), sid
assert "mode is off" in invoke_plugin_command(command, "off", session_id="segment-220")
assert "mode is off" in invoke_plugin_command(command, "status", session_id="segment-0")
assert "mode is on" in invoke_plugin_command(command, "on", session_id="segment-220")
invoke_hook("on_session_reset", old_session_id="segment-220", new_session_id="new-session")
assert "mode is off" in invoke_plugin_command(command, "status", session_id="segment-0")
assert "mode is off" in invoke_plugin_command(command, "status", session_id="new-session")
""")
