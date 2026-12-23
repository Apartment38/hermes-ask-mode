import pytest

from ask_mode.plugin import AskMode


def make_mode(
    ctx,
    *,
    runtime_mode=lambda session_id: "chat_completions",
    session_anchor=lambda session_id: session_id,
):
    return AskMode(ctx, runtime_mode=runtime_mode, session_anchor=session_anchor)


class State:
    def __init__(self):
        self.values = {}

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value


class Context:
    def __init__(self, *, inject=True):
        self.state = State()
        self.hooks = {}
        self.commands = {}
        self.settings = {}
        self.injections = []
        self.inject = inject
        self.skills = {}

    def register_skill(self, name, path, **kwargs):
        self.skills[name] = path

    def register_command(self, name, handler, *args, **kwargs):
        self.commands[name] = handler

    def register_hook(self, name, callback):
        self.hooks[name] = callback

    def get_config(self, key, default=None):
        return self.settings.get(key, default)

    def inject_message(self, content, *, session_key):
        self.injections.append((content, session_key))
        return self.inject


@pytest.fixture
def context():
    ctx = Context()
    make_mode(ctx).register()
    return ctx


def test_inline_question_is_forwarded_to_the_calling_route_after_locking(context):
    def inject(text, *, session_key):
        assert text == "[Ask Mode: read-only question]\nWhere is config loaded?"
        assert session_key == "route-a"
        assert (
            context.hooks["pre_tool_call"](tool_name="terminal", session_id="a")[
                "action"
            ]
            == "block"
        )
        return True

    context.inject_message = inject
    reply = context.commands["ask"](
        "Where is config loaded?", session_id="a", session_key="route-a"
    )
    assert reply == (
        "Ask mode is on for this session. Hermes accepted the question for scheduling."
    )


def test_bare_ask_toggles_without_changing_explicit_on_semantics(context):
    command = context.commands["ask"]
    assert "Ask mode is on" in command("", session_id="a")
    assert "Ask mode is off" in command("", session_id="a")
    assert "Ask mode is on" in command("on", session_id="a")
    assert "Ask mode is on" in command("on", session_id="a")
    assert "Ask mode is off" in command("", session_id="a")
    assert context.injections == []


@pytest.mark.parametrize(
    "question",
    [
        "Walk me through this repository",
        "Could you explain how authentication works?",
        "Please explain why this fails",
        "Explain when to use a mutex",
        "Help me understand the trade-offs",
        "Can you describe how the cache works?",
        "Give me an overview of this module",
        "How does this work?",
        "What is a systemd unit?",
        "Why does the cache expire?",
        "Explain this function",
    ],
)
def test_informational_prompts_enable_persistent_ask(context, question):
    result = context.hooks["pre_llm_call"](
        session_id="a", turn_id="info", user_message=question
    )
    assert result and "Ask mode is active" in result["context"]
    assert "mode is on" in context.commands["ask"]("status", session_id="a")
    assert (
        context.hooks["pre_tool_call"](
            session_id="a", turn_id="info", tool_name="write_file"
        )["action"]
        == "block"
    )
    context.hooks["on_session_end"](turn_id="info")
    assert context.hooks["pre_llm_call"](
        session_id="a", turn_id="followup", user_message="And the other one?"
    )["context"]


def test_desktop_first_question_enables_ask_without_an_existing_session_command(
    context,
):
    first = "[Ask Mode: start read-only session]\nHow does this work?"
    assert context.hooks["pre_llm_call"](
        session_id="new", turn_id="first", user_message=first
    )["context"]
    assert "mode is on" in context.commands["ask"]("status", session_id="new")
    context.hooks["on_session_end"](turn_id="first")
    assert context.hooks["pre_llm_call"](
        session_id="new", turn_id="followup", user_message="And this one?"
    )["context"]
    context.commands["ask"]("off", session_id="new")
    assert context.hooks["pre_llm_call"](
        session_id="new", turn_id="queued", user_message=first
    )["context"]
    assert "mode is off" in context.commands["ask"]("status", session_id="new")


def test_automatic_detection_is_optional_and_ignores_old_context(context):
    hook = context.hooks["pre_llm_call"]
    assert (
        hook(
            session_id="a",
            turn_id="action",
            user_message="Fix the bug",
            conversation_history=[
                {"role": "user", "content": "explain how this works"}
            ],
        )
        is None
    )
    context.settings["auto_detect"] = False
    assert (
        hook(session_id="a", turn_id="disabled", user_message="explain how this works")
        is None
    )


