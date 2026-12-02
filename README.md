# Hermes Ask Mode

Ask questions about a codebase without giving the agent permission to edit it, run shell commands, or delegate work. Ask Mode is a Hermes Agent plugin for the standard Hermes tool runtime (Hermes 0.23.5 or newer). It does not change your model or globally disable tools.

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

Desktop, TUI, and messaging hosts may require consent to queue the text following `/ask`. If inline submission is unavailable, Ask stays on and tells you to send the question as the next message. To allow inline submission on a host that requires this consent:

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

- Ask checks the allowlist before Hermes runs a tool. The model may still see the tool's schema, but a blocked call never reaches the approval prompt.
- Ask does not sandbox file paths. Hermes keeps its normal file access, including outside the project. Model requests can contain file content, and web search and fetch can send queries and URLs to the configured backend. Hermes and its providers may still write routine state, logs, caches, or transcripts. Do not use Ask as a data-egress control.
- Use Ask with ordinary text turns and an in-process plugin host (`plugins.isolation: in_process`). Native Codex app-server tools run outside the Hermes tool hook. Switch to `/codex-runtime auto` or select a standard-runtime model before asking. Ask refuses a turn if its hook cannot verify the live runtime. Ask does not support native voice routing.
- Ask does not cover terminal actions you start yourself, other sessions, or detached `/background` and `/btw` runs. It cannot restrict tools or other operations that providers run outside Hermes' hook. The restriction depends on Hermes loading the plugin and running its hooks. Do not rely on Ask to contain untrusted code, malicious plugins, or a host administrator.

## Development

```sh
python3 -m pytest -q
hermes plugins validate .
hermes plugins doctor .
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
