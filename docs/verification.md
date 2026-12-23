# Ask Mode 0.2.0 — verification and compatibility

## Target

- Upstream: `NousResearch/hermes-agent`, main commit `7c1cc32e628aeab9fa72094a5a5854d705143da7`.
- Backend compatibility floor: Hermes 0.23.6, in-process plugin host, standard text transports documented in the README.
- Desktop requires the public `focusedSessionOwner`, `focusedSessionId`, `focusedStoredSessionId`, `profileRoutes`, `requestProfile`, `COMPOSER_AREAS`, React Query, and React SDK surfaces present at that commit. This is not a claim that every historical 0.23.6 Desktop build exposes them.
- `composer.leading` is documented upstream as inline after the attachment menu and mounted after `PortalAttachMenu` in the new UI. `composer.middleware` runs before the parent submit handler; it can transform inline `/ask` into a normal protected prompt without calling the injection API.

## Checks

Run backend/host tests against an isolated, provisioned Hermes source tree:

```sh
HERMES_TEST_SOURCE=/path/to/hermes-agent \
HERMES_TEST_PYTHON=/path/to/provisioned/bin/python \
  python -m pytest -q
node --experimental-vm-modules --test tests/test_desktop.mjs
```

The Python suite includes real host discovery, command dispatch, plugin skill registration, persistent session state, and tool-policy tests. A credential-free loopback scripted model exercises four delivery paths: consented injection, Desktop existing-session submission, Desktop first-message submission, and automatic explanatory-prompt activation. The latter three explicitly disable injection consent. Real admission receipts and transcripts are read back; model-bound context is inspected; write/terminal dispatch and terminal approvals have fail-fast sentinels. No external model or web provider is contacted.

Long-context coverage exercises a real chain of 220 compression segments across the host's bounded lineage windows, including fresh turn IDs, inherited policy, forks/reset boundaries and explicit off. Additional coverage checks repeated protected turns with cached ancestry and externally changed permission state. The cache is bounded to 256 verified non-singleton ancestry keys; on/off permission values are always read live. The pre-existing chunked-lineage repair is preserved. Model obedience to prose is not guaranteed: the tool gate, rather than remembering a summary, enforces the allowlist.

The Node suite is a **mock-SDK contract harness**, not a running Desktop window. It imports the actual shipped ESM and executes its registration, middleware, chip rendering and click handlers. It checks both circular icon variants, on/off read-back, double-click exclusion, first drafts, attachments, command pass-through, disconnected backends, old/disabled agent halves, focus changes and ambiguous gateway ownership. Node may print its expected experimental VM-modules warning.

Catalog gates (use a scratch home, not a user's live profile):

```sh
HERMES_HOME=/path/to/scratch-home hermes plugins validate /path/to/hermes-ask-mode --install-deps
HERMES_HOME=/path/to/scratch-home hermes plugins doctor --ci /path/to/hermes-ask-mode
ruff check --isolated --select E4,E7,E9,F,I ask_mode tests
ruff format --isolated --check ask_mode/plugin.py tests/test_plugin.py tests/test_hermes_integration.py
node --check desktop/plugin.js
node --check tests/test_desktop.mjs
git diff --check
```

Validation must report a safe security scan, no core overrides and an SDK-only Desktop surface. Doctor should register zero model tools and four hooks. The informational plugin-host readiness line does not override the README's in-process-only runtime restriction. Passing validation supports catalog eligibility; admission still requires a public, exact-SHA-pinned commit and human review.

## Recorded results

Latest verification (against the installed Hermes runtime):

- Python & host integration suite (`pytest` with `HERMES_TEST_SOURCE` / `HERMES_TEST_PYTHON`): **116 passed**, no skips.
- Node mock-SDK contract suite (`node --experimental-vm-modules --test tests/test_desktop.mjs`): **16 passed**, no skips.
- Ruff correctness/import checks (`E4,E7,E9,F,I`) and formatting (`ruff format --check`): passed (6 files already formatted).
- JavaScript syntax (`node --check`) and git whitespace (`git diff --check`): passed.
- `hermes plugins validate --install-deps` (isolated scratch `HERMES_HOME`): passed, security scan safe, no core overrides, SDK-only Desktop surface.
- `hermes plugins doctor --ci` (isolated scratch `HERMES_HOME`): passed, zero model tools and four hooks.

Prior live Desktop acceptance against the pinned main commit above (`7c1cc32e628aeab9fa72094a5a5854d705143da7`): **11 scenario checks passed** in one Playwright test (36.1 seconds overall) before the icon-only button refinement (`fb00ce7`) and subsequent review fixes. Capture fresh Desktop UI screenshots against the final catalog-pinned commit SHA for the catalog PR.

## Live Desktop acceptance

The actual Electron Desktop and real Hermes gateway ran in a disposable home with private XDG directories, a private D-Bus session and a headless Wayland session. The only model was a credential-free loopback scripted provider. Both plugin halves were enabled in the disposable instance; the Desktop opt-in was seeded in that instance's local preferences, not in the user's profile.

The final run passed:

1. Chip placement immediately after attachments, circle-pen/circle-question icons, and Space/Enter activation.
2. A fresh chat's chip-selected Ask mode, including actual rejection of a scripted write request.
3. Bare `/ask` toggling off and back on in an existing chat.
4. Inline `/ask <question>` in an existing chat, using the original Send.
5. Inline `/ask <question>` as the first message of a fresh chat.
6. Automatic activation for `Explain why ...`, followed by enforced read-only tools.
7. Independent on/off state while switching between two stored chats.
8. A 760-pixel-wide window: chip remains visible without overlapping the attachment control.
9. Real `/compress`: the old session is sealed with `end_reason=compression`, a child segment is persisted, the chip stays on, and a plain follow-up still receives Ask guidance and has its write request rejected. The generated summary deliberately contains no Ask instructions.
10. A real text attachment submitted with inline `/ask`; the fixture's exact file contents reached the model. Only the native file chooser result was controlled by the harness; attachment reading, serialization, middleware and submission were real.
11. No renderer `pageerror` events.

For protected turns the harness inspected model-bound messages and actual tool error replies, confirmed persisted user messages, and verified that the prohibited target files did not exist. UI screenshots were inspected for normal and narrow layouts. The separate host tests retain handler/approval sentinels and coverage across 220 lineage segments.

The first full run exposed a **test-provider defect**, not an Ask defect: the summarizer's quoted transcript matched a scripted conversation marker, so the fixture returned a tool call instead of a summary. The fixture now recognizes the real summarization system prompt and returns plain summary text. All scenarios passed after that correction; no production plugin changes were needed during acceptance.

Evidence was retained as a downloadable acceptance bundle: scenario results, geometry, compression rows, cleanup receipt, screenshots, final execution log and the exact lab/spec/provider fixture sources. Cleanup confirmed no sandbox-owned processes remained. This is virtual/headless Linux acceptance, not physical-display, macOS or Windows qualification.

The SDK's leading slot and middleware expose focused-chat identity, not a per-slot session argument. The chip explicitly labels its target as the **focused chat**. Do not derive per-slot identity from core DOM selectors; requesting a richer public slot context is the catalog-compliant extension if stronger tile-local semantics are needed.