def test_automatic_detection_reads_text_parts_of_an_attached_question(context):
    result = context.hooks["pre_llm_call"](
        session_id="a",
        turn_id="attached",
        user_message=[
            {"type": "image_url", "image_url": {"url": "not-fetched"}},
            {"type": "text", "text": "Walk me through this diagram"},
        ],
    )
    assert result and "context" in result


def test_queued_explanation_does_not_reenable_future_turns_after_explicit_off(context):
    command = context.commands["ask"]
    command("Explain how this works", session_id="a", session_key="route")
    queued = context.injections[0][0]
    command("off", session_id="a")
    assert "context" in context.hooks["pre_llm_call"](
        session_id="a", turn_id="queued", user_message=queued
    )
    assert "mode is off" in command("status", session_id="a")


def test_inline_submission_fallback_keeps_mode_active(context):
    context.inject = False
    reply = context.commands["ask"](
        "Where is config loaded?", session_id="a", session_key="route-a"
    )
    assert "next message" in reply
    assert (
        context.hooks["pre_tool_call"](tool_name="write_file", session_id="a")["action"]
        == "block"
    )


def test_already_queued_inline_question_remains_protected_after_off(context):
    command = context.commands["ask"]
    command("Where is config loaded?", session_id="a", session_key="route-a")
    ((queued, _),) = context.injections
    command("off", session_id="a")
    assert "context" in context.hooks["pre_llm_call"](
        session_id="a", turn_id="queued", user_message=queued
    )
    gate = context.hooks["pre_tool_call"]
    assert (
        gate(tool_name="write_file", session_id="a", turn_id="queued")["action"]
        == "block"
    )
    context.hooks["on_session_end"](turn_id="queued")
    assert "mode is off" in command("status", session_id="a")
    assert gate(tool_name="write_file", session_id="a", turn_id="future") is None


def test_command_requires_a_real_session(context):
    reply = context.commands["ask"]("Where is config loaded?", session_key="route-a")
    assert "session" in reply.lower()
    assert context.injections == []
    assert context.state.values == {}


def test_status_shows_effective_policy_without_enabling_ask(context):
    context.settings["allow_web"] = False
    reply = context.commands["ask"]("status", session_id="a")
    assert "off" in reply
    assert "read_file" in reply
    assert "web_search" not in reply
    assert (
        context.hooks["pre_tool_call"](tool_name="write_file", session_id="a") is None
    )


def test_followups_stay_active_but_other_sessions_and_profiles_do_not(context):
    context.commands["ask"]("on", session_id="a")
    assert (
        "path:line"
        in context.hooks["pre_llm_call"](session_id="a", turn_id="one")["context"]
    )
    context.hooks["on_session_end"](session_id="a", turn_id="one")
    assert context.hooks["pre_llm_call"](session_id="a", turn_id="two")["context"]
    assert (
        context.hooks["pre_tool_call"](
            tool_name="write_file", session_id="a", turn_id="two"
        )["action"]
        == "block"
    )
    assert (
        context.hooks["pre_tool_call"](
            tool_name="read_file", session_id="a", turn_id="two"
        )
        is None
    )
    assert (
        context.hooks["pre_tool_call"](
            tool_name="write_file", session_id="b", turn_id="three"
        )
        is None
    )
    second_profile = Context()
    make_mode(second_profile).register()
    assert (
        second_profile.hooks["pre_tool_call"](tool_name="write_file", session_id="a")
        is None
    )


def test_interrupted_turn_only_releases_its_own_restriction(context):
    command = context.commands["ask"]
    for session, turn in [("a", "one"), ("b", "two")]:
        command("on", session_id=session)
        context.hooks["pre_llm_call"](session_id=session, turn_id=turn)
        command("off", session_id=session)

    gate = context.hooks["pre_tool_call"]
    end = context.hooks["on_session_end"]
    end(session_id="a")  # Exit events without a turn ID cannot release a latch.
    assert (
        gate(tool_name="write_file", session_id="a", turn_id="one")["action"] == "block"
    )
    end(session_id="a", turn_id="one", interrupted=True)
    assert gate(tool_name="write_file", session_id="a", turn_id="one") is None
    assert (
        gate(tool_name="write_file", session_id="b", turn_id="two")["action"] == "block"
    )


