import {
  atom, Button, COMPOSER_AREAS, host, queryClient, useQuery, useValue,
} from '@hermes/plugin-sdk';
import { useEffect, useState } from 'react';
import { jsx } from 'react/jsx-runtime';

const INLINE_PREFIX = '[Ask Mode: read-only question]\n';
const START_PREFIX = '[Ask Mode: start read-only session]\n';
const draftModes = atom({});
const toggling = new Set();
const draftKey = owner => JSON.stringify([owner?.connectionId, owner?.profile]);

function focusedTarget() {
  const owner = host.state.focusedSessionOwner.get();
  const sessionId = host.state.focusedSessionId.get();
  if (!owner || !sessionId) return null;
  return { ...owner, sessionId };
}

function sameTarget(target) {
  const current = focusedTarget();
  return current?.sessionId === target.sessionId &&
    current.connectionId === target.connectionId && current.profile === target.profile;
}

function modeKey(target) {
  return ['ask-mode', target?.connectionId, target?.profile, target?.sessionId];
}

async function ownerRoute(target) {
  const routes = await host.profileRoutes();
  const matches = routes.filter(route =>
    route.connectionId === target.connectionId && route.profile === target.profile);
  if (matches.length !== 1) throw new Error('Ask could not resolve this chat owner.');
  return matches[0];
}

async function prepareFresh(draft, owner, text) {
  const route = await ownerRoute(owner);
  const response = await host.requestProfile(route, 'plugins.list', {});
  const backend = response?.plugins?.find(plugin => plugin.name === 'ask-mode');
  const current = host.state.focusedSessionOwner.get();
  if (!backend?.enabled || backend.error || backend.version !== '0.2.0' ||
      host.state.focusedSessionId.get() || host.state.focusedStoredSessionId.get() ||
      current?.profile !== owner.profile || current?.connectionId !== owner.connectionId) {
    throw new Error('Ask requires a matching enabled agent half and the original draft.');
  }
  return { ...draft, text: START_PREFIX + text };
}

async function command(target, text, interactive = false) {
  const route = await ownerRoute(target);
  const response = await host.requestProfile(route, 'slash.exec', {
    session_id: target.sessionId, command: text,
  }, undefined, interactive ? { spawnPriority: 'foreground' } : undefined);
  const match = /^Ask mode is (on|off)\b/.exec(response?.output ?? '');
  if (!match || (text === 'ask status' && !response.output.includes('Desktop protocol: 1.'))) {
    throw new Error('Ask could not verify a compatible session mode.');
  }
  return match[1] === 'on';
}

function modeIcon(enabled) {
  return jsx('svg', {
    width: '100%', height: '100%', viewBox: '0 0 24 24', fill: 'none',
    style: { width: '100%', height: '100%' },
    stroke: 'currentColor', strokeWidth: 1.7, strokeLinecap: 'round',
    strokeLinejoin: 'round', 'aria-hidden': true,
    'data-ask-icon': enabled ? 'circle-question' : 'circle-pen',
    children: [
      jsx('circle', { cx: 12, cy: 12, r: 10 }, 'circle'),
      enabled
        ? jsx('path', { d: 'M9.5 8.8a2.6 2.6 0 0 1 5 .9c0 1.8-2.5 2-2.5 3.8 M12 16.7h.01' }, 'question')
        : jsx('path', { d: 'm8 13.5 6.4-6.4 2.5 2.5-6.4 6.4-3.3.8.8-3.3Z M13 8.5l2.5 2.5' }, 'pen'),
    ],
  });
}

