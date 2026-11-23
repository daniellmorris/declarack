import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import React from 'react';
import { renderToString } from 'react-dom/server';
import { createServer } from 'vite';

let vite, SessionGate, WorkspaceContent, SettingsPage;
before(async () => {
  vite = await createServer({ server: { middlewareMode: true, ws: false }, appType: 'custom' });
  SessionGate = (await vite.ssrLoadModule('/src/features/auth/session-gate.jsx')).default;
  WorkspaceContent = (await vite.ssrLoadModule('/src/app/workspace-content.jsx')).default;
  SettingsPage = (await vite.ssrLoadModule('/src/features/settings/settings-page.jsx')).default;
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
  assert.match(html, /<h1>Administrators<\/h1>/);
  assert.match(html, /full installation, credential and workload access/);
  assert.match(html, /separately from YAML/);
  assert.match(html, /aria-label="Administrators"|Loading administrators|Administrator list unavailable/);
  assert.doesNotMatch(html, /System configuration YAML|Read source files/);
});

test('settings links to the dedicated administrator route', () => {
  const html = renderToString(React.createElement(SettingsPage, { api: async () => ({}) }));
  assert.match(html, /href="#\/settings\/~users"[^>]*>Administrators/);
});