def test_reset_does_not_carry_the_lock_to_the_new_session(context):
    context.commands["ask"]("on", session_id="a")
    context.hooks["on_session_reset"](old_session_id="a", new_session_id="b")
    gate = context.hooks["pre_tool_call"]
    assert gate(tool_name="write_file", session_id="a") is None
    assert gate(tool_name="write_file", session_id="b") is None


@pytest.mark.parametrize(
    "mode", ["codex_app_server", "bedrock_converse", "unknown", None]
)
def test_unverified_runtimes_are_vetoed_before_inference(mode):
    ctx = Context()
    make_mode(ctx, runtime_mode=lambda session_id: mode).register()
    ctx.commands["ask"]("on", session_id="a")
    reply = ctx.hooks["pre_llm_call"](session_id="a", turn_id="one")
    assert reply["action"] == "block"
    assert "/codex-runtime auto" in reply["message"]


def test_storage_errors_do_not_unblock_tool_calls(context):
    def unavailable(*args):
        raise OSError("state unavailable")

    context.state.get = unavailable
    reply = context.hooks["pre_tool_call"](tool_name="unexpected", session_id="a")
    assert reply["action"] == "block"
    assert "state" in reply["message"].lower()


def test_compression_segments_share_mode_but_forks_do_not():
    ctx = Context()
    make_mode(
        ctx, session_anchor=lambda sid: "root" if sid == "rotated" else sid
    ).register()
    ctx.commands["ask"]("on", session_id="root")
    assert "mode is on" in ctx.commands["ask"]("status", session_id="rotated")
    assert "mode is off" in ctx.commands["ask"]("status", session_id="fork")
    reply = ctx.hooks["pre_llm_call"](session_id="rotated", turn_id="continued")
    assert "context" in reply
    ctx.commands["ask"]("off", session_id="rotated")
    assert "mode is off" in ctx.commands["ask"]("status", session_id="root")
    assert (
        ctx.hooks["pre_tool_call"](
            tool_name="write_file", session_id="rotated", turn_id="continued"
        )["action"]
        == "block"
    )


@pytest.mark.parametrize(("enter", "leave"), [("a", "w"), ("am", "wm")])
def test_aliases_toggle_ask_without_submitting_a_question(context, enter, leave):
    gate = context.hooks["pre_tool_call"]
    assert "Ask mode is on" in context.commands[enter]("", session_id="a")
    assert gate(tool_name="write_file", session_id="a")["action"] == "block"
    assert gate(tool_name="write_file", session_id="another") is None
    context.hooks["pre_llm_call"](session_id="a", turn_id="running")
    assert "Ask mode is off" in context.commands[leave]("", session_id="a")
    assert (
        gate(tool_name="write_file", session_id="a", turn_id="running")["action"]
        == "block"
    )
    assert gate(tool_name="write_file", session_id="a", turn_id="next") is None
    assert context.injections == []


@pytest.mark.parametrize("name", ["a", "am", "w", "wm"])
def test_aliases_reject_arguments_without_changing_mode(context, name):
    assert "Usage:" in context.commands[name]("unexpected", session_id="a")
    assert context.state.values == {}
    assert context.injections == []


def test_command_registration_does_not_offer_the_model_a_mode_toggle(context):
    # The fixture only implements slash registration; invoking register_tool would fail here.
    assert set(context.commands) == {"ask", "a", "am", "w", "wm"}


def test_bundled_methodology_is_injected_once_on_every_protected_turn(context):
    from pathlib import Path

    expected_path = Path(__file__).resolve().parents[1] / "skills" / "ask" / "SKILL.md"
    assert context.skills["ask"] == expected_path
    body = expected_path.read_text(encoding="utf-8").split("---", 2)[2].strip()
    hook = context.hooks["pre_llm_call"]
    assert hook(session_id="a", turn_id="inactive") is None
    context.commands["ask"]("on", session_id="a")
    assert context.injections == []
    for turn, question in [
        ("general", "What is a systemd unit?"),
        ("os", "Why might this service fail to start?"),
        ("project", "Where are defaults merged?"),
    ]:
        text = hook(session_id="a", turn_id=turn, user_message=question)["context"]
        assert text.startswith("Ask mode is active for this turn.")
        assert text.count(body) == 1
        assert "name: ask" not in text
        assert "Read and search the current project first" not in text
        assert "without executing commands or making changes" in text
    assert "Guidance: loaded" in context.commands["ask"]("status", session_id="a")


