# Ask guidance implementation and verification

## Status

Implemented in the working tree from [the approved design handoff](ask-guidance-handoff.md). The original handoff is preserved as the design record; this document records implementation evidence. No deployment, live profile configuration changes, Hermes core edits, commits, pushes, or publication were performed. Version remains 0.1.0 because this is an unreleased checkout change, not a release cut.

## Changes

- `skills/ask/SKILL.md`: one adaptive methodology for general explanations, project investigation, OS/application troubleshooting, and proposed changes; privacy, evidence, uncertainty, and non-execution guidance.
- `ask_mode/plugin.py`: generalized base context and slash-command description; fixed plugin-relative static guidance loading; optional `ask-mode:ask` registration with its description taken from the bundled document; per-protected-turn context composition; guidance and discovery status.
- `plugin.yaml`: broadened description only. No permission, compatibility-floor, configuration-key, command, or identity changes.
- `README.md`: broader examples, guidance loading/cache/fallback behavior, troubleshooting limitations, and accurate host-test coverage.
- `tests/test_plugin.py`: injection, fallback, bounded reads, caching, working-directory independence, inert shell/template-looking text, registration failures, and lifecycle/policy regressions.
- `tests/test_hermes_integration.py`: actual bundled skill resolution/description, model-bound methodology, and real dispatch rejection of an attempted terminal diagnostic before handler/approval execution.

`ask_mode/policy.py`, `tests/test_policy.py`, and the discovery entry point are unchanged. The untracked original handoff existed before implementation and was not replaced.

## Loader decisions

The loader reads at most 8,193 bytes to accept a document of at most 8,192 bytes, including frontmatter. It strictly decodes UTF-8, normalizes CRLF to LF, accepts the documented two-plain-scalar frontmatter subset, and injects only the nonempty Markdown body. It does not implement a general YAML parser, evaluate templates, run inline shell, invoke `skill_view`, or resolve project/user skill paths. There are no new production dependencies.

The body, description, and composed context are cached per plugin instance. Editing or repairing guidance requires reloading the plugin or restarting its owning process. Expected file/format failures return base context only and issue a bounded warning without file contents, paths, or raw exceptions. `/ask status` exposes degraded guidance separately from optional skill discovery. Only optional skill registration is caught independently; safety-hook registration errors are not hidden.

The installed host's `ctx.register_skill(name, path, description=...)` API was checked in `hermes_cli/plugins_content.py`. Its registry does not infer the progressive-disclosure description from the path, so the plugin explicitly supplies the description loaded from the same document. Host integration verifies this metadata as well as the actual skill path.

## Test environment and exact commands

The shell's managed Python has the provisioned Hermes dependencies but no pytest. A scratch-only test environment was created with system-site-packages; pytest and Ruff were installed there, without changing the live runtime:

```sh
uv venv --system-site-packages --python "$(command -v python3)" \
  /home/erick/.hermes/cache/scratch/ask-mode-test-env
uv pip install --python /home/erick/.hermes/cache/scratch/ask-mode-test-env/bin/python pytest ruff
```

The actual setup installed pytest first and Ruff later; the combined install above reproduces the resulting test environment. All following commands ran from this repository. For readability, define the exact paths used:

```sh
TEST_ENV=/home/erick/.hermes/cache/scratch/ask-mode-test-env
SOURCE=/home/erick/.hermes/installs/618af23db65255f1/environments/982f87a1882c49929a18c63edf9f720a/workspace
RUNTIME=/home/erick/.hermes/installs/618af23db65255f1/environments/982f87a1882c49929a18c63edf9f720a/venv/bin/python3
VALIDATION_HOME=/home/erick/.hermes/cache/scratch/ask-mode-validation
```

Baseline, before behavior changes:

- `$TEST_ENV/bin/python -m pytest -q`: **49 passed, 2 skipped** (host paths not supplied).
- `HERMES_TEST_SOURCE="$SOURCE" HERMES_TEST_PYTHON="$RUNTIME" $TEST_ENV/bin/python -m pytest -q --basetemp=/home/erick/.hermes/cache/scratch/ask-mode-baseline`: **51 passed**.

Test-first cycles observed failures before implementing bundled registration/injection, fallback handling, optional registration handling, and bundled discovery metadata. Additional characterization/regression tests exercise the unchanged enforcement and lifecycle behavior.

