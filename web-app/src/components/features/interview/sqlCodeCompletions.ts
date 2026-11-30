import { completeFromList, ifNotIn, snippetCompletion, type CompletionSource } from '@codemirror/autocomplete';
import { schemaCompletionSource, SQLite } from '@codemirror/lang-sql';
import type { SyntaxNode } from '@lezer/common';

const QUERY_WORDS = 'SELECT DISTINCT FROM WHERE INNER LEFT CROSS JOIN ON AS GROUP BY HAVING ORDER ASC DESC LIMIT OFFSET WITH RECURSIVE UNION ALL INTERSECT EXCEPT AND OR NOT IN EXISTS BETWEEN LIKE IS NULL OVER PARTITION';
const TABLE_CONSTRAINTS = /^(?:CONSTRAINT|PRIMARY|FOREIGN|UNIQUE|CHECK)$/i;
const QUERY_OPTIONS = [
  ...QUERY_WORDS.split(' ').map(label => ({ label, type: 'keyword' })),
  ...['COUNT', 'SUM', 'AVG', 'MIN', 'MAX', 'COALESCE', 'IFNULL', 'ROUND', 'LOWER', 'UPPER'].map(label =>
    snippetCompletion(label + '(${})', { label, type: 'function' })),
  snippetCompletion('ROW_NUMBER() OVER (ORDER BY ${cột})', { label: 'ROW_NUMBER', type: 'function', detail: 'Đánh số dòng' }),
  snippetCompletion('CASE WHEN ${điều kiện} THEN ${giá trị} ELSE ${mặc định} END', { label: 'CASE', type: 'keyword' }),
];

function childrenOf(node: SyntaxNode): SyntaxNode[] {
  const children: SyntaxNode[] = [];
  for (let child = node.firstChild; child; child = child.nextSibling) {
    if (!child.name.endsWith('Comment')) children.push(child);
  }
  return children;
}

function unquoteIdentifier(value: string): string {
  if (value.startsWith('[') && value.endsWith(']')) return value.slice(1, -1);
  const quote = value[0];
  if (quote && '"`\''.includes(quote) && value.endsWith(quote)) {
    return value.slice(1, -1).replaceAll(quote + quote, quote);
  }
  return value;
}

function tableColumns(group: SyntaxNode, text: (node: SyntaxNode) => string): string[] {
  const columns: string[] = [];
  let atColumn = true;
  for (const token of childrenOf(group).slice(1)) {
    const value = text(token);
    if (token.name === ')') break;
    if (atColumn && !TABLE_CONSTRAINTS.test(value)) columns.push(unquoteIdentifier(value));
    atColumn = token.name === 'Punctuation' && value === ',';
  }
  return columns;
}

export function readSampleSchema(setupSql: string): Record<string, string[]> {
  const text = (node: SyntaxNode) => setupSql.slice(node.from, node.to);
  const schema: Record<string, string[]> = Object.create(null);
  for (const statement of SQLite.language.parser.parse(setupSql).topNode.getChildren('Statement')) {
    const tokens = childrenOf(statement);
    const head = tokens.slice(0, 6).map(token => text(token).toUpperCase()).join(' ');
    const match = head.match(/^CREATE (?:(?:TEMP|TEMPORARY) )?TABLE(?: IF NOT EXISTS)?\b/);
    if (!match) continue;
    const tableIndex = match[0].split(' ').length;
    const table = tokens[tableIndex];
    const group = tokens[tableIndex + 1];
    if (!table || group?.name !== 'Parens') continue;
    const names = table.name === 'CompositeIdentifier' ? childrenOf(table).filter(node => node.name !== '.') : [table];
    const key = names.map(node => unquoteIdentifier(text(node)).replaceAll('.', '\\.')).join('.');
    schema[key] = tableColumns(group, text);
  }
  return schema;
}

export function sqlCompletionSources(setupSql: string): CompletionSource[] {
  const schema = readSampleSchema(setupSql);
  const tables = Object.keys(schema);
  const sources = [ifNotIn(['String', 'QuotedIdentifier', 'LineComment', 'BlockComment', '.'], completeFromList(QUERY_OPTIONS))];
  if (tables.length) {
    const defaultTable = tables.length === 1 ? tables[0] : undefined;
    const completeSchema = schemaCompletionSource({ dialect: SQLite, schema, defaultTable });
    sources.push(ifNotIn(['String', 'LineComment', 'BlockComment'], completeSchema));
  }
  return sources;
}
