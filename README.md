# Hermes Ask Mode

Ask questions about a codebase without giving the agent permission to edit it, run shell commands, or delegate work through Hermes. Ask Mode requires Hermes Agent 0.23.5 or newer. It does not change your model or disable tools globally. See [supported turns](#supported-turns) before enabling it.

## Install from this checkout

Run these from the checkout for the Hermes profile you want to use. `HERMES_HOME` must point to that profile's home if it is not the default.

```sh
plugin_dir="${HERMES_HOME:-$HOME/.hermes}/plugins"
mkdir -p "$plugin_dir"
ln -s "$PWD" "$plugin_dir/ask-mode"
hermes plugins enable ask-mode --no-allow-tool-override
```

Use a fresh session after enabling, or restart the owning Hermes process if the command does not appear. The plugin has no Python dependencies of its own. Web search and extraction use your existing Hermes web provider.

## Use

| Command | What it does |
| --- | --- |
| `/ask Where are config defaults merged?` | Turn on Ask and submit a question. |
| `/ask on` | Turn on Ask without sending a question. Bare `/ask` does the same. |
| `/ask status` | Show whether Ask is on and what the policy permits. |
| `/ask off` | Return new turns to the session's usual permissions. Already-running Ask turns and queued `/ask <question>` requests stay read-only. |

Use `/a` (ask) or `/am` (ask mode) in place of `/ask on`. Use `/w` (write) or `/wm` (write mode) in place of `/ask off`. The shortcuts take no arguments. The write shortcuts only turn Ask off; they do not grant permissions beyond the session's usual settings.

Follow-up messages stay in Ask mode. A new session starts with Ask off. Ask uses the current project as its starting point and asks the model to cite `path:line` and link web sources. It does not generate or approve implementation plans. If you use Plan Mode in the same session, both plugins' restrictions apply; turn off Ask before implementing.

Desktop, TUI, and messaging hosts may require consent to submit the text following `/ask`. If Hermes cannot accept the submission, Ask stays on and tells you to send the question as your next message. Acceptance means Hermes scheduled the submission, not that it delivered it. If you get no reply and the session is idle, send the question as a regular message. To grant consent where required:

```sh
hermes config set plugins.entries.ask-mode.allow_gateway_injection true
```

## Configure

Use **Settings → Plugins → Ask Mode** in Hermes Desktop, run `hermes plugins config ask-mode` in a terminal, or set the equivalent profile configuration:

```yaml
plugins:
  entries:
    ask-mode:
      settings:
        allow_files: true         # read_file, search_files
        allow_web: true           # web_search, web_extract
        extra_allowed_tools: []   # advanced, exact names only
```

`/ask status` shows what the policy permits. It does not install tools or enable a toolset the session has disabled. Leave `extra_allowed_tools` empty unless you have verified that the tool is read-only for every input. To opt in to an already-registered read-only MCP tool, use its exact Hermes-facing name. Ask does not accept wildcards. The extra list cannot restore a disabled built-in category, and known execution, edit, delegation, and mutation tools stay blocked.

## What read-only means here

Ask applies its allowlist to tool calls that go through Hermes' `pre_tool_call` hook. The model may still see a blocked tool's schema, but the blocked call does not reach the tool handler or its approval prompt. Ask does not restrict terminal actions you start yourself, other sessions, detached `/background` and `/btw` runs, or operations that run outside that hook.

Ask does not sandbox file paths or stop data from leaving Hermes. File tools keep their normal access, including outside the project. Do not rely on Ask to contain untrusted code, malicious plugins, or a host administrator.

## Supported turns

Use Ask for text turns in an in-process plugin host (`plugins.isolation: in_process`) with one of these Hermes transports: `chat_completions`, `anthropic_messages`, or `codex_responses`. Ask does not support Bedrock (`bedrock_converse`), isolated plugin hosts, voice routing, or native Codex app-server. For Codex, use `/codex-runtime auto` and a session on the standard Hermes runtime.

Ask tries to refuse turns whose runtime it cannot verify. That check runs in Hermes' `pre_llm_call` hook, which Hermes can skip if it times out. It is not a guarantee against a turn running outside the Hermes tool loop. Confirm you are using a supported runtime before relying on Ask. See the [upstream hook request draft](docs/catalog-submission.md#upstream-hook-request-draft).

## Data access and network use

- Ask opens the active profile's `state.db` read-only to look up the session's compaction lineage. It stores an on/off flag in profile-scoped plugin state, keyed by a hash of the session's lineage root. It does not store question text in plugin state.
- Inline `/ask` submits the question text to the current session through Hermes. Hermes can include the question and tool results in its normal transcript and model requests. If allowed, Hermes' existing web tools can send queries and URLs to the configured web backend.
- The plugin does not make its own network calls, collect telemetry, read credentials, run shell commands, or start background processes.

## Development

```sh
python3 -m pytest -q
hermes plugins validate . --install-deps
hermes plugins doctor --ci .
```

The unit tests require `pytest`, not Hermes or credentials. To include the host integration test, supply a Hermes source tree and the Python interpreter from its provisioned environment:

```sh
HERMES_TEST_SOURCE=/path/to/hermes-agent \
HERMES_TEST_PYTHON=/path/to/hermes-runtime/bin/python \
  python3 -m pytest -q
```

The integration test uses an isolated `HERMES_HOME`. It exercises Desktop/TUI command routing and Hermes tool dispatch without opening the GUI or calling a model or web provider. Tested with Hermes 0.23.5.

## Design references

- [Zed Agent profiles](https://zed.dev/docs/ai/agent-profiles), [Zed's built-in settings](https://github.com/zed-industries/zed/blob/main/assets/settings/default.json), and [Zed Tool Permissions](https://zed.dev/docs/ai/tool-permissions): profile-scoped tool availability is separate from permission enforcement.
- [Hermes Plan Mode](https://github.com/100yenadmin/hermes-plan-mode): slash-command and plugin settings conventions; Ask has no plan file or approval phase.
- [Hermes plugin API](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins): plugin manifest, command registration, and tool and turn hooks.

## License

[MIT](LICENSE).
