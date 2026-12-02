"""Name-based policy for Ask Mode, not a sandbox or a read-only guarantee.

An extra name is an operator assertion that the registered tool is safe for
Ask Mode. Review its implementation and permissions before opting in; names
and schemas do not establish what a private, plugin, or MCP tool can do.
"""

import re
from collections.abc import Callable
from typing import Any

_FILE_TOOLS = frozenset({"read_file", "search_files"})
_WEB_TOOLS = frozenset({"web_search", "web_extract"})
_DEFAULT_TOOLS = _FILE_TOOLS | _WEB_TOOLS
# Hermes' provider-compatible function names. Match the registered name as-is.
_TOOL_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")

# Exact-name floor, intentionally independent of any live Hermes registry.
# Sources: Hermes' Built-in Tools Reference, toolsets.py, and the dispatch aliases
# in model_tools.py. Include stable legacy names and known plugin entry points
# with side effects, not guesses about what dynamic tools do from their prefixes.
# https://hermes-agent.nousresearch.com/docs/reference/tools-reference
_NEVER_ALLOW = frozenset(
    {
        # Execution, process control, and delegation.
        "terminal",
        "process_manage",
        "process",
        "execute_code",
        "delegate_task",
        "cronjob_manage",
        "cronjob",
        "computer_use",
        "a2a_call",
        "a2a_orchestrate",
        # Dispatch, discovery, and mode-switching entry points.
        "tool_call",
        "tool_search",
        "tool_describe",
        "hermes_tool_search",
        "plan_mode",
        "skill_view",  # May execute embedded shell when Hermes inline shell is enabled.
        "shell_exec",
        "file_edit",
        "apply_patch",
        "send_email",
        "mnemosyne_remember",
        "mnemosyne_remember_canonical",
        "mnemosyne_remember_media",
        "mnemosyne_shared_remember",
        "mnemosyne_shared_forget",
        "mnemosyne_apply_pending",
        "mnemosyne_batch",
        "mnemosyne_forget",
        "mnemosyne_invalidate",
        "mnemosyne_update",
        "mnemosyne_validate",
        "mnemosyne_sync_push",
        "mnemosyne_sync_pull",
        # Browser drivers (including legacy tools), credentials, and desktop controls.
        "browser_exec",
        "browser_cdp",
        "browser_dialog",
        "browser_vault",
        "browser_navigate",
        "browser_snapshot",
        "browser_click",
        "browser_type",
        "browser_scroll",
        "browser_back",
        "browser_press",
        "browser_console",
        "browser_get_images",
        "browser_vision",
        "browser_import_cookies",
        "desktop_preview",
        "drive_preview",
        "annotate_preview",
        "close_terminal",
        "desktop_project",
        "focus_pane",
        "gui_tour",
        "tour",
        "show_tip",
        "tip",
        "set_theme",
        "setup_beat",
        "react_to_message",
        # Files, persistent state, software/account changes, and artifact creation.
        "write_file",
        "patch",
        "memory",
        "skill_manage",
        "todo_list",
        "todo",
        "manage_connections",
        "manage_catalog",
        "image_generate",
        "text_to_speech",
        "video_generate",
        "xai_video_edit",
        "xai_video_extend",
        "honcho_conclude",
        "voice_gate_vale",
        "security_scan_start",
        "security_scan_cancel",
        "security_scan_checkpoint",
        "security_scan_record_chains",
        "security_scan_record_validations",
        "security_scan_submit_worker_result",
        "security_scan_finalize",
        "mnemosyne_dashboard_config",
        "mnemosyne_dashboard_start",
        "mnemosyne_dashboard_stop",
        # Messaging, device/app actions, and board mutations.
        "send_message",
        "discord",
        "discord_admin",
        "feishu_drive_add_comment",
        "feishu_drive_reply_comment",
        "ha_call_service",
        "spotify_playback",
        "spotify_queue",
        "spotify_library",
        "yb_send_dm",
        "yb_send_sticker",
        "meet_join",
        "meet_leave",
        "meet_say",
        "kanban_attach",
        "kanban_attach_url",
        "kanban_block",
        "kanban_comment",
        "kanban_complete",
        "kanban_create",
        "kanban_heartbeat",
        "kanban_link",
        "kanban_request_changes",
        "kanban_request_review",
        "kanban_unblock",
    }
)


def allowed_tools(get_config: Callable[[str, Any], Any]) -> frozenset[str]:
    """Return allowed names from plugin-relative settings without dispatching tools.

    Missing toggles default on; a present toggle enables its defaults only if it
    is literally ``True``. Ignore non-list extras and invalid entries in a list.
    If settings cannot be read, deny all tools.
    """
    try:
        allow_files = get_config("allow_files", True)
        allow_web = get_config("allow_web", True)
        extras = get_config("extra_allowed_tools", [])
    except Exception:  # noqa: BLE001 - an accessor failure must not reopen tools.
        return frozenset()

    allowed: set[str] = set()
    if allow_files is True:
        allowed.update(_FILE_TOOLS)
    if allow_web is True:
        allowed.update(_WEB_TOOLS)
    if isinstance(extras, list):
        allowed.update(
            name
            for name in extras
            if isinstance(name, str)
            and _TOOL_NAME.fullmatch(name)
            and name not in _DEFAULT_TOOLS
            and name not in _NEVER_ALLOW
        )
    return frozenset(allowed)
