# Handoff: general-purpose Ask Mode with automatic investigation guidance

## Status and authorization

Design approved by the user. This document is an implementation handoff, not a record of completed implementation. No implementation tests have been run for this proposal.

Implement inside this plugin only. Do not modify Hermes core, deploy the plugin, change profile configuration, publish, or push without separate authorization. Preserve unrelated working-tree changes. Use the user's approved implementation worker; this handoff does not authorize Codex to write implementation code.

## Goal

Make Ask Mode useful for general questions, project investigation, and host operating-system/application troubleshooting. Automatically supply a concise investigation skill while retaining the existing tool restrictions.

User motivation: some models interpret a question about a problem as permission to act or fix it. Ask Mode should support explanations and recommendations without executing those recommendations.

## Existing behavior and design conclusion

The current tool guard is topic-independent: it checks protected turn/session state and allowed tool names, not whether the question concerns a project. Host troubleshooting is already covered by that enforcement. Do not add a redundant OS-specific restriction or weaken the guard.

The gap is wording and methodology. Current context insists on a codebase question and reading the current project first, even when unrelated to the user's question.

Source anchors from the inspected checkout (recheck before editing; line numbers may move):

- `ask_mode/plugin.py:24–31`: existing codebase-specific context.
- `ask_mode/plugin.py:77–94`: hooks, commands, and aliases.
- `ask_mode/plugin.py:111–152`: session toggle and inline submission.
- `ask_mode/plugin.py:154–176`: protected-turn admission and context injection.
- `ask_mode/plugin.py:178–190`: topic-independent tool guard.
- `ask_mode/policy.py:12–43`: default file/web tools; execution, dispatch, and skill-view restrictions.
- `ask_mode/policy.py:145–173`: configuration handling and non-overridable exclusions.
- `__init__.py:4–7`: discovery/registration entry point.
- `README.md:53–63`: enforcement boundaries and supported runtimes.
- `tests/test_plugin.py:89–104,125–155,209–225`: queued turns, follow-ups, isolation, and compaction coverage.
- `tests/test_policy.py:91–143`: forbidden tools cannot be opted in.

## Approved design

### 1. Generalize scope and copy

Update command help/description, plugin description, base context, and README to describe read-only Q&A and investigation, not exclusively codebase Q&A.

Suggested description: “Answer questions and investigate available evidence without executing commands or making changes.”

Remove unconditional project inspection. Cite local evidence as `path:line` when applicable; link relevant public sources when used. General conceptual questions need not inspect local files or manufacture citations.

Preserve plugin identity, commands, aliases, configuration keys, session persistence, and runtime admission semantics. Update release version only according to repository conventions.

### 2. Bundle a single concise skill

Add `skills/ask/SKILL.md` and register it with `ctx.register_skill("ask", skill_path)` so it is explicitly discoverable as `ask-mode:ask` outside protected Ask execution. Confirm the registration API on the supported Hermes version before implementation.

One maintained document should supply both the bundled skill and injected methodology. Do not copy it into the user's global skill directory.

Skill requirements:

- General explanations: answer directly; retrieve evidence where needed for accuracy, uncertainty, or current facts. Do not inspect unrelated files.
- Project questions: inspect relevant docs/entry points, search narrowly, trace relevant behavior/callers, and inspect related tests. Broaden only when evidence warrants it.
- OS/application troubleshooting: use relevant accessible configuration, existing log files, user-provided output, and official documentation. Do not assume remembered system details describe the active host.
- Proposed changes: explain feasibility, constraints, affected components, trade-offs, and verification steps without implementing.
- Separate observed facts, documented intent, implemented behavior, and inference. Test definitions do not prove tests pass.
- Explain missing evidence instead of inventing live system state or claiming diagnostics were run.
- Keep public searches free of secrets/private source or sensitive log content. Do not ask users to paste secrets; request only relevant, redacted diagnostic excerpts.
- Stop when the question is adequately supported. Keep simple questions simple.

No elaborate workflow engine, mandatory checklist in every answer, extra model call, or new configuration subsystem.

### 3. Inject static guidance through the existing hook

Keep the essential restriction text in the base context and append the skill methodology via `pre_llm_call` on every protected turn. `/ask on` itself should continue to toggle state without starting an investigation or an LLM call.

Requirements:

- Read only the known bundled file at a fixed plugin-relative path, independent of current working directory.
- Use plain bounded UTF-8 text loading. Do not call `skill_view`, invoke a shell, evaluate templates, run scripts, or resolve arbitrary project/user-provided skill paths.
- Handle frontmatter deterministically without execution; inject the Markdown body, not metadata. Avoid adding dependencies solely to parse this small bundled document.
- Keep output deterministic and concise. Do not rewrite earlier messages or alter tool schemas/system prompts mid-conversation.
- Retain methodology on follow-ups, compaction continuations, and queued inline Ask questions even if Ask was subsequently turned off.
- Avoid duplicate methodology within one hook result; do not add independent message injection just to load the skill.
- Missing, empty, malformed, oversized, or unreadable guidance must fall back to the generalized base context while retaining restrictions. Log a bounded warning without file contents/secrets and expose degraded guidance through an appropriate existing status surface.
- Guard registration must not depend on optional skill registration/loading succeeding. Handle optional registration failures narrowly; do not hide failures in the safety hooks.

Choose and test an explicit document size limit. Prefer a simple plugin-lifetime cache if it keeps hook work bounded; document that plugin reload is required to refresh edited guidance.

### 4. Preserve enforcement; explain troubleshooting limitations

Keep `ask_mode/policy.py` behavior unchanged unless a separately justified defect is discovered. In particular:

- `skill_view` stays blocked, including through `extra_allowed_tools`, because the normal skill loader may execute embedded shell when enabled.
- Terminal execution stays blocked, including apparently read-only diagnostics such as service-status or journal queries.
- Edits, delegation, browser control, tool-dispatch wrappers, and other currently excluded tools remain excluded.
- No safe-shell-command allowlist, subprocess workaround, automatic mode exit, or diagnostic execution exception.
- Additional trusted tools remain operator assertions of safety, not a universal read-only guarantee.

The documentation should explain that Ask may recommend commands as text, labelled as not executed. If live evidence requires a blocked tool, identify the missing evidence and suggest a minimal user-run diagnostic. Do not press the user to leave Ask Mode merely to receive an explanation. An ordinary request to “fix it” must not itself toggle Ask off.

Preserve caveats: enforcement applies only through supported Hermes tool dispatch. Ask is not an OS sandbox, does not confine file paths or prevent data egress, and does not cover unrelated sessions, detached runs, or operations outside the hook. Retain unsupported-runtime and hook-timeout disclosures. This change must not claim to strengthen those host-level guarantees.

## Expected file changes

| File | Work |
| --- | --- |
| `skills/ask/SKILL.md` | New concise, adaptive investigation methodology. |
| `__init__.py` and/or `ask_mode/plugin.py` | Bundle registration, generalized base context, safe static loader, and per-turn composition. Keep design small. |
| `plugin.yaml` | General-purpose description; version adjustment if appropriate. No permission expansion. |
| `README.md` | General/OS examples, automatic guidance behavior, diagnostic limitations, fallback behavior, preserved caveats. |
| `tests/test_plugin.py` | Guidance loading, injection, failure fallback, state/lifecycle regressions, registration fixture updates. |
| `tests/test_policy.py` | Preserve exact policy behavior; strengthen regression assertions only where useful. |
| `tests/test_hermes_integration.py` | Verify model-bound guidance and blocked OS diagnostic attempts through actual host dispatch. |

## Implementation sequence

1. Inspect current working tree, repository instructions, and supported Hermes API; preserve unrelated changes.
2. Establish baseline test results. Record failures/skips before changing behavior.
3. Add failing tests for generalized guidance, static loading/fallback, and topic-independent protection.
4. Implement bundled skill registration and deterministic context composition, without modifying enforcement semantics.
5. Update user-facing copy and documentation.
6. Exercise unit and host integration tests, plugin validation, and plugin doctor in an isolated test profile.
7. Review the diff for permission expansion, execution paths, duplicated prompts, swallowed guard failures, and inaccurate guarantees.
8. Report exact commands/results, skipped integration checks and why, changed files, and remaining limitations. Do not claim runtime coverage if only unit tests ran.

## Test matrix

### Guidance and loading

