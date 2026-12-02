import pytest

from ask_mode.policy import allowed_tools

FILE_TOOLS = {"read_file", "search_files"}
WEB_TOOLS = {"web_search", "web_extract"}
DEFAULT_TOOLS = FILE_TOOLS | WEB_TOOLS


def test_defaults_are_exact_and_immutable():
    result = allowed_tools({}.get)
    assert isinstance(result, frozenset)
    assert result == DEFAULT_TOOLS


@pytest.mark.parametrize(
    ("files", "web", "expected"),
    [
        (True, True, DEFAULT_TOOLS),
        (False, True, WEB_TOOLS),
        (True, False, FILE_TOOLS),
        (False, False, set()),
    ],
)
def test_toggles_are_independent_and_extras_cannot_restore_disabled_defaults(
    files, web, expected
):
    config = {
        "allow_files": files,
        "allow_web": web,
        "extra_allowed_tools": [*DEFAULT_TOOLS, "private_lookup"],
    }
    assert allowed_tools(config.get) == expected | {"private_lookup"}


@pytest.mark.parametrize("value", [None, 0, 1, "true", "false", [True], {"on": True}])
@pytest.mark.parametrize(
    ("toggle", "remaining"),
    [("allow_files", WEB_TOOLS), ("allow_web", FILE_TOOLS)],
)
def test_malformed_toggles_fail_closed(value, toggle, remaining):
    config = {toggle: value, "extra_allowed_tools": list(DEFAULT_TOOLS)}
    assert allowed_tools(config.get) == remaining


@pytest.mark.parametrize(
    "extras",
    [None, True, 42, "private_lookup", ("private_lookup",), {"private_lookup": True}],
)
def test_non_list_extras_are_ignored(extras):
    assert allowed_tools({"extra_allowed_tools": extras}.get) == DEFAULT_TOOLS


def test_extras_keep_only_exact_provider_compatible_names():
    max_name = "a" * 64
    config = {
        "extra_allowed_tools": [
            "mcp__Corp__lookup_record",
            "private-lookup",
            "private-lookup",
            "x_search",
            max_name,
            "",
            " ",
            "mcp__Corp__*",
            "mcp__Corp__?",
            "[a-z]",
            "private.lookup",
            "tools/read",
            " private-lookup",
            "other_lookup ",
            "tab\tname",
            "lookup\n",
            "référence",
            "a" * 65,
            None,
            1,
            True,
            ["nested"],
            {"name": "dict_tool"},
        ]
    }
    assert allowed_tools(config.get) == DEFAULT_TOOLS | {
        "mcp__Corp__lookup_record",
        "private-lookup",
        "x_search",
        max_name,
    }


def test_known_side_effect_and_dispatch_tools_cannot_be_opted_in():
    config = {
        "extra_allowed_tools": [
            "terminal",
            "process_manage",
            "process",
            "execute_code",
            "delegate_task",
            "write_file",
            "patch",
            "skill_manage",
            "memory",
            "todo",
            "cronjob_manage",
            "cronjob",
            "computer_use",
            "browser_exec",
            "browser_cdp",
            "browser_vault",
            "browser_click",
            "browser_import_cookies",
            "tool_call",
            "tool_search",
            "tool_describe",
            "hermes_tool_search",
            "plan_mode",
            "manage_connections",
            "manage_catalog",
            "desktop_project",
            "drive_preview",
            "set_theme",
            "discord",
            "feishu_drive_add_comment",
            "send_message",
            "kanban_create",
            "a2a_call",
            "image_generate",
            "video_generate",
            "text_to_speech",
            # Exact-name checks don't block similarly named private tools or read-only siblings.
            "mcp__repo__read_file",
            "mcp__repo__search_files",
            "private_tool_call_status",
            "kanban_list",
            "skill_view",
        ]
    }
    assert allowed_tools(config.get) == DEFAULT_TOOLS | {
        "mcp__repo__read_file",
        "mcp__repo__search_files",
        "private_tool_call_status",
        "kanban_list",
    }


def test_config_read_error_denies_all_tools():
    def get_config(key, default):
        if key == "extra_allowed_tools":
            raise ValueError("malformed settings")
        return default

    assert allowed_tools(get_config) == frozenset()
