import {
  acceptCompletion, autocompletion, completeFromList,
  type Completion, type CompletionContext, type CompletionResult, type CompletionSource,
} from '@codemirror/autocomplete';
import { cpp } from '@codemirror/lang-cpp';
import { go, localCompletionSource as goLocals } from '@codemirror/lang-go';
import { java } from '@codemirror/lang-java';
import { javascript, localCompletionSource as jsLocals, snippets as jsSnippets } from '@codemirror/lang-javascript';
import { globalCompletion as pythonBuiltins, localCompletionSource as pythonLocals, python } from '@codemirror/lang-python';
import { SQLite, sql } from '@codemirror/lang-sql';
import { syntaxTree } from '@codemirror/language';
import { Prec, type Extension } from '@codemirror/state';
import { keymap } from '@codemirror/view';
import type { SyntaxNode } from '@lezer/common';
import type { CodingLanguage } from '@/services/evidenceInterview';
import { globals, importPaths, instanceMembers, moduleMembers } from './codeCompletionCatalog';
import { sqlCompletionSources } from './sqlCodeCompletions';

type ProgrammingLanguage = Exclude<CodingLanguage, 'sql'>;
const IDENTIFIER = /^[\w$]*$/;
const IMPORT_PATH = /^[\w.$/-]*$/;
const MEMBER = /([A-Za-z_$][\w$]*(?:(?:\.|::)[A-Za-z_$][\w$]*)*)(?:\.|::)([\w$]*)$/;
const MEMBER_END = /(?:\.|::)[\w$]*$/;
const LITERAL_NODES = /String|CharLiteral|CharacterLiteral|RegExp/;
const DEFINITION_SCOPES = /^(?:Block|ClassBody|MethodDeclaration|CompoundStatement|FunctionDefinition|ForStatement)$/;
const LOOKBACK = 8_192;

function linePrefix(context: CompletionContext): string {
  const start = Math.max(context.state.doc.lineAt(context.pos).from, context.pos - LOOKBACK);
  return context.state.sliceDoc(start, context.pos);
}

function inSyntax(context: CompletionContext, names: RegExp): boolean {
  for (let node: SyntaxNode | null = syntaxTree(context.state).resolveInner(context.pos, -1); node; node = node.parent) {
    if (names.test(node.name)) return true;
  }
  return false;
}

function optionsFor<T>(catalog: Readonly<Record<string, T>>, key: string): T | undefined {
  return Object.hasOwn(catalog, key) ? catalog[key] : undefined;
}

function replaceToken(context: CompletionContext, prefix: string, options: readonly Completion[], validFor = IDENTIFIER): CompletionResult | null {
  if (!options.length) return null;
  const line = context.state.doc.lineAt(context.pos);
  const tail = line.text.slice(context.pos - line.from);
  const rest = tail.match(validFor === IMPORT_PATH ? /^[\w.$/-]+/ : /^[\w$]+/)?.[0] ?? '';
  return { from: context.pos - prefix.length, to: context.pos + rest.length, options, validFor };
}

