// Writes Immich's config file from the chart's JSON and a directory of secret
// files. Each file name is a dotted config path, such as oauth.clientSecret, and
// its content replaces the value at that path. Immich reads IMMICH_CONFIG_FILE
// without environment substitution (server/src/utils/config.ts, v3.4.2), so a
// secret can only reach it written into the file.
//
// Usage: node render-config.mjs <config.json> <secrets-dir> <output.json>
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

export function setPath(config, path, value) {
  const keys = path.split('.');
  if (keys.some((key) => key === '' || key === '__proto__' || key === 'constructor' || key === 'prototype')) {
    throw new Error(`invalid config path "${path}"`);
  }
  let node = config;
  for (const key of keys.slice(0, -1)) {
    if (node[key] === undefined) {
      node[key] = {};
    }
    if (typeof node[key] !== 'object' || node[key] === null || Array.isArray(node[key])) {
      throw new Error(`config path "${path}" crosses "${key}", which is not an object`);
    }
    node = node[key];
  }
  node[keys.at(-1)] = value;
}

export function readSecrets(directory) {
  let names;
  try {
    names = readdirSync(directory);
  } catch (error) {
    if (error.code === 'ENOENT') {
      return {};
    }
    throw error;
  }
  const secrets = {};
  // A Secret volume keeps its keys as symlinks into ..data and timestamped
  // ..<date> directories beside them; only the keys are config paths.
  for (const name of names.filter((entry) => !entry.startsWith('..')).sort()) {
    secrets[name] = readFileSync(join(directory, name), 'utf8').replace(/\r?\n$/, '');
  }
  return secrets;
}

export function render(configJson, secrets) {
  const config = JSON.parse(configJson);
  if (typeof config !== 'object' || config === null || Array.isArray(config)) {
    throw new Error('the config must be a JSON object');
  }
  for (const [path, value] of Object.entries(secrets)) {
    setPath(config, path, value);
  }
  return config;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [configFile, secretsDirectory, outputFile] = process.argv.slice(2);
  if (!configFile || !secretsDirectory || !outputFile) {
    console.error('usage: node render-config.mjs <config.json> <secrets-dir> <output.json>');
    process.exit(2);
  }
  const secrets = readSecrets(secretsDirectory);
  const config = render(readFileSync(configFile, 'utf8'), secrets);
  writeFileSync(outputFile, JSON.stringify(config), { mode: 0o600 });
  console.log(`wrote ${outputFile} with ${Object.keys(secrets).length} secret value(s): ${Object.keys(secrets).join(', ')}`);
}