Final verification:

```sh
HERMES_TEST_SOURCE="$SOURCE" HERMES_TEST_PYTHON="$RUNTIME" \
  "$TEST_ENV/bin/python" -m pytest -q \
  --basetemp=/home/erick/.hermes/cache/scratch/ask-mode-final-tests
# 75 passed in 14.68s; no skips

HERMES_HOME="$VALIDATION_HOME" hermes plugins validate . --install-deps
# Validation passed; security scan safe; no runtime rebinds or core overrides

HERMES_HOME="$VALIDATION_HOME" hermes plugins doctor --ci .
# Runtime discovery, manifest parsing, import, registration passed;
# 0 model tools and 4 hooks registered

"$TEST_ENV/bin/ruff" check --isolated --select E4,E7,E9,F,I ask_mode tests
# All checks passed

"$TEST_ENV/bin/ruff" format --isolated --check \
  ask_mode/plugin.py tests/test_plugin.py tests/test_hermes_integration.py
# 3 files already formatted

git diff --check
# Exit 0

git diff --exit-code -- ask_mode/policy.py __init__.py tests/test_policy.py
# Exit 0; unchanged
```

The broad, unqualified Ruff invocation reports `N999` for the pre-existing hyphenated repository/package name (`hermes-ask-mode`). New import findings were corrected; the final explicit lint selection above avoids renaming the repository to satisfy an unrelated naming rule.

The host reports Hermes Agent v0.23.5, Python 3.14.9, OpenAI SDK 2.54.0. Tests use the provisioned workspace/interpreter paths above rather than assuming a source checkout at the display-only install-directory path.

## Acceptance evidence

| Criterion | Evidence |
| --- | --- |
| General and OS questions do not require a project | Generalized base/skill text; subject-parameterized tests; OS question sent from an isolated empty workspace to the scripted model. |
| One bundled skill supplies methodology | Static loader and actual host skill path/description assertions. |
| Every protected turn receives static guidance | Follow-up, compaction, queued-inline-after-off, and running-turn assertions; model-bound body appears once with no frontmatter. |
| Guidance failure retains restrictions | Missing, empty, invalid UTF-8, malformed/unclosed/missing frontmatter, empty body, oversized and permission-error tests; effective tool guard stays blocked. |
| Loading is bounded, deterministic, and inert | Exact size boundary/read-size assertions; lifetime cache and CWD-independence tests; patched execution entry points reject any attempted execution. |
| Optional registration cannot remove guards | Missing API plus OSError/ValueError/RuntimeError registration tests; independent safety-hook failure test. |
| Terminal/mutation permissions did not expand | Policy byte-for-byte unchanged; forbidden opt-in and unknown-tool regressions. |
| Session/runtime safeguards remain | Existing isolation, reset, running/queued turn, compaction, unsupported-runtime and storage-failure tests remain green. |
| Actual diagnostic dispatch blocks before handler/approval | Loopback scripted model attempts `terminal` with `systemctl status ask-fixture.service`; tool result is Ask rejection, registry-dispatch and terminal-approval sentinels are untouched. No diagnostic executes. |
| Documentation distinguishes advice from execution | README and skill label user-run diagnostics not executed and preserve sandbox/egress/runtime/timeout caveats. |
| No deployment or external publication | Only checkout implementation/docs/tests and isolated scratch verification resources were changed. |

## Remaining limitations

- No live-model qualitative checks were run, and no claim is made that every model follows all prose instructions. Scripted integration proves injection and dispatch behavior, not answer quality across providers.
- Ask is still not an OS sandbox, path confinement, or data-egress control. The existing host-hook, supported-runtime, hook-timeout, and unrelated-session/detached-run limitations remain.
- Plugin validation reports the host's generic isolation informational line; this does not certify isolated-plugin-host support. Ask's supported runtime remains the documented in-process Hermes text loop.
- The working tree is intentionally uncommitted and the live plugin has not been installed/reloaded.

## Independent review

Read-only review `ask-guidance-review-1` passed with no security concerns, logic errors, or suggestions. The reviewer inspected tracked changes and the new bundled skill against the design handoff, verified unchanged before/after source hashes, and made no edits. The parent separately verified those same hashes after the review; all matched the frozen snapshot. This review was static: the reviewer did not rerun tests, and the execution evidence above comes from the parent's actual test runs.