function AskToggle() {
  // Slots use the SDK's focused-chat identity; never read or alter core markup.
  const sessionId = useValue(host.state.focusedSessionId);
  const owner = useValue(host.state.focusedSessionOwner);
  const target = sessionId && owner ? { ...owner, sessionId } : null;
  const storedId = useValue(host.state.focusedStoredSessionId);
  const drafts = useValue(draftModes);
  const fresh = Boolean(owner) && !sessionId && !storedId;
  useEffect(() => {
    if (target && draftModes.get()[draftKey(owner)]) {
      draftModes.set({ ...draftModes.get(), [draftKey(owner)]: false });
    }
  }, [sessionId, owner?.connectionId, owner?.profile]);
  const [pending, setPending] = useState(false);
  const mode = useQuery({
    queryKey: modeKey(target),
    queryFn: () => command(target, 'ask status'),
    enabled: Boolean(target),
    refetchInterval: 2000,
    staleTime: 0,
    retry: false,
  });
  const known = fresh || (Boolean(target) && typeof mode.data === 'boolean' && !mode.isError);
  const enabled = fresh ? Boolean(drafts[draftKey(owner)]) : (known && mode.data);
  return jsx(Button, {
    type: 'button', variant: 'ghost', size: 'sm',
    disabled: !known || pending,
    'aria-label': known ? `Ask mode ${enabled ? 'on' : 'off'}; toggle for focused chat` : 'Ask mode unavailable',
    'aria-pressed': enabled,
    title: known ? `Ask mode is ${enabled ? 'on' : 'off'} for the focused chat. Click to toggle.` : 'Open a connected chat to use Ask Mode.',
    style: {
      display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
      width: 'var(--composer-control-size, 2.25rem)',
      height: 'var(--composer-control-size, 2.25rem)',
      borderRadius: '999px', padding: 0,
      color: enabled ? 'var(--ui-accent)' : 'var(--ui-text-secondary)',
    },
    onClick: async () => {
      // Read live identity, not an old render closure; never retarget after an await.
      const clicked = focusedTarget();
      if (pending) return;
      if (!clicked) {
        const liveOwner = host.state.focusedSessionOwner.get();
        if (!liveOwner || host.state.focusedStoredSessionId.get()) return;
        const key = draftKey(liveOwner);
        draftModes.set({ ...draftModes.get(), [key]: !draftModes.get()[key] });
        return;
      }
      const key = JSON.stringify(modeKey(clicked));
      if (toggling.has(key)) return;
      toggling.add(key);
      setPending(true);
      try {
        await command(clicked, 'ask', true);
        const verified = await command(clicked, 'ask status');
        queryClient.setQueryData(modeKey(clicked), verified);
      } catch {
        host.notify({ kind: 'warning', message: 'Ask could not verify the mode. Check the chat connection.' });
        await queryClient.invalidateQueries({ queryKey: modeKey(clicked) });
      } finally {
        toggling.delete(key);
        setPending(false);
      }
    },
    children: modeIcon(enabled),
  });
}

async function prepareDraft(draft) {
  const match = /^\s*\/ask\s+([\s\S]*\S)\s*$/i.exec(draft.text);
  const owner = host.state.focusedSessionOwner.get();
  const freshAsk = !host.state.focusedSessionId.get() && !host.state.focusedStoredSessionId.get() &&
    owner && draftModes.get()[draftKey(owner)] && !draft.text.trimStart().startsWith('/');
  if (!match && !freshAsk) return draft;
  if (match && /^(?:on|off|status|help|--help)$/i.test(match[1])) return draft;
  try {
    if (freshAsk && !match) return await prepareFresh(draft, owner, draft.text);
    const target = focusedTarget();
    if (!target) {
      if (host.state.focusedStoredSessionId.get() || !host.state.focusedSessionOwner.get()) {
        throw new Error('Wait for the chat connection before submitting Ask.');
      }
      return await prepareFresh(draft, owner, match[1]);
    }
    await command(target, 'ask on', true);
    const verified = await command(target, 'ask status');
    if (!verified || !sameTarget(target)) {
      throw new Error('Ask could not verify the sending chat. Please send again.');
    }
    queryClient.setQueryData(modeKey(target), verified);
    return { ...draft, text: INLINE_PREFIX + match[1] };
  } catch {
    host.notify({ kind: 'warning', message: 'Ask did not send the question. Check the chat connection and try again.' });
    return null;
  }
}

export default {
  id: 'ask-mode',
  name: 'Ask Mode',
  register(ctx) {
    ctx.register({ id: 'toggle', area: COMPOSER_AREAS.leading,
      render: () => jsx(AskToggle, {}) });
    ctx.register({ id: 'inline-questions', area: COMPOSER_AREAS.middleware,
      data: { handler: prepareDraft } });
  },
};
