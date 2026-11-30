import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const { CompletionContext } = require('@codemirror/autocomplete');
const { EditorState } = require('@codemirror/state');
const editorDir = path.resolve(import.meta.dirname, '../src/components/features/interview');
const modules = new Map();

function loadTs(name) {
  if (modules.has(name)) return modules.get(name);
  const file = path.join(editorDir, name + '.ts');
  const { outputText } = ts.transpileModule(readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const mod = { exports: {} };
  const localRequire = id => id.startsWith('./') ? loadTs(id.slice(2)) : require(id);
  new Function('require', 'module', 'exports', outputText)(localRequire, mod, mod.exports);
  modules.set(name, mod.exports);
  return mod.exports;
}

const { createSandboxLanguage, sandboxCompletionSources } = loadTs('codeCompletions');
const { readSampleSchema } = loadTs('sqlCodeCompletions');

async function getCompletions(language, source, setupSql) {
  const pos = source.indexOf('▮');
  assert.notEqual(pos, -1, 'the fixture declares a cursor position');
  const doc = source.replace('▮', '');
  const state = EditorState.create({ doc, extensions: [createSandboxLanguage(language, false)] });
  const context = new CompletionContext(state, pos, false);
  const results = await Promise.all(sandboxCompletionSources(language, setupSql).map(complete => complete(context)));
  return results.filter(Boolean).flatMap(result => result.options.map(option => ({
    ...option, from: result.from, to: result.to ?? pos,
  })));
}

async function labels(language, source, setupSql) {
  return (await getCompletions(language, source, setupSql)).map(option => option.label);
}

test('Python completes module imports, detects Redis bindings and keeps native local names', async () => {
  const imports = await labels('python', 'from collections import de▮');
  assert.ok(imports.includes('deque'));
  assert.ok(!imports.includes('Redis'));
  const redis = await labels('python', 'import redis as r\nclient = r.Redis()\nclient.▮');
  assert.ok(redis.includes('get'));
  const json = await labels('python', 'import json\njson.lo▮');
  assert.ok(json.includes('loads'));
  assert.ok(!json.includes('get'));
  assert.ok((await labels('python', 'values = []\nvalues.ap▮')).includes('append'));
  assert.ok((await labels('python', 'from fastapi import FastAPI\napp = FastAPI()\n@app.ge▮')).includes('get'));
  assert.ok((await labels('python', 'current_total = 1\ncur▮')).includes('current_total'));
});

test('JavaScript completes supported Node module paths, members and scoped locals', async () => {
  assert.ok((await labels('javascript', 'const c = require("node:cr▮")')).includes('crypto'));
  assert.ok((await labels('javascript', 'import * as c from "node:crypto";\nc.▮')).includes('createHash'));
  assert.ok((await labels('javascript', 'const values = [1, 2];\nvalues.▮')).includes('map'));
  assert.ok((await labels('javascript', 'const eventCount = 2;\neventC▮')).includes('eventCount'));
  assert.deepEqual(await labels('javascript', 'unknownObject.na▮'), []);
});

test('Java supports Jackson paths and object members', async () => {
  const files = await labels('java', 'import com.fasterxml.jackson.databind.Ob▮;');
  assert.ok(files.includes('com.fasterxml.jackson.databind.ObjectMapper'));
  const code = 'class Main { void demo() { ObjectMapper mapper = new ObjectMapper(); mapper.re▮; } }';
  assert.ok((await labels('java', code)).includes('readTree'));
  assert.ok((await labels('java', 'class Main { void demo() { List<String> values = List.of(); values.ge▮; } }')).includes('get'));
  assert.ok((await labels('java', 'class Main { void demo() { System.out.print▮; } }')).includes('println'));
});

test('C++ completes header paths, scoped identifiers and member tokens without duplicating suffixes', async () => {
  assert.ok((await labels('cpp', '#include <nlohmann/j▮>')).includes('nlohmann/json.hpp'));
  assert.ok((await labels('cpp', 'int main() { int itemCount = 1; return itemC▮; }')).includes('itemCount'));
  assert.ok((await labels('cpp', 'int main() { std::vector<int> values; values.pu▮; }')).includes('push_back'));
  const source = 'std::vec▮tor';
  const vector = (await getCompletions('cpp', source)).find(option => option.label === 'vector');
  assert.ok(vector);
  const doc = source.replace('▮', '');
  assert.equal(doc.slice(0, vector.from) + vector.label + doc.slice(vector.to), 'std::vector');
});

test('Go completes package paths in import blocks and members under a package alias', async () => {
  assert.ok((await labels('go', 'package main\nimport (\n  "github.com/goo▮"\n)')).includes('github.com/google/uuid'));
  const code = 'package main\nimport id "github.com/google/uuid"\nfunc main() { id.Pa▮ }';
  assert.ok((await labels('go', code)).includes('Parse'));
});

test('comments and string literals do not activate ordinary code suggestions', async () => {
  assert.deepEqual(await labels('python', '# json.lo▮'), []);
  assert.deepEqual(await labels('javascript', 'const literal = "JSON.pa▮";'), []);
  assert.deepEqual(await labels('cpp', '/*\n#include <vec▮\n*/'), []);
  assert.deepEqual(await labels('go', 'package main\nconst msg = "some▮"'), []);
});

test('SQLite schema completion handles quoted names, nested commas, table constraints and aliases', async () => {
  const setup = `CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT);
    CREATE TABLE IF NOT EXISTS "order items" /* comment */
      (price DECIMAL(10, 2), [user id] INT REFERENCES users(id), CHECK (price > 0), CONSTRAINT ok UNIQUE ([user id]));
    INSERT INTO users VALUES (1, 'Ada');`;
  assert.equal(Object.keys(readSampleSchema(setup)).length, 2);
  assert.deepEqual(readSampleSchema(setup)['order items'], ['price', 'user id']);
  assert.ok((await labels('sql', 'SELECT * FROM ord▮', setup)).includes('order items'));
  assert.ok((await labels('sql', 'SELECT u.na▮ FROM users AS u', setup)).includes('name'));
  assert.deepEqual(await labels('sql', "SELECT 'na▮'", setup), []);
});
