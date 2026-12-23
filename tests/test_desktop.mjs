// SDK-contract tests: no Desktop app, credentials, browser, or network required.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const PREFIX = '[Ask Mode: read-only question]\n';

async function fixture({
  sid = 'session-a',
  enabled = false,
  backendEnabled = true,
  backendVersion = '0.2.0',
  queryError = false,
  sdkOverrides = {},
} = {}) {
  const contributions = [];
  const calls = [];
  const notices = [];
  const queryOps = [];
  const cache = new Map();
  const atom = initial => ({ value: initial, get() { return this.value; }, set(v) { this.value = v; } });
  const owner = { connectionId: 'local', profile: 'default' };
  const state = { focusedSessionId: atom(sid), focusedStoredSessionId: atom(sid), focusedSessionOwner: atom(owner) };
  let mode = enabled;
  const route = { ...owner, targetProfile: 'default', mode: 'local' };
  const host = {
    state,
    profileRoutes: async () => [route],
    requestProfile: async (target, method, params) => {
      calls.push({ target, method, params });
      assert.equal(target.connectionId, 'local');
      if (method === 'plugins.list') return { plugins: [{ name: 'ask-mode', enabled: backendEnabled, version: backendVersion }] };
      assert.equal(method, 'slash.exec');
      assert.equal(params.session_id, sid);
      if (params.command === 'ask') mode = !mode;
      if (params.command === 'ask on') mode = true;
      return { output: `Ask mode is ${mode ? 'on' : 'off'} for this session. Desktop protocol: 1.` };
    },
    notify: value => notices.push(value),
  };
  const queryClient = {
    cancelQueries: async options => { queryOps.push({ op: 'cancel', key: options.queryKey }); },
    setQueryData: (key, value) => {
      queryOps.push({ op: 'set', key, value });
      cache.set(JSON.stringify(key), value);
    },
    invalidateQueries: async () => { queryOps.push({ op: 'invalidate' }); },
  };
  const sdk = {
    host, atom, useValue: a => a.get(), queryClient,
    useQuery: options => ({
      data: cache.has(JSON.stringify(options.queryKey)) ? cache.get(JSON.stringify(options.queryKey)) : (sid ? mode : undefined),
      isError: queryError,
      isFetching: false,
      refetch: async () => ({ data: await options.queryFn() }),
    }),
    Button: 'button',
    COMPOSER_AREAS: { leading: 'composer.leading', middleware: 'composer.middleware' },
    ...sdkOverrides,
  };
  const context = vm.createContext({ console });
  const synthetic = (name, exports) => new vm.SyntheticModule(Object.keys(exports), function () {
    for (const [key, value] of Object.entries(exports)) this.setExport(key, value);
  }, { context, identifier: name });
  const source = await readFile(new URL('../desktop/plugin.js', import.meta.url), 'utf8');
  const plugin = new vm.SourceTextModule(source, { context });
  await plugin.link(name => {
    if (name === '@hermes/plugin-sdk') return synthetic(name, sdk);
    if (name === 'react/jsx-runtime') return synthetic(name, { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }) });
    if (name === 'react') return synthetic(name, { useState: initial => [typeof initial === 'function' ? initial() : initial, () => {}], useEffect: effect => effect() });
    throw new Error(`Unsupported import: ${name}`);
  });
  await plugin.evaluate();
  plugin.namespace.default.register({ register: c => contributions.push(c) });
  return {
    calls, notices, queryOps, state, cache, queryClient, contributions, host,
    get mode() { return mode; },
    middleware: contributions.find(c => c.area === 'composer.middleware')?.data.handler,
    render: () => {
      const element = contributions.find(c => c.area === 'composer.leading').render();
      return typeof element.type === 'function' ? element.type(element.props) : element;
    },
  };
}

test('control commands and ordinary action prompts pass through untouched', async () => {
  const f = await fixture();
  for (const text of ['/ask', '/ask on', '/ask off', '/ask status', '/ask help', '/ask --help', '/other text', 'Fix the bug']) {
    const draft = { text, attachments: [] };
    assert.equal(await f.middleware(draft), draft);
  }
  assert.equal(f.calls.length, 0);
});

test('an RPC failure cancels inline send instead of falling through unprotected', async () => {
  const f = await fixture();
  f.host.requestProfile = async () => { throw new Error('offline'); };
  assert.equal(await f.middleware({ text: '/ask how does this work' }), null);
  assert.equal(f.notices.length, 1);
});

test('focus changing during admission cancels rather than sending into another chat', async () => {
  const f = await fixture();
  const request = f.host.requestProfile;
  f.host.requestProfile = async (...args) => {
    const result = await request(...args);
    f.state.focusedSessionId.set('session-b');
    return result;
  };
  assert.equal(await f.middleware({ text: '/ask how does this work' }), null);
  assert.ok(f.calls.every(call => call.params.session_id === 'session-a'));
});

test('an ambiguous owner is refused instead of choosing an arbitrary gateway', async () => {
  const f = await fixture();
  const [route] = await f.host.profileRoutes();
  f.host.profileRoutes = async () => [route, { ...route, targetProfile: 'other' }];
  assert.equal(await f.middleware({ text: '/ask how does this work' }), null);
  assert.equal(f.calls.length, 0);
});