@pytest.mark.parametrize(
    "failure",
    [
        "missing",
        "empty",
        "utf8",
        "frontmatter",
        "unclosed",
        "no-header",
        "empty-body",
        "oversized",
        "unreadable",
    ],
)
def test_guidance_failures_fall_back_without_weakening_guards(
    tmp_path, monkeypatch, caplog, failure
):
    from pathlib import Path

    from ask_mode import plugin

    target = tmp_path / "SKILL.md"
    payloads = {
        "empty": b"",
        "utf8": b"\xff",
        "frontmatter": b"---\nname: [private-secret\n---\nbody",
        "unclosed": b"---\nname: ask\ndescription: private-secret\nbody",
        "no-header": b"private-secret",
        "empty-body": b"---\nname: ask\ndescription: Ask guidance\n---\n  ",
        "oversized": b"x" * 8193,
    }
    if failure != "missing":
        target.write_bytes(payloads.get(failure, b"unreadable-private-secret"))
    monkeypatch.setattr(plugin, "_GUIDANCE_PATH", target)
    if failure == "unreadable":
        original = Path.open

        def denied(path, *args, **kwargs):
            if path == target:
                raise PermissionError("private-secret")
            return original(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", denied)
    ctx = Context()
    make_mode(ctx).register()
    ctx.commands["ask"]("on", session_id="a")
    assert (
        ctx.hooks["pre_llm_call"](session_id="a", turn_id="one")["context"]
        == plugin._CONTEXT
    )
    assert "Guidance: degraded" in ctx.commands["ask"]("status", session_id="a")
    for name in (
        "terminal",
        "write_file",
        "delegate_task",
        "tool_call",
        "skill_view",
        "unknown",
    ):
        assert (
            ctx.hooks["pre_tool_call"](session_id="a", turn_id="one", tool_name=name)[
                "action"
            ]
            == "block"
        )
    assert len(caplog.records) == 1
    assert "guidance unavailable" in caplog.text
    assert "private-secret" not in caplog.text
    assert len(caplog.records[0].getMessage()) < 160


@pytest.mark.parametrize("failure", ["missing-api", "os", "value", "runtime"])
def test_optional_skill_registration_failure_keeps_guards_and_guidance(
    monkeypatch, caplog, failure
):
    if failure == "missing-api":
        monkeypatch.delattr(Context, "register_skill")
    else:
        error = {"os": OSError, "value": ValueError, "runtime": RuntimeError}[failure]

        def failed(*args, **kwargs):
            raise error("private-secret")

        monkeypatch.setattr(Context, "register_skill", failed)
    ctx = Context()
    make_mode(ctx).register()
    assert set(ctx.hooks) == {
        "pre_llm_call",
        "pre_tool_call",
        "on_session_end",
        "on_session_reset",
    }
    ctx.commands["ask"]("on", session_id="a")
    assert (
        "# Ask investigation guidance"
        in ctx.hooks["pre_llm_call"](session_id="a", turn_id="one")["context"]
    )
    assert (
        ctx.hooks["pre_tool_call"](tool_name="terminal", session_id="a")["action"]
        == "block"
    )
    assert "Skill discovery: unavailable" in ctx.commands["ask"](
        "status", session_id="a"
    )
    assert len(caplog.records) == 1
    assert "private-secret" not in caplog.text


def test_safety_hook_registration_failures_are_not_swallowed(monkeypatch):
    ctx = Context()

    def failed(*args, **kwargs):
        raise RuntimeError("safety hook failed")

    monkeypatch.setattr(ctx, "register_hook", failed)
    with pytest.raises(RuntimeError, match="safety hook failed"):
        make_mode(ctx).register()


def test_static_guidance_is_cwd_independent_cached_and_inert(tmp_path, monkeypatch):
    import os
    import subprocess
    from pathlib import Path

    from ask_mode import plugin

    # Project-local skills are not a fallback or override.
    local = tmp_path / "skills" / "ask" / "SKILL.md"
    local.parent.mkdir(parents=True)
    local.write_text("project-local impostor", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    original = Path.open
    reads = []

    def counted(path, *args, **kwargs):
        if path == plugin._GUIDANCE_PATH:
            reads.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", counted)
    ctx = Context()
    make_mode(ctx).register()
    ctx.commands["ask"]("on", session_id="a")
    for turn in ("one", "two"):
        text = ctx.hooks["pre_llm_call"](session_id="a", turn_id=turn)["context"]
        assert "# Ask investigation guidance" in text
        assert "project-local impostor" not in text
    assert reads == [plugin._GUIDANCE_PATH]

    # Text resembling inline-shell/template syntax remains literal. Execution
    # entry points are fail-fast sentinels; no dangerous payload is executed.
    inert = "$(ASK_TEST_SENTINEL) !`ASK_TEST_SENTINEL` {{ASK_TEST_SENTINEL}}"
    target = tmp_path / "bundle.md"
    target.write_text(
        "---\nname: ask\ndescription: Ask guidance\n---\n" + inert, encoding="utf-8"
    )
    monkeypatch.setattr(plugin, "_GUIDANCE_PATH", target)

    def forbidden(*args, **kwargs):
        raise AssertionError("execution attempted while loading static guidance")

    monkeypatch.setattr(os, "system", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    ctx = Context()
    make_mode(ctx).register()
    target.write_text("changed after load", encoding="utf-8")
    ctx.commands["ask"]("on", session_id="a")
    text = ctx.hooks["pre_llm_call"](session_id="a", turn_id="one")["context"]
    assert text == plugin._CONTEXT + "\n\n" + inert


@pytest.mark.parametrize("extra_bytes", [0, 1])
def test_guidance_size_boundary_is_bytes_and_reads_are_bounded(
    tmp_path, monkeypatch, extra_bytes
):
    from pathlib import Path

    from ask_mode import plugin

    header = b"---\nname: ask\ndescription: Ask guidance\n---\n"
    target = tmp_path / "bundle.md"
    target.write_bytes(header + b"x" * (8192 - len(header) + extra_bytes))
    monkeypatch.setattr(plugin, "_GUIDANCE_PATH", target)
    original = Path.open
    sizes = []

    class BoundedReader:
        def __enter__(self):
            self.source = original(target, "rb")
            return self

        def read(self, size):
            sizes.append(size)
            return self.source.read(size)

        def __exit__(self, *args):
            self.source.close()

    monkeypatch.setattr(Path, "open", lambda *args, **kwargs: BoundedReader())
    ctx = Context()
    make_mode(ctx).register()
    ctx.commands["ask"]("on", session_id="a")
    text = ctx.hooks["pre_llm_call"](session_id="a", turn_id="one")["context"]
    assert (text == plugin._CONTEXT) is bool(extra_bytes)
    assert sizes == [8193]


def test_methodology_survives_queue_toggle_and_compaction(context):
    hook = context.hooks["pre_llm_call"]
    command = context.commands["ask"]
    command("Why is the service failing?", session_id="a", session_key="route")
    queued = context.injections[0][0]
    command("off", session_id="a")
    first = hook(session_id="a", turn_id="queued", user_message=queued)["context"]
    assert "# Ask investigation guidance" in first
    assert (
        hook(session_id="a", turn_id="queued", user_message="Fix it now")["context"]
        == first
    )
    assert "mode is off" in command("status", session_id="a")
    assert hook(session_id="a", turn_id="future") is None
    ctx = Context()
    make_mode(
        ctx, session_anchor=lambda sid: "root" if sid == "rotated" else sid
    ).register()
    ctx.commands["ask"]("on", session_id="root")
    assert (
        ctx.hooks["pre_llm_call"](session_id="rotated", turn_id="continued")["context"]
        == first
    )


@pytest.mark.parametrize(
    "question",
    [
        "What is systemd?",
        "Why is my app failing?",
        "Where is config merged?",
        "Fix it now",
    ],
)
def test_question_subject_does_not_relax_tool_policy(context, question):
    context.commands["ask"]("on", session_id="a")
    context.hooks["pre_llm_call"](session_id="a", turn_id="one", user_message=question)
    context.settings["extra_allowed_tools"] = [
        "terminal",
        "write_file",
        "delegate_task",
        "browser_exec",
        "tool_call",
        "skill_view",
    ]
    gate = context.hooks["pre_tool_call"]
    for name in context.settings["extra_allowed_tools"] + ["unknown"]:
        assert gate(tool_name=name, session_id="a", turn_id="one")["action"] == "block"
    assert "mode is on" in context.commands["ask"]("status", session_id="a")


def test_long_context_checks_reuse_verified_ancestry_but_read_live_mode_state():
    calls = []
    ctx = Context()
    mode = make_mode(ctx, session_anchor=lambda sid: (calls.append(sid), "root")[1])
    mode.register()
    ctx.commands["ask"]("on", session_id="tip")
    for n in range(200):
        assert ctx.hooks["pre_llm_call"](session_id="tip", turn_id=f"long-{n}")[
            "context"
        ]
        assert (
            ctx.hooks["pre_tool_call"](
                session_id="tip", turn_id=f"long-{n}", tool_name="terminal"
            )["action"]
            == "block"
        )
        ctx.hooks["on_session_end"](turn_id=f"long-{n}")
    assert calls == ["tip"]
    # A second instance (another client) may change mode. Cache ancestry, never permissions.
    other = make_mode(ctx, session_anchor=lambda sid: "root")
    other.command("off", session_id="tip")
    assert mode.pre_llm_call(session_id="tip", turn_id="later") is None
    assert (
        mode.pre_tool_call(session_id="tip", turn_id="later", tool_name="terminal")
        is None
    )


def test_session_anchor_walks_chunks_and_preserves_missing_db(monkeypatch, tmp_path):
    import sys
    from contextlib import nullcontext
    from types import SimpleNamespace

    from ask_mode.plugin import _session_anchor

    calls = []
    chunks = {"tip": ["middle", "tip"], "middle": ["root", "middle"], "root": ["root"]}
    reader = SimpleNamespace(
        lineage=SimpleNamespace(
            resume_lineage_ids=lambda sid: (calls.append(sid), chunks[sid])[1]
        )
    )
    monkeypatch.setitem(
        sys.modules,
        "hermes_constants",
        SimpleNamespace(get_hermes_home=lambda: tmp_path),
    )
    monkeypatch.setitem(
        sys.modules,
        "persistence_assembly",
        SimpleNamespace(
            open_persistence_reader=lambda *args, **kwargs: nullcontext(reader)
        ),
    )
    assert _session_anchor("tip") == "tip"
    assert calls == []
    (tmp_path / "state.db").touch()
    assert _session_anchor("tip") == "root"
    assert calls == ["tip", "middle", "root"]


@pytest.mark.parametrize(
    "chunks",
    [
        {"tip": []},
        {"tip": None},
        {"tip": ["", "tip"]},
        {"tip": ["other"]},
        {"tip": ["tip", "tip"]},
        {"tip": ["middle", "tip"], "middle": ["tip", "middle"]},
    ],
)
def test_session_anchor_rejects_invalid_lineage(monkeypatch, tmp_path, chunks):
    import sys
    from contextlib import nullcontext
    from types import SimpleNamespace

    from ask_mode.plugin import _session_anchor

    (tmp_path / "state.db").touch()
    reader = SimpleNamespace(
        lineage=SimpleNamespace(resume_lineage_ids=lambda sid: chunks[sid])
    )
    monkeypatch.setitem(
        sys.modules,
        "hermes_constants",
        SimpleNamespace(get_hermes_home=lambda: tmp_path),
    )
    monkeypatch.setitem(
        sys.modules,
        "persistence_assembly",
        SimpleNamespace(
            open_persistence_reader=lambda *args, **kwargs: nullcontext(reader)
        ),
    )
    ctx = Context()
    make_mode(ctx, session_anchor=_session_anchor).register()
    assert "could not" in ctx.commands["ask"]("on", session_id="tip")
    assert (
        ctx.hooks["pre_tool_call"](tool_name="write_file", session_id="tip")["action"]
        == "block"
    )
    assert (
        ctx.hooks["pre_llm_call"](session_id="tip", turn_id="turn")["action"] == "block"
    )


def test_session_anchor_rejects_work_limit(monkeypatch, tmp_path):
    import sys
    from contextlib import nullcontext
    from types import SimpleNamespace

    from ask_mode import plugin

    (tmp_path / "state.db").touch()
    monkeypatch.setattr(plugin, "_MAX_LINEAGE_CHUNKS", 2)
    reader = SimpleNamespace(
        lineage=SimpleNamespace(resume_lineage_ids=lambda sid: [str(int(sid) + 1), sid])
    )
    monkeypatch.setitem(
        sys.modules,
        "hermes_constants",
        SimpleNamespace(get_hermes_home=lambda: tmp_path),
    )
    monkeypatch.setitem(
        sys.modules,
        "persistence_assembly",
        SimpleNamespace(
            open_persistence_reader=lambda *args, **kwargs: nullcontext(reader)
        ),
    )
    with pytest.raises(ValueError, match="work limit"):
        plugin._session_anchor("0")


@pytest.mark.parametrize(
    "mode", ["codex_app_server", "bedrock_converse", "unknown", None]
)
def test_auto_detect_skips_unsupported_runtimes_without_persisting_ask(mode):
    ctx = Context()
    make_mode(ctx, runtime_mode=lambda session_id: mode).register()
    assert (
        ctx.hooks["pre_llm_call"](
            session_id="a",
            turn_id="auto-1",
            user_message="What is a systemd unit?",
        )
        is None
    )
    assert "mode is off" in ctx.commands["ask"]("status", session_id="a")
    assert (
        ctx.hooks["pre_tool_call"](
            tool_name="write_file", session_id="a", turn_id="auto-1"
        )
        is None
    )
    assert (
        ctx.hooks["pre_llm_call"](
            session_id="a", turn_id="next", user_message="Fix the bug"
        )
        is None
    )
    # Explicit opt-in still fails closed on unsupported runtimes.
    ctx.commands["ask"]("on", session_id="a")
    blocked = ctx.hooks["pre_llm_call"](
        session_id="a", turn_id="explicit", user_message="What is a systemd unit?"
    )
    assert blocked["action"] == "block"


def test_mid_turn_off_is_not_reverted_by_repeat_pre_llm_call(context):
    hook = context.hooks["pre_llm_call"]
    command = context.commands["ask"]
    first = hook(
        session_id="a", turn_id="auto-turn", user_message="Explain how this works"
    )
    assert first and "context" in first
    command("off", session_id="a")
    second = hook(
        session_id="a", turn_id="auto-turn", user_message="Explain how this works"
    )
    assert second == first
    assert "mode is off" in command("status", session_id="a")
    context.hooks["on_session_end"](turn_id="auto-turn")
    assert hook(session_id="a", turn_id="next", user_message="Fix the bug") is None


def test_multimodal_start_prefix_is_detected_after_preceding_text_part(context):
    result = context.hooks["pre_llm_call"](
        session_id="new",
        turn_id="multi",
        user_message=[
            {"type": "text", "text": "Attached file: notes.txt"},
            {
                "type": "text",
                "text": "[Ask Mode: start read-only session]\nSummarize notes.txt",
            },
        ],
    )
    assert result and "context" in result
    assert "mode is on" in context.commands["ask"]("status", session_id="new")


def test_command_registration_sets_busy_policy_with_fallback_and_accepts_extra_kwargs():
    recorded = {}

    class ModernContext(Context):
        def register_command(self, name, handler, *args, **kwargs):
            recorded[name] = kwargs
            super().register_command(name, handler, *args, **kwargs)

    modern = ModernContext()
    make_mode(modern).register()
    for name in ("ask", "a", "am", "w", "wm"):
        assert recorded[name]["busy_policy"] == "dispatch"
    assert "Ask mode is on" in modern.commands["a"](
        "", session_id="a", session_key="route", extra_arg="ignored"
    )
    assert "Ask mode is on" in modern.commands["ask"](
        "status", session_id="a", session_key="route", extra_arg="ignored"
    )

    class LegacyContext(Context):
        def register_command(
            self, name, handler, description="", args_hint="", argument_mode=None
        ):
            self.commands[name] = handler

    legacy = LegacyContext()
    make_mode(legacy).register()
    assert set(legacy.commands) == {"ask", "a", "am", "w", "wm"}


def test_on_session_reset_handles_storage_errors_without_leaking_details(caplog):
    ctx = Context()
    make_mode(ctx).register()

    def broken(*args, **kwargs):
        raise OSError("private-secret")

    ctx.state.get = broken
    ctx.hooks["on_session_reset"](old_session_id="a", new_session_id="b")
    assert "private-secret" not in caplog.text


def test_protected_turns_is_bounded(monkeypatch):
    from ask_mode import plugin

    monkeypatch.setattr(plugin, "_MAX_PROTECTED_TURNS", 3)
    ctx = Context()
    mode = make_mode(ctx)
    mode.register()
    ctx.commands["ask"]("on", session_id="a")
    for idx in range(5):
        ctx.hooks["pre_llm_call"](session_id="a", turn_id=f"turn-{idx}")
    assert list(mode._protected_turns) == ["turn-2", "turn-3", "turn-4"]
