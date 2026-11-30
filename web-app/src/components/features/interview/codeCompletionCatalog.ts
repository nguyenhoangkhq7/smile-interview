import { snippetCompletion, type Completion } from '@codemirror/autocomplete';
import type { CodingLanguage } from '@/services/evidenceInterview';

type ProgrammingLanguage = Exclude<CodingLanguage, 'sql'>;
type Catalog = Readonly<Record<string, readonly Completion[]>>;

function names(type: string, labels: string): Completion[] {
  return labels.split(' ').map(label => ({ label, type }));
}

function api(type: string, entries: readonly (readonly [string, string])[]): Completion[] {
  return entries.map(([label, detail]) => ({ label, type, detail }));
}

export const moduleMembers: Record<ProgrammingLanguage, Catalog> = {
  python: {
    asyncio: names('function', 'run gather sleep create_task'),
    collections: names('class', 'Counter defaultdict deque'),
    datetime: names('class', 'date datetime timedelta timezone'),
    dataclasses: names('function', 'dataclass field asdict'),
    functools: names('function', 'lru_cache cache reduce partial'),
    heapq: names('function', 'heapify heappop heappush nlargest nsmallest'),
    itertools: names('function', 'accumulate chain combinations groupby product'),
    json: api('function', [
      ['dumps', 'dumps(obj, ensure_ascii=False)'], ['loads', 'loads(s)'],
      ['dump', 'dump(obj, fp)'], ['load', 'load(fp)'],
    ]),
    math: [...names('function', 'ceil floor gcd isclose sqrt'), ...names('constant', 'inf pi')],
    re: names('function', 'compile findall finditer fullmatch search split sub'),
    sqlite3: api('function', [['connect', 'connect(":memory:")']]),
    time: names('function', 'time monotonic perf_counter sleep'),
    typing: names('type', 'Any Iterable Iterator Optional Protocol Sequence'),
    uuid: names('function', 'UUID uuid4'),
    fastapi: names('class', 'FastAPI APIRouter Depends HTTPException'),
    'fastapi.testclient': names('class', 'TestClient'),
    httpx: names('class', 'Client AsyncClient ASGITransport Response'),
    pydantic: [...names('class', 'BaseModel ValidationError'), ...names('function', 'Field')],
    redis: api('class', [['Redis', 'Redis(decode_responses=True)'], ['StrictRedis', 'Redis giả lập trong RAM']])
      .concat(api('function', [['from_url', 'from_url(url, decode_responses=True)']])),
    fakeredis: names('class', 'FakeRedis FakeServer'),
    pymongo: api('class', [['MongoClient', 'MongoClient(uri) · MongoDB giả lập trong RAM']]),
    mongomock: names('class', 'MongoClient'),
    sortedcontainers: names('class', 'SortedList SortedDict SortedSet'),
    sys: names('variable', 'stdin stdout stderr argv'),
  },
  javascript: {
    Array: api('method', [['from', 'from(iterable, mapFn?)'], ['isArray', 'isArray(value)'], ['of', 'of(...items)']]),
    Object: names('method', 'assign entries fromEntries hasOwn keys values'),
    JSON: api('method', [['parse', 'parse(text, reviver?)'], ['stringify', 'stringify(value, replacer?, space?)']]),
    Math: names('method', 'abs ceil floor max min pow round sqrt trunc'),
    Promise: names('method', 'all allSettled any race reject resolve'),
    console: names('method', 'log error warn table'),
    crypto: names('function', 'createHash createHmac randomBytes randomUUID'),
    fs: names('function', 'readFileSync writeFileSync readFile'),
    path: names('function', 'basename dirname extname join resolve'),
    url: names('class', 'URL URLSearchParams'),
    util: names('function', 'format inspect promisify'),
  },
  java: {
    'System.out': api('method', [['println', 'println(value)'], ['printf', 'printf(format, ...args)'], ['print', 'print(value)']]),
    System: names('property', 'in out err'),
    Arrays: names('method', 'asList binarySearch copyOf equals fill sort stream toString'),
    Collections: names('method', 'binarySearch max min reverse sort'),
    List: names('method', 'copyOf of'),
    Map: names('method', 'copyOf entry of ofEntries'),
    Math: names('method', 'abs ceil floor max min pow round sqrt'),
    Integer: names('method', 'parseInt valueOf'),
  },
  cpp: {
    std: [
      ...names('type', 'array deque map optional pair priority_queue queue set stack string string_view unordered_map unordered_set vector'),
      ...names('function', 'accumulate binary_search getline lower_bound max min move reverse sort swap upper_bound'),
      ...names('variable', 'cin cout cerr endl'),
    ],
    nlohmann: names('type', 'json ordered_json'),
    'nlohmann::json': api('method', [['parse', 'parse(input)'], ['array', 'array()'], ['object', 'object()']]),
  },
  go: {
    bufio: names('function', 'NewReader NewScanner NewWriter'),
    fmt: api('function', [['Println', 'Println(a ...any)'], ['Printf', 'Printf(format, a ...any)'], ['Scan', 'Scan(a ...any)'], ['Fscan', 'Fscan(r, a ...any)'], ['Sprintf', 'Sprintf(format, a ...any)']]),
    io: names('function', 'ReadAll Copy'),
    json: names('function', 'Marshal Unmarshal NewDecoder NewEncoder'),
    os: names('variable', 'Stdin Stdout Stderr'),
    slices: names('function', 'Sort SortFunc BinarySearch Contains Reverse'),
    sort: names('function', 'Ints Search Slice Strings'),
    strconv: names('function', 'Atoi Itoa ParseInt FormatInt'),
    strings: names('function', 'Contains Fields Join Split ToLower TrimSpace'),
    uuid: api('function', [['New', 'New() UUID'], ['Parse', 'Parse(s string) (UUID, error)'], ['MustParse', 'MustParse(s string) UUID']]),
  },
};