function importPrefix(language: ProgrammingLanguage, context: CompletionContext, line: string): string | undefined {
  switch (language) {
    case 'python': return line.match(/^\s*(?:from|import)\s+([\w.]*)$/)?.[1];
    case 'javascript': return line.match(/(?:\bfrom\s*|^\s*import\s*|\b(?:require|import)\(\s*)['"](?:node:)?([\w./-]*)$/)?.[1];
    case 'java': return line.match(/^\s*import\s+(?:static\s+)?([\w.]*)$/)?.[1];
    case 'cpp': return line.match(/^\s*#\s*include\s*[<"]([\w./-]*)$/)?.[1];
    case 'go': {
      const open = line.match(/^\s*(?:import\s+)?(?:[\w.]+\s+)?["`]([\w./-]*)$/);
      return open && (/^\s*import\b/.test(line) || inSyntax(context, /^(?:ImportSpec|ImportDecl)$/)) ? open[1] : undefined;
    }
  }
}

function pythonAlias(code: string, name: string): string {
  const imported = [...code.matchAll(/^\s*import\s+([\w.]+)\s+as\s+(\w+)\b/gm)].findLast(match => match[2] === name);
  return imported?.[1] ?? name;
}

function pythonInstance(code: string, name: string): string | undefined {
  const binding = [...code.matchAll(/^\s*(\w+)\s*=\s*(.+)$/gm)].findLast(match => match[1] === name)?.[2] ?? '';
  if (binding.startsWith('[') || /^list\(/.test(binding)) return 'pythonList';
  if (/^(?:dict\(|\{(?:\s*\}|[^}]*:))/.test(binding)) return 'pythonDict';
  const constructor = binding.match(/^([\w.]+)\(/)?.[1];
  if (constructor) {
    const [owner, method] = constructor.split('.');
    if (owner === 'FastAPI' || (pythonAlias(code, owner) === 'fastapi' && method === 'FastAPI')) return 'fastapiApp';
    if (['Redis', 'StrictRedis', 'FakeRedis'].includes(owner)) return 'redisClient';
    if (['redis', 'fakeredis'].includes(pythonAlias(code, owner)) &&
        ['Redis', 'StrictRedis', 'FakeRedis', 'from_url'].includes(method)) return 'redisClient';
  }
  const collection = binding.match(/^\w+(?:\[['"][^'"]+['"]\]|\.\w+){2}$/);
  return collection && /\b(?:pymongo|mongomock|MongoClient)\b/.test(code) ? 'mongoCollection' : undefined;
}

function javaInstance(code: string, name: string): string | undefined {
  const declarations = code.matchAll(/\b(ObjectMapper|JsonNode|List|ArrayList|Map|HashMap)(?:\s*<[^>\n]+>)?\s+(\w+)\b|\bvar\s+(\w+)\s*=\s*new\s+(ObjectMapper|ArrayList|HashMap)\b/g);
  const declaration = [...declarations].findLast(match => (match[2] ?? match[3]) === name);
  const type = declaration?.[1] ?? declaration?.[4];
  if (type === 'ArrayList') return 'List';
  if (type === 'HashMap') return 'Map';
  return type;
}

function cppInstance(code: string, name: string): string {
  const types = code.matchAll(/\bstd::(vector|string)(?:\s*<[^>\n]+>)?\s+(\w+)\b/g);
  const declaration = [...types].findLast(match => match[2] === name);
  if (declaration?.[1] === 'vector') return 'cppVector';
  return declaration ? 'cppString' : '';
}

function javascriptBinding(code: string, name: string): string | undefined {
  const imported = [...code.matchAll(/\b(?:import\s+(?:\*\s+as\s+)?([\w$]+)\s+from\s*|(?:const|let|var)\s+([\w$]+)\s*=\s*require\s*\()\s*['"](?:node:)?([\w_]+)['"]/g)]
    .findLast(match => (match[1] ?? match[2]) === name);
  if (imported) return imported[3];
  const literal = [...code.matchAll(/\b(?:const|let|var)\s+([\w$]+)\s*=\s*(\[|new\s+(Map|Set)\b)/g)]
    .findLast(match => match[1] === name);
  return literal ? (literal[3] ? `js${literal[3]}` : 'jsArray') : undefined;
}

function membersFor(language: ProgrammingLanguage, context: CompletionContext, receiver: string): readonly Completion[] {
  const modules = moduleMembers[language];
  const direct = optionsFor(modules, receiver);
  if (direct?.length) return direct;
  const code = context.state.sliceDoc(Math.max(0, context.pos - LOOKBACK), context.pos);
  switch (language) {
    case 'python':
      return optionsFor(modules, pythonAlias(code, receiver)) ?? optionsFor(instanceMembers, pythonInstance(code, receiver) ?? '') ?? [];
    case 'javascript': {
      const name = javascriptBinding(code, receiver) ?? '';
      return optionsFor(modules, name) ?? optionsFor(instanceMembers, name) ?? [];
    }
    case 'java': return optionsFor(instanceMembers, javaInstance(code, receiver) ?? '') ?? [];
    case 'go': {
      const alias = [...code.matchAll(/(?:^\s*|\bimport\s+)(\w+)\s+"([\w./-]+)"/gm)].findLast(match => match[1] === receiver);
      return optionsFor(modules, alias?.[2].split('/').at(-1) ?? '') ?? [];
    }
    case 'cpp': return optionsFor(instanceMembers, cppInstance(code, receiver)) ?? [];
  }
}

function compiledLocals(language: 'java' | 'cpp', context: CompletionContext): Completion[] {
  const options = new Set<string>();
  syntaxTree(context.state).iterate({
    from: Math.max(0, context.pos - LOOKBACK),
    to: context.pos,
    enter: ({ node, name, from, to }) => {
      const parentName = node.parent?.name ?? '';
      const declared = language === 'java' ? name === 'Definition' :
        name === 'Identifier' && /^(?:Declaration|InitDeclarator|ParameterDeclaration|FunctionDeclarator)$/.test(parentName) &&
        (parentName !== 'InitDeclarator' || node.parent?.firstChild?.from === from);
      if (!declared || to >= context.pos || options.size >= 60) return;
      let scope = node.parent;
      while (scope && !DEFINITION_SCOPES.test(scope.name)) scope = scope.parent;
      if (!scope || scope.to >= context.pos) options.add(context.state.sliceDoc(from, to));
    },
  });
  return [...options].map(label => ({ label, type: 'variable', boost: 5 }));
}

function programmingSource(language: ProgrammingLanguage): CompletionSource {
  return context => {
    if (inSyntax(context, /Comment/)) return null;
    const line = linePrefix(context);
    const from = language === 'python' && line.match(/^\s*from\s+([\w.]+)\s+import\s+(?:[\w]+\s*,\s*)*([\w]*)$/);
    if (from) return replaceToken(context, from[2], optionsFor(moduleMembers.python, from[1]) ?? []);
    const path = importPrefix(language, context, line);
    if (path !== undefined) return replaceToken(context, path, importPaths[language], IMPORT_PATH);
    if (inSyntax(context, LITERAL_NODES)) return null;
    if (MEMBER_END.test(line)) {
      const member = line.match(MEMBER);
      return member ? replaceToken(context, member[2], membersFor(language, context, member[1])) : null;
    }
    const word = context.matchBefore(/[A-Za-z_$][\w$]*/);
    if (!word && !context.explicit) return null;
    const locals = language === 'cpp' || language === 'java' ? compiledLocals(language, context) : [];
    return replaceToken(context, word?.text ?? '', [...locals, ...globals[language]]);
  };
}

function inPlainCode(language: ProgrammingLanguage, source: CompletionSource): CompletionSource {
  return context => {
    const line = linePrefix(context);
    if (MEMBER_END.test(line) || importPrefix(language, context, line) !== undefined ||
        inSyntax(context, /Import|Comment|String|CharLiteral|RegExp/)) return null;
    return source(context);
  };
}

export function createSandboxLanguage(language: CodingLanguage, semanticMode: boolean): Extension {
  switch (language) {
    case 'python': return python();
    case 'javascript': return javascript({ jsx: semanticMode, typescript: semanticMode });
    case 'sql': return sql({ dialect: SQLite });
    case 'java': return java();
    case 'cpp': return cpp();
    case 'go': return go();
  }
}

export function sandboxCompletionSources(language: CodingLanguage, setupSql = ''): CompletionSource[] {
  const nativeSources: Partial<Record<ProgrammingLanguage, CompletionSource[]>> = {
    python: [pythonLocals, pythonBuiltins],
    javascript: [jsLocals, completeFromList(jsSnippets)],
    go: [goLocals],
  };
  return language === 'sql' ? sqlCompletionSources(setupSql) : [
    programmingSource(language),
    ...(nativeSources[language] ?? []).map(source => inPlainCode(language, source)),
  ];
}

export function createSandboxAutocomplete(language: CodingLanguage, setupSql = ''): Extension {
  return [
    autocompletion({ override: sandboxCompletionSources(language, setupSql), maxRenderedOptions: 10 }),
    Prec.high(keymap.of([{ key: 'Tab', run: acceptCompletion }])),
  ];
}