test('loading stored chats are not misidentified as fresh drafts', async () => {
  const f = await fixture({ sid: null });
  f.state.focusedStoredSessionId.set('stored-but-not-connected');
  const button = f.render();
  assert.equal(button.props.disabled, true);
  assert.equal(button.props.children.props['data-ask-icon'], 'circle-unavailable');
  assert.equal(await f.middleware({ text: '/ask how does this work' }), null);
});

test('disconnected or errored chats render a distinct unavailable icon', async () => {
  const f = await fixture({ enabled: true, queryError: true });
  const button = f.render();
  assert.equal(button.props.disabled, true);
  assert.equal(button.props['aria-pressed'], false);
  assert.equal(button.props.children.props['data-ask-icon'], 'circle-unavailable');
});

test('first-chat questions accept newer compatible backend versions and reject older or prerelease ones', async () => {
  for (const version of ['0.2.0', '0.2.1', '0.3.0', '1.0.0']) {
    const f = await fixture({ sid: null, backendVersion: version });
    const result = await f.middleware({ text: '/ask how does this work' });
    assert.equal(result?.text, '[Ask Mode: start read-only session]\nhow does this work');
  }
  for (const version of ['0.1.0', '0.2.0-rc.1', 'invalid', '']) {
    const f = await fixture({ sid: null, backendVersion: version });
    assert.equal(await f.middleware({ text: '/ask how does this work' }), null);
    assert.equal(f.notices.length, 1);
  }
});

test('toggle and inline submission cancel in-flight status polls before updating query cache', async () => {
  const f = await fixture();
  await f.render().props.onClick();
  assert.deepEqual(f.queryOps.map(entry => entry.op), ['cancel', 'set']);
  f.queryOps.length = 0;
  await f.middleware({ text: '/ask how does this work' });
  assert.deepEqual(f.queryOps.map(entry => entry.op), ['cancel', 'set']);
});

test('missing Desktop SDK surfaces warn and skip registration instead of crashing', async () => {
  const f = await fixture({ sdkOverrides: { COMPOSER_AREAS: {} } });
  assert.equal(f.contributions.length, 0);
  assert.equal(f.notices.length, 1);
  assert.equal(f.notices[0].kind, 'warning');
});

test('fresh-draft selection is cleared after its session is created', async () => {
  const f = await fixture({ sid: null });
  await f.render().props.onClick();
  f.state.focusedSessionId.set('new-session');
  f.state.focusedStoredSessionId.set('new-session');
  f.render();
  f.state.focusedSessionId.set(null);
  f.state.focusedStoredSessionId.set(null);
  assert.equal(f.render().props['aria-pressed'], false);
});

test('first-chat questions fail closed if the agent half is off or too old', async () => {
  for (const options of [{ backendEnabled: false }, { backendVersion: '0.1.0' }]) {
    const f = await fixture({ sid: null, ...options });
    assert.equal(await f.middleware({ text: '/ask how does this work' }), null);
    assert.equal(f.notices.length, 1);
  }
});

test('the chip also protects the first ordinary message in a fresh chat', async () => {
  const f = await fixture({ sid: null });
  assert.equal(f.render().props.disabled, false);
  await f.render().props.onClick();
  assert.equal(f.render().props['aria-pressed'], true);
  const result = await f.middleware({ text: 'What is a mutex?' });
  assert.equal(result.text, '[Ask Mode: start read-only session]\nWhat is a mutex?');
  await f.render().props.onClick();
  assert.equal(f.render().props['aria-pressed'], false);
  assert.equal(f.calls.length, 1);
  assert.equal(f.calls[0].method, 'plugins.list');
});

test('a first inline question can create a protected chat without injection consent', async () => {
  const f = await fixture({ sid: null });
  const result = await f.middleware({ text: '/ask how does this work' });
  assert.equal(result?.text, '[Ask Mode: start read-only session]\nhow does this work');
  assert.equal(f.calls.length, 1);
  assert.equal(f.calls[0].method, 'plugins.list');
});

test('the leading chip toggles verified backend state and both circular icons', async () => {
  const f = await fixture();
  let button = f.render();
  assert.equal(button.type, 'button');
  assert.equal(button.props['aria-pressed'], false);
  assert.match(button.props.title, /off/);
  assert.equal(button.props.children.props['data-ask-icon'], 'circle-pen');
  await button.props.onClick();
  assert.equal(f.mode, true);
  button = f.render();
  assert.equal(button.props['aria-pressed'], true);
  assert.equal(button.props.children.props['data-ask-icon'], 'circle-question');
  await button.props.onClick();
  assert.equal(f.mode, false);
  assert.deepEqual(f.calls.map(call => call.params.command), ['ask', 'ask status', 'ask', 'ask status']);
});

test('rapid repeated clicks cannot toggle twice before React rerenders', async () => {
  const f = await fixture();
  const click = f.render().props.onClick;
  await Promise.all([click(), click()]);
  assert.equal(f.mode, true);
  assert.equal(f.calls.filter(call => call.params.command === 'ask').length, 1);
});

test('inline /ask uses the original send, preserving attachments', async () => {
  const f = await fixture();
  const attachments = [{ path: '/example.txt', name: 'example.txt' }];
  const result = await f.middleware({ text: '/ask how does this work', attachments });
  assert.equal(result.text, PREFIX + 'how does this work');
  assert.equal(result.attachments, attachments);
  assert.equal(f.mode, true);
  assert.deepEqual(f.calls.map(call => call.params.command), ['ask on', 'ask status']);
  assert.equal(f.calls.some(call => call.method === 'session.send'), false);
});