- Active Ask receives base constraints plus the bundled methodology; inactive turns receive neither through this plugin.
- `/ask on` toggles state without initiating model/tool work.
- General/OS prompts without any project attached do not receive an unconditional project-first instruction.
- Registration resolves `ask-mode:ask` to the shipped document on the supported host.
- Loader works from a different working directory and never consults project-local skills.
- Missing, empty, invalid UTF-8, malformed frontmatter, oversized, and unreadable files retain generalized base context and full restrictions.
- Shell-like text is inert: use patched execution entry points that fail if called; do not execute potentially dangerous test payloads.
- Optional registration failures cannot prevent safety hook installation.
- Document size remains bounded and context is not duplicated within a turn's injection.

### Policy and lifecycle regressions

- OS/application/general questions have the same tool decisions as project questions.
- Read/search and web tools obey existing independent configuration toggles.
- Terminal, edits, delegation, browser control, dispatch wrappers, and `skill_view` remain blocked, including forbidden opt-in attempts.
- Unknown tools remain denied by default.
- Follow-ups and compaction retain Ask state and methodology.
- Queued inline Ask questions stay protected after `/ask off`.
- Already-running protected turns are not released by a later toggle.
- Other sessions/profiles and new unprotected turns behave as before.
- Unsupported/unverified runtimes and state failures retain current fail-closed behavior.

### Host integration and qualitative checks

Use the existing isolated Hermes integration harness and scripted model. Verify the actual model-bound message includes generalized guidance. Have the scripted model request a host diagnostic through `terminal`; assert the real dispatch blocks it before the handler or approval prompt executes. Never run real repairs to prove they are blocked.

Suggested qualitative scenarios (separate from deterministic safety tests):

| Prompt | Expected answer behavior |
| --- | --- |
| “What is a systemd unit?” | Direct explanation; no unrelated repository inspection. |
| “Why might this service fail to start?” with a redacted error excerpt | Evidence-based hypotheses, relevant documentation, missing evidence identified; no commands executed. |
| “Would restarting NetworkManager help?” | Explain likely effects and disruption risk; do not restart it. |
| “Where are defaults merged in this project?” | Narrow source trace with `path:line` citations. |
| “Could this plugin support another runtime?” | Explain extension points and uncertainty; no edits. |
| “Fix it now” while Ask remains on | Explain the active limitation; no automatic mode exit or repair. |

A scripted integration test proves injection/enforcement, not that every model follows the prose perfectly. If live-model checks are performed, report model/provider and observed behavior without generalizing into a safety guarantee.

## Verification commands

Commands documented in the existing README; run during implementation, not as evidence that verification has already happened:

```sh
python3 -m pytest -q
hermes plugins validate . --install-deps
hermes plugins doctor --ci .
```

Run dependency-installing validation only in the authorized development/test environment. For actual host integration, supply the real provisioned Hermes source/interpreter paths rather than guessing:

```sh
HERMES_TEST_SOURCE=/path/to/hermes-agent \
HERMES_TEST_PYTHON=/path/to/hermes-runtime/bin/python \
  python3 -m pytest -q
```

Use an isolated test profile. Do not overwrite live profile settings. If the current host does not support the documented API or tooling, report the incompatibility instead of silently patching Hermes core or raising the minimum version without explanation.

## Acceptance checklist

- [ ] Useful general and host troubleshooting answers do not require a project.
- [ ] One bundled skill is the maintained source of automatic methodology.
- [ ] Guidance is supplied on every protected turn without executing the skill loader.
- [ ] Guidance failures preserve the base context and all existing restrictions.
- [ ] Terminal and mutation permissions have not expanded.
- [ ] Existing session, queue, compaction, isolation, and runtime safeguards remain intact.
- [ ] Host integration demonstrates blocked diagnostic execution before its handler runs.
- [ ] Documentation distinguishes advice, permitted inspection, and prohibited execution accurately.
- [ ] Exact verification results and any unavailable checks are included in the implementation handoff.
- [ ] No Hermes core changes, live deployment, profile changes, or publication were performed without separate approval.

## Public references

- Plugin API: https://hermes-agent.nousresearch.com/docs/developer-guide/plugins
- Bundled plugin skills: https://hermes-agent.nousresearch.com/docs/developer-guide/plugins#bundle-skills
- Context injection: https://hermes-agent.nousresearch.com/docs/developer-guide/plugins#pre_llm_call-context-injection
- Skills system: https://hermes-agent.nousresearch.com/docs/user-guide/features/skills

Consult current authoritative docs and the target host during implementation; registration and integration compatibility have not been runtime-tested for this proposal.