export const instanceMembers: Readonly<Record<string, readonly Completion[]>> = {
  redisClient: api('method', [
    ['get', 'get(name)'], ['set', 'set(name, value, ex=None)'], ['delete', 'delete(*names)'],
    ['exists', 'exists(*names)'], ['expire', 'expire(name, time)'], ['ttl', 'ttl(name)'],
    ['incr', 'incr(name, amount=1)'], ['hset', 'hset(name, key, value)'],
    ['hgetall', 'hgetall(name)'], ['lpush', 'lpush(name, *values)'], ['lrange', 'lrange(name, start, end)'],
    ['sadd', 'sadd(name, *values)'], ['zadd', 'zadd(name, mapping)'], ['pipeline', 'pipeline(transaction=True)'],
  ]),
  mongoCollection: names('method', 'aggregate count_documents delete_one find find_one insert_many insert_one update_one'),
  pythonList: names('method', 'append clear copy count extend index insert pop remove reverse sort'),
  pythonDict: names('method', 'clear copy get items keys pop setdefault update values'),
  fastapiApp: names('method', 'get post put patch delete include_router'),
  jsArray: names('method', 'at filter find findIndex flatMap includes join map pop push reduce slice sort'),
  jsMap: names('method', 'clear delete entries get has keys set values'),
  jsSet: names('method', 'add clear delete entries has values'),
  ObjectMapper: api('method', [
    ['readTree', 'readTree(InputStream | String)'], ['readValue', 'readValue(input, Class<T>)'],
    ['writeValueAsString', 'writeValueAsString(value)'], ['createObjectNode', 'createObjectNode()'],
  ]),
  JsonNode: names('method', 'asBoolean asInt asLong asText get has isArray isObject path size'),
  List: names('method', 'add clear contains get indexOf isEmpty remove set size sort stream'),
  Map: names('method', 'clear containsKey entrySet get getOrDefault keySet merge put remove size values'),
  cppVector: names('method', 'at back begin clear empty end erase front insert pop_back push_back reserve resize size'),
  cppString: names('method', 'append at c_str clear empty find length replace size substr'),
};

const cppHeaders = names('namespace', 'algorithm array cstdint deque functional iostream limits map numeric queue set stack string string_view tuple unordered_map unordered_set utility vector');

export const importPaths: Record<ProgrammingLanguage, readonly Completion[]> = {
  python: [
    ...names('namespace', Object.keys(moduleMembers.python).join(' ')),
    ...api('namespace', [['bisect', 'Tìm vị trí chèn trong danh sách đã sắp xếp'], ['operator', 'itemgetter, attrgetter']]),
  ],
  javascript: names('namespace', 'assert buffer crypto events fs http https os path querystring stream string_decoder timers url util zlib'),
  java: [
    ...names('namespace', 'java.io.BufferedReader java.io.InputStreamReader java.util.ArrayList java.util.Arrays java.util.Collections java.util.HashMap java.util.HashSet java.util.List java.util.Map java.util.PriorityQueue java.util.Scanner java.util.Set java.util.stream.Collectors'),
    ...api('namespace', [
      ['com.fasterxml.jackson.databind.ObjectMapper', 'Jackson · Đọc và ghi JSON'],
      ['com.fasterxml.jackson.databind.JsonNode', 'Jackson · Cây dữ liệu JSON'],
      ['com.fasterxml.jackson.core.type.TypeReference', 'Jackson · Kiểu Java tổng quát'],
    ]),
  ],
  cpp: [...cppHeaders, ...api('namespace', [['nlohmann/json.hpp', 'Thư viện JSON cài sẵn']])],
  go: [
    ...names('namespace', 'bufio encoding/json fmt io os slices sort strconv strings'),
    ...api('namespace', [['github.com/google/uuid', 'Tạo và đọc UUID']]),
  ],
};

export const globals: Record<ProgrammingLanguage, readonly Completion[]> = {
  python: [snippetCompletion('if __name__ == "__main__":\n\t${}', { label: '__main__', detail: 'Khối chạy trực tiếp' })],
  javascript: names('class', 'Array BigInt Buffer Error Map Number Object Promise Set String').concat(
    names('variable', 'JSON Math console process'),
  ),
  java: [
    ...names('keyword', 'class else final for if import new public return static try void while'),
    ...names('type', 'ArrayList Arrays HashMap HashSet Integer List Map ObjectMapper Scanner Set String System'),
    snippetCompletion('public static void main(String[] args) {\n\t${}\n}', { label: 'main', detail: 'Hàm chính của Java' }),
  ],
  cpp: [
    ...names('keyword', 'auto bool break const constexpr for if int return struct template while'),
    ...names('namespace', 'std nlohmann'),
    snippetCompletion('int main() {\n\t${}\n\treturn 0;\n}', { label: 'main', detail: 'Hàm chính của C++' }),
  ],
  go: [
    ...names('keyword', 'case defer else for func if import package range return select struct switch var'),
    ...names('function', 'append cap copy delete len make new panic'),
    snippetCompletion('func main() {\n\t${}\n}', { label: 'main', detail: 'Hàm chính của Go' }),
  ],
};
