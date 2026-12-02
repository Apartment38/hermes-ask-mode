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
