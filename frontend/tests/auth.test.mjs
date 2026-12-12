import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import React from 'react';
import { renderToString } from 'react-dom/server';
import { createServer } from 'vite';

let vite, SessionGate, WorkspaceContent;
before(async () => {
  vite = await createServer({ server: { middlewareMode: true, ws: false }, appType: 'custom' });
  SessionGate = (await vite.ssrLoadModule('/src/features/auth/session-gate.jsx')).default;
  WorkspaceContent = (await vite.ssrLoadModule('/src/app/workspace-content.jsx')).default;
});
after(async () => { await vite?.close(); });

test('session gate withholds protected children during session discovery', () => {
  const html = renderToString(React.createElement(SessionGate, {
    api: () => { throw new Error('SSR must not call the API'); }, onSession: () => {},
  }, React.createElement('div', null, 'Sensitive workload')));
  assert.match(html, /Checking your session/);
  assert.doesNotMatch(html, /Sensitive workload/);
});

test('administrator route is a dedicated account page rather than YAML settings', () => {
  const html = renderToString(React.createElement(WorkspaceContent, {
    view: { settingsPage: true, featureId: '~users' }, api: async () => ({}),
  }));
  assert.match(html, /<h1>Users<\/h1>/);
  assert.match(html, /Roles grant operations on specific targets/);
  assert.match(html, /separately from YAML/);
  assert.match(html, /aria-label="Users"|Loading users|User list unavailable/);
  assert.doesNotMatch(html, /System configuration YAML|Read source files/);
});

test('settings links to the dedicated administrator route', () => {
  const html = renderToString(React.createElement(WorkspaceContent, { view: { settingsPage: true }, api: async () => ({}) }));
  assert.match(html, /href="#\/settings\/~users"[^>]*>Users/);
});

test('user creation is a dedicated route and the list does not contain password forms', () => {
  const render = item => renderToString(React.createElement(WorkspaceContent, {
    view: { settingsPage: true, featureId: '~users', item }, api: async () => ({}),
  }));
  const list = render();
  assert.match(list, /href="#\/settings\/~users\/~new"/);
  assert.doesNotMatch(list, /type="password"/);
  const create = render('~new');
  assert.match(create, /<h1>Create user<\/h1>/);
  assert.match(create, /type="password"/);
  assert.match(create, /Account roles/);
  assert.match(create, /Back to users/);
  assert.doesNotMatch(create, /User accounts/);
  const detail = render('some-user-id');
  assert.match(detail, /User details/);
  assert.match(detail, /Loading user/);
  assert.doesNotMatch(detail, /System configuration YAML|Create user/);
});

test('restricted user administration hides configuration and mutation controls', () => {
  const render = featureId => renderToString(React.createElement(WorkspaceContent, {
    view: { settingsPage: true, featureId, settingsSections: ['users'], capabilities: { administrator: false, 'system.users.manage': false } }, api: async () => ({}),
  }));
  const users = render(undefined);
  assert.match(users, /<h1>Users<\/h1>/);
  assert.doesNotMatch(users, /href="#\/settings\/~users\/~new"/);
  assert.doesNotMatch(users, /href="#\/settings\/~credentials"/);
  assert.match(render('~credentials'), /Permission denied/);
});


test('roles have a dedicated settings tab and restricted users cannot open it', () => {
  const render = sections => renderToString(React.createElement(WorkspaceContent, {
    view: { settingsPage: true, featureId: '~roles', settingsSections: sections }, api: async () => ({}),
  }));
  const html = render(['configuration', 'users', 'roles']);
  assert.match(html, /<h1>Roles<\/h1>/);
  assert.match(html, /Configured roles/);
  assert.match(html, /Role templates/);
  assert.match(html, /href="#\/settings\/~roles"/);
  assert.doesNotMatch(html, /Merged system configuration YAML/);
  assert.match(render(['users']), /Permission denied/);
});


test('public check routes show status without administrator controls or settings links', () => {
  const html = renderToString(React.createElement(WorkspaceContent, {
    view: { checksPage: true, capabilities: { administrator: false, anonymous: true, 'checks.read': true } },
    api: async () => ({}),
  }));
  assert.match(html, /Public service status and recent results/);
  assert.doesNotMatch(html, /Administrator access is required|Notifications|Run now|Pause|settings/);
  const denied = renderToString(React.createElement(WorkspaceContent, {
    view: { checksPage: true, capabilities: { administrator: false, 'checks.read': false } },
    api: async () => ({}),
  }));
  assert.match(denied, /Administrator access is required/);
});


test('empty administrator installation offers AI setup and MCP stays permission gated', () => {
  const render = view => renderToString(React.createElement(WorkspaceContent, { view, api: async () => ({}) }));
  const empty = render({ targetsPage: true, targets: [], settings: true, capabilities: { administrator: true } });
  assert.match(empty, /Set up with AI/);
  assert.match(empty, /href="#\/settings\/~mcp"/);
  assert.match(empty, /Connect a server or API/);
  const settings = render({ settingsPage: true, featureId: '~mcp', settingsSections: ['configuration', 'mcp'] });
  assert.match(settings, /MCP · Set up with AI/);
  assert.match(settings, /AI client/);
  assert.match(settings, /codex plugin add declarack@declarack-plugins/);
  assert.match(settings, /codex plugin marketplace add daniellmorris\/declarack/);
  assert.doesNotMatch(settings, /git clone|cd declarack|python3 plugins\/declarack/);
  assert.match(settings, /Claude Code/);
  assert.match(render({ settingsPage: true, featureId: '~mcp', settingsSections: ['users'] }), /Permission denied/);
});
