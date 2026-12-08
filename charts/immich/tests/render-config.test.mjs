// Run with: node --test charts/immich/tests/
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, statSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { readSecrets, render, setPath } from '../files/render-config.mjs';

const script = fileURLToPath(new URL('../files/render-config.mjs', import.meta.url));

test('writes each secret at its dotted path and keeps the rest of the config', () => {
  const config = render('{"oauth":{"enabled":true,"scope":"openid"},"server":{"externalDomain":"https://x"}}', {
    'oauth.clientId': 'id',
    'oauth.clientSecret': 's3cr3t',
  });
  assert.deepEqual(config, {
    oauth: { enabled: true, scope: 'openid', clientId: 'id', clientSecret: 's3cr3t' },
    server: { externalDomain: 'https://x' },
  });
});

test('creates missing parent objects', () => {
  const config = {};
  setPath(config, 'notifications.smtp.transport.password', 'pw');
  assert.deepEqual(config, { notifications: { smtp: { transport: { password: 'pw' } } } });
});

test('refuses a path through a value that is not an object', () => {
  assert.throws(() => setPath({ oauth: 'off' }, 'oauth.clientSecret', 'x'), /not an object/);
  assert.throws(() => setPath({ urls: ['a'] }, 'urls.0', 'x'), /not an object/);
});

test('refuses empty and prototype path segments', () => {
  assert.throws(() => setPath({}, 'oauth..clientSecret', 'x'), /invalid config path/);
  assert.throws(() => setPath({}, '__proto__.polluted', 'x'), /invalid config path/);
  assert.equal({}.polluted, undefined);
});

test('refuses a config that is not an object', () => {
  assert.throws(() => render('[]', {}), /JSON object/);
});

test('reads Secret volume keys, skipping the ..data machinery and one trailing newline', () => {
  const dir = mkdtempSync(join(tmpdir(), 'immich-secrets-'));
  mkdirSync(join(dir, '..2026_12_08_00_00_00.000000001'));
  writeFileSync(join(dir, '..2026_12_08_00_00_00.000000001', 'oauth.clientSecret'), 'abc\n');
  symlinkSync('..2026_12_08_00_00_00.000000001', join(dir, '..data'));
  symlinkSync(join('..data', 'oauth.clientSecret'), join(dir, 'oauth.clientSecret'));
  assert.deepEqual(readSecrets(dir), { 'oauth.clientSecret': 'abc' });
});

test('treats a missing secrets directory as no secrets', () => {
  assert.deepEqual(readSecrets(join(tmpdir(), 'immich-does-not-exist')), {});
});

test('the command writes the merged file readable only by its owner', () => {
  const dir = mkdtempSync(join(tmpdir(), 'immich-render-'));
  const secrets = join(dir, 'secrets');
  mkdirSync(secrets);
  writeFileSync(join(secrets, 'oauth.clientSecret'), 'xyz');
  writeFileSync(join(dir, 'immich.json'), '{"oauth":{"enabled":true}}');
  const output = join(dir, 'out.json');
  const log = execFileSync('node', [script, join(dir, 'immich.json'), secrets, output], { encoding: 'utf8' });
  assert.deepEqual(JSON.parse(readFileSync(output, 'utf8')), { oauth: { enabled: true, clientSecret: 'xyz' } });
  assert.equal(statSync(output).mode & 0o777, 0o600);
  assert.doesNotMatch(log, /xyz/);
});
