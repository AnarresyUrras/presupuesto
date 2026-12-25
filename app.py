from contextlib import contextmanager
from contextvars import ContextVar
from frontend_assets import FRONTEND_STATIC
import sqlite3, json, re, io, base64, os, subprocess, webbrowser, datetime, calendar, math, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, 'presupuesto.db')
PORT = 8766
URL = f'http://127.0.0.1:{PORT}'


_financial_database = ContextVar("financial_database", default=None)


@contextmanager
def financial_database(path):
    """Bind a server-selected database to the current execution context."""
    if path is None:
        raise ValueError("A financial database path is required")
    token = _financial_database.set(path)
    try:
        yield
    finally:
        _financial_database.reset(token)


@contextmanager
def db():
    path = _financial_database.get()
    connection = sqlite3.connect(DB if path is None else path)
    try:
        connection.row_factory = sqlite3.Row
        with connection:
            yield connection
    finally:
        connection.close()


def now():
    return datetime.datetime.now().isoformat(timespec='microseconds')


def next_month():
    t = datetime.date.today()
    return f'{t.year + (t.month == 12)}-{t.month % 12 + 1:02d}'


def generate(c):
    """Crea los movimientos fijos que falten, de cada mes desde su inicio hasta el mes actual."""
    # Serialize the existence check and insertion across SQLite connections.
    # A caller inserting a recurring definition already holds a write transaction.
    if not c.in_transaction:
        c.execute('BEGIN IMMEDIATE')
    cur = datetime.date.today().strftime('%Y-%m')
    for r in c.execute("SELECT * FROM rec").fetchall():
        if not assigned(r['kind'], r['account'], r['dest']):
            continue
        y, m = map(int, r['start'].split('-'))
        while f'{y}-{m:02d}' <= cur:
            ym = f'{y}-{m:02d}'
            if not c.execute("SELECT 1 FROM rec_skip WHERE rec_id=? AND month=?", (r['id'], ym)).fetchone() and not c.execute("SELECT 1 FROM tx WHERE rec_id=? AND substr(date,1,7)=?", (r['id'], ym)).fetchone():
                d = min(r['day'], calendar.monthrange(y, m)[1])
                c.execute("INSERT INTO tx(date,kind,category,concept,amount,source,account,dest,rec_id,tags,created) "
                          "VALUES(?,?,?,?,?,'fijo',?,?,?,'',?)",
                          (f'{ym}-{d:02d}', r['kind'], r['category'], r['concept'], r['amount'],
                           r['account'], r['dest'], r['id'], now()))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    c.commit()


def assigned(kind, account, dest):
    """Return whether a transaction has all required account assignments."""
    if not isinstance(account, str) or (dest is not None and not isinstance(dest, str)):
        return False
    a = account.strip().lower()
    d = (dest or '').strip().lower()
    return bool(a and (kind in ('ingreso', 'gasto') or
                       (kind == 'ahorro' and d and a != d)))


def valid_date(value):
    try:
        return isinstance(value, str) and datetime.date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def valid_amount(value):
    return type(value) in (int, float) and math.isfinite(value)


def networth(c):
    """Reconcile each account against its latest snapshot, or start at zero."""
    today = datetime.date.today().isoformat()
    snaps = c.execute("SELECT * FROM balance WHERE date<=? ORDER BY date,id", (today,)).fetchall()
    valuations = c.execute("SELECT * FROM valuation WHERE date<=? ORDER BY date,id", (today,)).fetchall()
    snaps = sorted([dict(s) for s in snaps] + [dict(v, created=None, valuation=True) for v in valuations],
                   key=lambda s: (s['date'], s.get('valuation', False), s['id']))
    rows = c.execute("SELECT * FROM tx WHERE date<=? ORDER BY date,id", (today,)).fetchall()
    txs = [t for t in rows if assigned(t['kind'], t['account'], t['dest'])]
    types = {r["name"]: r["kind"] for r in c.execute("SELECT * FROM account_type")}
    accts = {}
    for sn in snaps:
        name = (sn['account'] or '').strip()
        if name:
            accts.setdefault(name.lower(), name)
    for t in txs:
        for name in (t['account'], t['dest'] if t['kind'] == 'ahorro' else ''):
            if name and name.strip():
                accts.setdefault(name.strip().lower(), name.strip())
    for k in types:
        accts.setdefault(k, k)
    dates = {today} | {s['date'] for s in snaps} | {t['date'] for t in txs}
    first = min(dates)
    y, m = map(int, first[:7].split('-'))
    while f'{y}-{m:02d}' <= today[:7]:
        end = f'{y}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}'
        if first <= end <= today:
            dates.add(end)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    dates = sorted(dates)
    out = {}
    for k, name in accts.items():
        ss = [s for s in snaps if (s['account'] or '').strip().lower() == k]
        vals = []
        for d in dates:
            prev = [s for s in ss if s['date'] <= d]
            snapshot = prev[-1] if prev else None
            value = snapshot['amount'] if snapshot else 0
            for t in txs:
                if t['date'] > d:
                    continue
                if snapshot and (t['date'] < snapshot['date'] or
                                 (t['date'] == snapshot['date'] and
                                  (not snapshot['created'] or not t['created'] or
                                   t['created'] <= snapshot['created']))):
                    continue
                if t['account'].strip().lower() == k:
                    value += t['amount'] if t['kind'] == 'ingreso' else -t['amount']
                if t['kind'] == 'ahorro' and t['dest'].strip().lower() == k:
                    value += t['amount']
            vals.append(round(value, 2))
        out[name] = vals
    changes = {}
    for k, name in accts.items():
        vs = [v for v in valuations if v['account'].lower() == k]
        if len(vs) < 2:
            continue
        prev, latest = vs[-2:]
        flows = 0
        for t in txs:
            if prev['date'] < t['date'] <= latest['date']:
                if t['account'].strip().lower() == k:
                    flows += t['amount'] if t['kind'] == 'ingreso' else -t['amount']
                if t['kind'] == 'ahorro' and t['dest'].strip().lower() == k:
                    flows += t['amount']
        changes[name] = round(latest['amount'] - prev['amount'] - flows, 2)
    locked = {r['name'].strip().lower() for r in c.execute("SELECT name FROM acct WHERE locked=1")}
    return {'dates': dates, 'accounts': out,
            'locked': [name for k, name in accts.items() if k in locked],
            'valuation_changes': changes,
            'types': {name: types.get(k, 'cash') for k, name in accts.items()},
            'unassigned_count': len(rows) - len(txs)}


def reservation_shortfalls(c):
    """Return current uncovered reservations by account."""
    reserved = dict(c.execute("SELECT account,SUM(amount) FROM goal_allocation GROUP BY account HAVING SUM(amount)>0").fetchall())
    if not reserved:
        return {}
    balances = {name.lower(): values[-1] for name, values in networth(c)['accounts'].items()}
    return {name: max(0, round(amount - balances.get(name, 0), 2))
            for name, amount in reserved.items()}


def worsens_reservations(c, before):
    return any(value > before.get(name, 0)
               for name, value in reservation_shortfalls(c).items())


def valid_month(value):
    return isinstance(value, str) and valid_date(value + '-01')


def init_budgets(c):
    c.execute("""CREATE TABLE IF NOT EXISTS budget_schedule(
        category TEXT NOT NULL, month TEXT NOT NULL, amount REAL NOT NULL,
        PRIMARY KEY(category, month))""")
    c.execute("""CREATE TABLE IF NOT EXISTS budget_override(
        category TEXT NOT NULL, month TEXT NOT NULL, amount REAL NOT NULL,
        PRIMARY KEY(category, month))""")
    c.execute("CREATE TABLE IF NOT EXISTS budget_migration(version INTEGER PRIMARY KEY)")
    if not c.execute("SELECT 1 FROM budget_migration WHERE version=1").fetchone():
        month = datetime.date.today().strftime('%Y-%m')
        c.execute("""INSERT OR IGNORE INTO budget_schedule(category,month,amount)
            SELECT category,?,amount FROM budget WHERE amount>0""", (month,))
        c.execute("INSERT INTO budget_migration VALUES(1)")


def effective_budgets(c, month):
    schedules = {}
    for row in c.execute("SELECT * FROM budget_schedule WHERE month<=? ORDER BY month", (month,)):
        schedules[row['category']] = dict(row)
    overrides = {r['category']: dict(r) for r in c.execute(
        "SELECT * FROM budget_override WHERE month=?", (month,))}
    result = []
    for category in sorted(schedules.keys() | overrides.keys()):
        schedule = schedules.get(category)
        override = overrides.get(category)
        effective = override if override is not None else schedule
        if effective['amount'] > 0 or (override is not None and schedule and schedule['amount'] > 0):
            result.append(dict(category=category, amount=effective['amount'],
                               recurring=bool(schedule and schedule['amount'] > 0),
                               override=override is not None,
                               start=schedule['month'] if schedule else None))
    return result


def save_budget(c, b):
    category, month, mode = b.get('category'), b.get('month'), b.get('mode')
    amount = b.get('amount')
    if not isinstance(category, str) or not category.strip() or not valid_month(month):
        raise ValueError('Selecciona una categoría y un mes válidos.')
    if mode not in ('monthly', 'once', 'end', 'reset', 'skip'):
        raise ValueError('Frecuencia inválida.')
    if mode in ('monthly', 'once') and (not valid_amount(amount) or amount <= 0):
        raise ValueError('Introduce un importe positivo.')
    category = category.strip()
    names = [r[0] for r in c.execute("""SELECT category FROM tx UNION SELECT category FROM budget_schedule
        UNION SELECT category FROM budget_override UNION SELECT category FROM rec""") if r[0]]
    category = next((name for name in sorted(names) if name.casefold() == category.casefold()), category)
    if mode == 'reset':
        c.execute("DELETE FROM budget_override WHERE category=? AND month=?", (category, month))
    else:
        table = 'budget_schedule' if mode in ('monthly', 'end') else 'budget_override'
        value = 0 if mode in ('end', 'skip') else amount
        c.execute(f"INSERT OR REPLACE INTO {table}(category,month,amount) VALUES(?,?,?)",
                  (category, month, value))


def init():
    with db() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS tx(id INTEGER PRIMARY KEY, date TEXT, kind TEXT,
            category TEXT, concept TEXT, amount REAL, source TEXT DEFAULT 'manual')''')
        c.executescript('''CREATE TABLE IF NOT EXISTS budget(category TEXT PRIMARY KEY, amount REAL);
            CREATE TABLE IF NOT EXISTS balance(id INTEGER PRIMARY KEY, date TEXT, account TEXT, amount REAL, source TEXT DEFAULT 'manual');
            CREATE TABLE IF NOT EXISTS rule(id INTEGER PRIMARY KEY, pattern TEXT, category TEXT, tags TEXT);
            CREATE TABLE IF NOT EXISTS goal(id INTEGER PRIMARY KEY, name TEXT, target REAL, saved REAL DEFAULT 0, deadline TEXT);''')
        if 'account' not in {r['name'] for r in c.execute("PRAGMA table_info(goal)")}:
            c.execute("ALTER TABLE goal ADD COLUMN account TEXT NOT NULL DEFAULT ''")
        c.execute("DROP INDEX IF EXISTS goal_account_unique")
        c.execute("""CREATE TABLE IF NOT EXISTS goal_allocation(
            id INTEGER PRIMARY KEY, goal_id INTEGER NOT NULL, account TEXT NOT NULL,
            date TEXT NOT NULL, amount REAL NOT NULL)""")
        init_budgets(c)
        c.execute("CREATE TABLE IF NOT EXISTS account_type(name TEXT PRIMARY KEY, kind TEXT NOT NULL)")
        c.execute("""CREATE TABLE IF NOT EXISTS valuation(
            id INTEGER PRIMARY KEY, account TEXT NOT NULL, date TEXT NOT NULL,
            amount REAL NOT NULL, UNIQUE(account,date))""")
        c.execute('CREATE TABLE IF NOT EXISTS rec_skip(rec_id INTEGER, month TEXT, PRIMARY KEY(rec_id,month))')
        try:
            c.execute("ALTER TABLE tx ADD COLUMN tags TEXT DEFAULT ''")
        except sqlite3.OperationalError:
            pass
        c.execute('''CREATE TABLE IF NOT EXISTS rec(id INTEGER PRIMARY KEY, kind TEXT, category TEXT, concept TEXT,
            amount REAL, day INTEGER, account TEXT, dest TEXT, start TEXT)''')
        for col in ("account TEXT DEFAULT ''", "dest TEXT DEFAULT ''", "rec_id INTEGER"):
            try:
                c.execute("ALTER TABLE tx ADD COLUMN " + col)
            except sqlite3.OperationalError:
                pass
        try:  # momento de creación: decide si un movimiento del mismo día va antes o después de un saldo
            c.execute("ALTER TABLE tx ADD COLUMN created TEXT")
            c.execute("UPDATE tx SET created=? WHERE IFNULL(account,'')<>''", (now(),))
        except sqlite3.OperationalError:
            pass
        try:
            c.execute("ALTER TABLE balance ADD COLUMN created TEXT")
        except sqlite3.OperationalError:
            pass
        c.execute("CREATE TABLE IF NOT EXISTS acct(name TEXT PRIMARY KEY, locked INTEGER DEFAULT 0)")


N26_MERCHANT_RULE_PREFIX = 'n26-merchant:'


def apply_rules(c, concept, category, tags):
    for r in c.execute("SELECT * FROM rule ORDER BY id").fetchall():
        # Exact merchant suggestions belong exclusively to N26 imports.
        if r['pattern'].startswith(N26_MERCHANT_RULE_PREFIX):
            continue
        if r['pattern'].lower() in (concept or '').lower():
            if not category or category == 'Sin categoría':
                category = r['category'] or category
            t = [x.strip() for x in ((tags or '') + ',' + (r['tags'] or '')).split(',') if x.strip()]
            tags = ','.join(dict.fromkeys(t))
    return category or 'Sin categoría', tags or ''


MES = {m: i + 1 for i, m in enumerate('ene feb mar abr may jun jul ago sep oct nov dic'.split())}
MES.update(jan=1, apr=4, aug=8, dec=12)


def sdate(v):
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.strftime('%Y-%m-%d')
    m = re.fullmatch(r'(\d{1,2})\s*/\s*([A-Za-z]{3})\w*\s*/\s*(\d{4})', str(v or '').strip())
    if m and m[2].lower() in MES:
        value = f'{m[3]}-{MES[m[2].lower()]:02d}-{int(m[1]):02d}'
        return value if valid_date(value) else None


MAX_XLSX_BYTES = 6 * 1024 * 1024
MAX_XLSX_UNCOMPRESSED = 32 * 1024 * 1024
MAX_XLSX_ENTRIES = 512


def decode_workbook(value):
    """Validate the encoded workbook and bound ZIP expansion before parsing."""
    if not isinstance(value, str) or len(value) > 4 * ((MAX_XLSX_BYTES + 2) // 3):
        raise ValueError("Invalid workbook size")
    raw = base64.b64decode(value, validate=True)
    if not raw or len(raw) > MAX_XLSX_BYTES:
        raise ValueError("Invalid workbook size")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if (len(entries) > MAX_XLSX_ENTRIES or len(names) != len(entries)
                or not {"[Content_Types].xml", "xl/workbook.xml"} <= names
                or sum(entry.file_size for entry in entries) > MAX_XLSX_UNCOMPRESSED
                or any(entry.flag_bits & 1 for entry in entries)):
            raise ValueError("Invalid workbook archive")
        # Check actual expansion as well as the declared ZIP sizes.
        total = 0
        for entry in entries:
            with archive.open(entry) as stream:
                while chunk := stream.read(65536):
                    total += len(chunk)
                    if total > MAX_XLSX_UNCOMPRESSED:
                        raise ValueError("Workbook expansion limit exceeded")
    return raw


MAX_XLSX_ROWS = 10000
MAX_XLSX_COLUMNS = 256
MAX_XLSX_CELLS = 250000
MAX_XLSX_SHEETS = 64


def bounded_rows(ws):
    """Bound streamed worksheet dimensions, including inaccurate metadata."""
    if (ws.max_row or 0) > MAX_XLSX_ROWS or (ws.max_column or 0) > MAX_XLSX_COLUMNS:
        raise ValueError("Worksheet dimensions exceed limits")
    ws.reset_dimensions()
    cells = 0
    for index, row in enumerate(ws.iter_rows(values_only=True), 1):
        cells += len(row)
        if index > MAX_XLSX_ROWS or len(row) > MAX_XLSX_COLUMNS or cells > MAX_XLSX_CELLS:
            raise ValueError("Worksheet dimensions exceed limits")
        yield row


@contextmanager
def open_import_workbook(data):
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True, keep_links=False)
    try:
        if len(wb.sheetnames) > MAX_XLSX_SHEETS:
            raise ValueError("Too many worksheets")
        yield wb
    finally:
        wb.close()


def parse(data):
    with open_import_workbook(data) as wb:
        return parse_year_sheets(wb)


def parse_saldo(data):
    with open_import_workbook(data) as wb:
        return parse_saldo_sheet(wb)


def parse_import(data):
    with open_import_workbook(data) as wb:
        rows, years = parse_year_sheets(wb)
        return rows, years, parse_saldo_sheet(wb)


def parse_saldo_sheet(wb):
    """Hoja 'Saldo total': fila de fechas arriba, una fila por cuenta."""
    ws = next((w for w in wb if w.title.strip().lower() == 'saldo total'), None)
    if not ws:
        return []
    dates, out = {}, []
    for r in bounded_rows(ws):
        if not dates:
            dates = {i: sdate(v) for i, v in enumerate(r) if i and sdate(v)}
            continue
        lab = str(r[0] or '').strip()
        if lab and not lab.lower().startswith('total'):
            for i, d in dates.items():
                n = num(r[i]) if i < len(r) else None
                if n is not None:
                    out.append((d, lab, n))
    return out


def finite_import_amount(value):
    if not math.isfinite(value):
        raise ValueError("Non-finite imported amount")
    return value


def num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return finite_import_amount(float(v))
    if isinstance(v, str):
        s = re.sub(r'[€\s*]', '', v)
        if re.fullmatch(r'-?\d{1,3}(\.\d{3})+(,\d+)?', s):
            return finite_import_amount(float(s.replace('.', '').replace(',', '.')))
        if re.fullmatch(r'-?\d+([.,]\d+)?', s):
            return finite_import_amount(float(s.replace(',', '.')))
    return None


def parse_year_sheets(wb):
    """Hojas '2024', '2025'... (plantilla Vertex42): bloques en MAYÚSCULAS (INCOME, HOME EXPENSES...),
    una fila por categoría y 12 columnas de meses. Crea un movimiento por categoría y mes."""
    out, years = [], []
    for ws in wb:
        t = ws.title.strip()
        if not re.fullmatch(r'20\d\d', t):
            continue
        years.append(t)
        sec = None
        for row in bounded_rows(ws):
            row = list(row) + [None] * 13
            lab = str(row[0] or '').strip()
            if not lab:
                continue
            if lab.isupper() and len(lab) > 3 and all(v in (None, '') for v in row[1:]):
                sec = lab
                continue
            if sec is None or re.match(r'(Total|Starting|NET|Projected)', lab, re.I):
                continue
            kind = 'ingreso' if sec == 'INCOME' else 'ahorro' if sec == 'SAVINGS' else 'gasto'
            name = f'Otros ({sec.title()})' if lab.lower() in ('other', 'otros') else lab
            for m in range(12):
                n = num(row[m + 1])
                if n:
                    out.append((f'{t}-{m + 1:02d}-01', kind, name, 'Total del mes (importado)', n, f'resumen:{t}'))
    return out, years


class RequestHandlers:
    """Shared application request handling, independent of HTTP transport."""

    def out(self, o, ct='application/json', status=200):
        b = o if isinstance(o, bytes) else json.dumps(o).encode()
        self.send_response(status)
        self.send_header('Content-Type', ct)
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        return json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        static = {
            **FRONTEND_STATIC,
            '/manifest.webmanifest': ('manifest.webmanifest', 'application/manifest+json'),
            '/icon.svg': ('icon.svg', 'image/svg+xml'),
            '/icon-192.png': ('icon-192.png', 'image/png'),
            '/icon-512.png': ('icon-512.png', 'image/png'),
            '/screenshot-mobile.png': ('screenshot-mobile.png', 'image/png'),
            '/screenshot-desktop.png': ('screenshot-desktop.png', 'image/png'),
            '/offline.html': ('offline.html', 'text/html; charset=utf-8'),
            '/sw.js': ('sw.js', 'application/javascript'),
            '/vendor/chartjs/chart.umd.js': ('vendor/chartjs/chart.umd.js', 'application/javascript'),
        }
        if u.path in static:
            filename, content_type = static[u.path]
            try:
                with open(os.path.join(BASE, filename), 'rb') as resource:
                    return self.out(resource.read(), content_type)
            except FileNotFoundError:
                return self.out({'error': 'Resource not found'}, status=404)
        with db() as c:
            if u.path.startswith('/api/'):
                generate(c)
            if u.path == '/':
                with open(os.path.join(BASE, 'index.html'), 'rb') as html:
                    return self.out(html.read(), 'text/html; charset=utf-8')
            if u.path == '/api/summary':
                r = c.execute("SELECT substr(date,1,4) y, substr(date,6,2) m, kind, category, SUM(amount) t "
                              "FROM tx GROUP BY 1,2,3,4").fetchall()
            elif u.path == '/api/tx':
                if q.get('tag'):
                    r = c.execute("SELECT * FROM tx WHERE (','||IFNULL(tags,'')||',') LIKE ? ORDER BY date DESC, id DESC",
                                  ('%,' + q['tag'][0] + ',%',)).fetchall()
                else:
                    r = c.execute("SELECT * FROM tx WHERE substr(date,1,7)=? ORDER BY date DESC, id DESC",
                                  (q.get('month', [''])[0],)).fetchall()
            elif u.path == '/api/cats':
                r = c.execute("SELECT category FROM tx UNION SELECT category FROM budget_schedule UNION SELECT category FROM budget_override UNION SELECT category FROM rec ORDER BY 1").fetchall()
                return self.out([x[0] for x in r])
            elif u.path == '/api/tags':
                ts = {t for x in c.execute("SELECT tags FROM tx WHERE tags<>''").fetchall() for t in x[0].split(',') if t}
                return self.out(sorted(ts))
            elif u.path == '/api/unassigned':
                return self.out({table: [dict(row) for row in c.execute(f'SELECT * FROM {table} ORDER BY id')
                                         if not assigned(row['kind'], row['account'], row['dest'])]
                                 for table in ('tx', 'rec')})
            elif u.path == '/api/networth':
                return self.out(networth(c))
            elif u.path == '/api/budget':
                month = q.get('month', [datetime.date.today().strftime('%Y-%m')])[0]
                if not valid_month(month):
                    return self.out({'error': 'Mes inválido.'}, status=400)
                return self.out(effective_budgets(c, month))
            elif u.path == '/api/goal_allocation':
                r = c.execute('SELECT a.*,g.name FROM goal_allocation a JOIN goal g ON g.id=a.goal_id ORDER BY date DESC,a.id DESC').fetchall()
            elif u.path == '/api/goal':
                accounts = {k.lower(): v[-1] for k, v in networth(c)['accounts'].items()}
                goals = [dict(g) for g in c.execute("SELECT * FROM goal ORDER BY id")]
                for g in goals:
                    g['allocations'] = [dict(a) for a in c.execute(
                        "SELECT * FROM goal_allocation WHERE goal_id=? ORDER BY date,id", (g['id'],))]
                    g['saved'] = round(g['saved'] + sum(a['amount'] for a in g['allocations']), 2)
                return self.out(goals)
            elif u.path in ('/api/balance', '/api/rule', '/api/rec', '/api/valuation'):
                r = c.execute(f"SELECT * FROM {u.path[5:]} ORDER BY 1").fetchall()
            else:
                return self.out([])
            self.out([dict(x) for x in r])

    def do_PUT(self):
        match = re.fullmatch(r'/api/tx/(\d+)', self.path)
        if not match:
            return self.out({'error': 'Movimiento no encontrado.'}, status=404)
        try:
            b = self.body()
        except (ValueError, UnicodeError):
            return self.out({'error': 'Datos inválidos.'}, status=400)
        if (not isinstance(b, dict) or not valid_date(b.get('date'))
                or not valid_amount(b.get('amount')) or b['amount'] <= 0
                or not all(isinstance(b.get(k), str) for k in ('category', 'concept', 'tags'))
                or not assigned(b.get('kind'), b.get('account'), b.get('dest'))):
            return self.out({'error': 'Revisa la fecha, importe y cuentas.'}, status=400)
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute("SELECT * FROM tx WHERE id=?", (match[1],)).fetchone()
            if row is None:
                return self.out({'error': 'Movimiento no encontrado.'}, status=404)
            if row['rec_id'] is not None and row['date'][:7] != b['date'][:7]:
                return self.out({'error': 'Un movimiento recurrente solo puede cambiar de día dentro del mismo mes.'}, status=400)
            before = reservation_shortfalls(c)
            c.execute("""UPDATE tx SET date=?,kind=?,category=?,concept=?,amount=?,tags=?,account=?,dest=?
                WHERE id=?""", (b['date'], b['kind'], b['category'].strip(), b['concept'], b['amount'],
                b['tags'], b['account'].strip(), (b.get('dest') or '').strip() if b['kind']=='ahorro' else '', match[1]))
            if worsens_reservations(c, before):
                c.rollback()
                return self.out({'error': 'Libera primero el dinero reservado para objetivos.'}, status=400)
        self.out({'ok': 1})

    def do_POST(self):
        p = self.path
        try:
            b = self.body()
        except (ValueError, UnicodeError):
            return self.out({'error': 'Datos inválidos.'}, status=400)
        if not isinstance(b, dict):
            return self.out({'error': 'Datos inválidos.'}, status=400)
        if p in ('/api/tx', '/api/balance', '/api/rec'):
            valid = valid_amount(b.get('amount'))
            if p != '/api/rec':
                valid = valid and valid_date(b.get('date'))
            if p == '/api/balance':
                valid = valid and isinstance(b.get('account'), str) and bool(b['account'].strip())
            else:
                valid = valid and b['amount'] > 0 and all(isinstance(b.get(k), str) for k in ('category', 'concept'))
            if p == '/api/tx':
                valid = valid and isinstance(b.get('tags', ''), str)
            if p == '/api/rec':
                start = b.get('start') or next_month()
                valid = valid and isinstance(start, str) and valid_date(start + '-01') and type(b.get('day')) is int and 1 <= b['day'] <= 31
            if not valid:
                return self.out({'error': 'Fecha o datos inválidos.'}, status=400)
        with db() as c:
            if p in ('/api/tx', '/api/rec'):
                if not assigned(b.get('kind'), b.get('account'), b.get('dest')):
                    return self.out({'error': 'Selecciona las cuentas requeridas.'}, status=400)
                b['account'] = b['account'].strip()
                b['dest'] = (b.get('dest') or '').strip() if b['kind'] == 'ahorro' else ''
            if p == '/api/tx':
                c.execute('BEGIN IMMEDIATE')
                before = reservation_shortfalls(c)
                cg, tg = apply_rules(c, b['concept'], b['category'].strip(), b.get('tags', ''))
                c.execute("INSERT INTO tx(date,kind,category,concept,amount,tags,account,dest,created) VALUES(?,?,?,?,?,?,?,?,?)",
                          (b['date'], b['kind'], cg, b['concept'], b['amount'], tg, b['account'], b['dest'], now()))
                if worsens_reservations(c, before):
                    c.rollback()
                    return self.out({'error': 'Libera primero el dinero reservado para objetivos.'}, status=400)
            elif p == '/api/assign_accounts':
                table = b.get('table')
                ids = b.get('ids')
                account = b.get('account')
                dest = b.get('dest')
                if (table not in ('tx', 'rec') or not isinstance(ids, list) or not ids
                        or any(type(i) is not int for i in ids)
                        or not isinstance(account, str) or not isinstance(dest, str)):
                    return self.out({'error': 'Selección inválida.'}, status=400)
                # Prevent a second request from assigning rows after our check.
                c.execute('BEGIN IMMEDIATE')
                rows = [c.execute(f'SELECT * FROM {table} WHERE id=?', (i,)).fetchone()
                        for i in dict.fromkeys(ids)]
                if any(row is None or assigned(row['kind'], row['account'], row['dest'])
                       or not assigned(row['kind'], account, dest) for row in rows):
                    return self.out({'error': 'Revisa las cuentas y los movimientos seleccionados.'}, status=400)
                for row in rows:
                    c.execute(f'UPDATE {table} SET account=?, dest=? WHERE id=?',
                              (account.strip(), dest.strip() if row['kind'] == 'ahorro' else '', row['id']))
                return self.out({'ok': 1, 'updated': len(rows)})
            elif p == '/api/import':
                try:
                    raw = decode_workbook(b['data'])
                    rows, years, bal = parse_import(raw)
                except Exception:
                    return self.out({'error': 'No se pudo leer el archivo XLSX o supera los límites permitidos.'}, status=400)
                populated_years = {row[5].split(':', 1)[1] for row in rows}
                if (not rows and not bal) or any(year not in populated_years for year in years):
                    return self.out({'error': 'El archivo contiene hojas sin movimientos importables. No se han sustituido los datos.'}, status=400)
                c.executemany("DELETE FROM tx WHERE source=?", [(f'resumen:{y}',) for y in years])
                c.executemany("INSERT INTO tx(date,kind,category,concept,amount,source) VALUES(?,?,?,?,?,?)", rows)
                if bal:
                    c.execute("DELETE FROM balance WHERE source='import'")
                    c.executemany("INSERT INTO balance(date,account,amount,source) VALUES(?,?,?,'import')", bal)
                return self.out({'n': len(rows), 'years': years, 'bal': len(bal)})
            elif p == '/api/wipe':
                if b.get('scope') not in ('all', 'imports'):
                    return self.out({'error': 'Ámbito de borrado inválido.'}, status=400)
                c.execute("DELETE FROM tx" if b['scope'] == 'all' else
                          "DELETE FROM tx WHERE source LIKE 'resumen:%' OR source LIKE 'import:%'")
                if b['scope'] == 'all':
                    c.execute("DELETE FROM rec")
                    c.execute("DELETE FROM rec_skip")
                c.execute("DELETE FROM balance" if b['scope'] == 'all' else "DELETE FROM balance WHERE source<>'manual'")
                try:
                    c.execute("DELETE FROM pending")
                except sqlite3.OperationalError:
                    pass
            elif p == '/api/budget':
                try:
                    save_budget(c, b)
                except ValueError as exc:
                    return self.out({'error': str(exc)}, status=400)
            elif p == '/api/balance':
                c.execute("INSERT INTO balance(date,account,amount,created) VALUES(?,?,?,?)", (b['date'], b['account'], b['amount'], now()))
            elif p == '/api/rule':
                pattern, category, tags = (b.get('pattern'), b.get('category'), b.get('tags'))
                if (not all(isinstance(value, str) for value in (pattern, category, tags))
                        or not pattern.strip() or not (category.strip() or tags.strip())):
                    return self.out({'error': 'Regla inválida.'}, status=400)
                c.execute("INSERT INTO rule(pattern,category,tags) VALUES(?,?,?)",
                          (pattern.strip(), category.strip(), tags.strip()))
            elif p == '/api/apply_rules':
                n = 0
                for t in c.execute("SELECT id,concept,category,tags FROM tx").fetchall():
                    cg, tg = apply_rules(c, t['concept'], t['category'], t['tags'] or '')
                    if (cg, tg) != (t['category'], t['tags'] or ''):
                        c.execute("UPDATE tx SET category=?, tags=? WHERE id=?", (cg, tg, t['id']))
                        n += 1
                return self.out({'n': n})
            elif p == '/api/goal':
                name, target, deadline, account = (b.get('name'), b.get('target'),
                                                   b.get('deadline', ''), b.get('account', ''))
                goal_id = b.get('id')
                if (not isinstance(name, str) or not name.strip()
                        or not valid_amount(target) or target <= 0
                        or (deadline != '' and not valid_date(deadline))
                        or not isinstance(account, str)
                        or (goal_id is not None and type(goal_id) is not int)):
                    return self.out({'error': 'Revisa el nombre, importe y fecha.'}, status=400)
                account = account.strip().lower()
                c.execute("BEGIN IMMEDIATE")
                old = c.execute("SELECT * FROM goal WHERE id=?", (goal_id,)).fetchone()
                if goal_id is not None and old is None:
                    return self.out({'error': 'Objetivo no encontrado.'}, status=404)
                accounts = {k.lower() for k in networth(c)['accounts']}
                if account and account not in accounts:
                    return self.out({'error': 'Cuenta inexistente.'}, status=400)
                if old:
                    c.execute("UPDATE goal SET name=?,target=?,deadline=?,account=? WHERE id=?",
                              (name.strip(), target, deadline, account, goal_id))
                else:
                    c.execute("INSERT INTO goal(name,target,deadline,account) VALUES(?,?,?,?)",
                              (name.strip(), target, deadline, account))
            elif p == '/api/goal_add':
                amount, goal_id, account, date = (b.get('amount'), b.get('id'),
                                                  b.get('account'), b.get('date'))
                if (not valid_amount(amount) or amount == 0 or type(goal_id) is not int
                        or not isinstance(account, str) or not valid_date(date)
                        or date != datetime.date.today().isoformat()):
                    return self.out({'error': 'Introduce cuenta, importe y fecha de hoy.'}, status=400)
                account = account.strip().lower()
                c.execute("BEGIN IMMEDIATE")
                goal = c.execute("SELECT * FROM goal WHERE id=?", (goal_id,)).fetchone()
                accounts = {k.lower(): v[-1] for k, v in networth(c)['accounts'].items()}
                if not goal or account not in accounts:
                    return self.out({'error': 'Cuenta u objetivo inexistente.'}, status=400)
                saved = goal['saved'] + c.execute(
                    "SELECT COALESCE(SUM(amount),0) FROM goal_allocation WHERE goal_id=?", (goal_id,)).fetchone()[0]
                remaining = max(0, round(goal['target'] - saved, 2))
                if amount > 0 and round(amount, 2) > remaining:
                    return self.out({'error': f'El objetivo admite como máximo {remaining:.2f} € adicionales.'}, status=400)
                reserved = c.execute("SELECT COALESCE(SUM(amount),0) FROM goal_allocation WHERE account=?", (account,)).fetchone()[0]
                allocated = c.execute("SELECT COALESCE(SUM(amount),0) FROM goal_allocation WHERE account=? AND goal_id=?", (account,goal_id)).fetchone()[0]
                if (amount > 0 and round(reserved+amount,2) > round(accounts[account],2)
                        or amount < 0 and round(allocated+amount,2) < 0):
                    return self.out({'error': 'Saldo libre o asignación insuficiente.'}, status=400)
                c.execute("INSERT INTO goal_allocation(goal_id,account,date,amount) VALUES(?,?,?,?)",
                          (goal_id,account,date,amount))
            elif p == '/api/account_type':
                name, kind = b.get('name'), b.get('kind')
                if not isinstance(name, str) or not name.strip() or kind not in ('cash', 'investment'):
                    return self.out({'error': 'Cuenta o tipo inválido.'}, status=400)
                c.execute("INSERT OR REPLACE INTO account_type VALUES(?,?)", (name.strip().lower(), kind))
            elif p == '/api/valuation':
                name, date, amount = b.get('account'), b.get('date'), b.get('amount')
                if (not isinstance(name, str) or not name.strip() or not valid_date(date)
                        or date > datetime.date.today().isoformat()
                        or not valid_amount(amount) or amount < 0):
                    return self.out({'error': 'Revisa la cuenta, fecha y valoración.'}, status=400)
                name = name.strip().lower()
                if not c.execute("SELECT 1 FROM account_type WHERE name=? AND kind='investment'", (name,)).fetchone():
                    return self.out({'error': 'Selecciona una cuenta de inversión.'}, status=400)
                c.execute("""INSERT INTO valuation(account,date,amount) VALUES(?,?,?)
                    ON CONFLICT(account,date) DO UPDATE SET amount=excluded.amount""", (name,date,amount))
            elif p == '/api/acct':
                name, locked = b.get('name'), b.get('locked')
                if (not isinstance(name, str) or not name.strip()
                        or type(locked) is not int or locked not in (0, 1)):
                    return self.out({'error': 'Cuenta o estado inválido.'}, status=400)
                c.execute("INSERT OR REPLACE INTO acct VALUES(?,?)", (name.strip().lower(), locked))
            elif p == '/api/rec':
                c.execute("INSERT INTO rec(kind,category,concept,amount,day,account,dest,start) VALUES(?,?,?,?,?,?,?,?)",
                          (b['kind'], b['category'], b['concept'], b['amount'], b['day'], b['account'], b['dest'],
                           b.get('start') or next_month()))
                generate(c)
            elif p == '/api/rename':
                old, new = b.get('old'), b.get('new')
                if not isinstance(old, str) or not isinstance(new, str) or not new.strip():
                    return self.out({'error': 'Categoría inválida.'}, status=400)
                c.execute("UPDATE tx SET category=? WHERE category=?", (new.strip(), old))
                c.execute("UPDATE rule SET category=? WHERE category=? AND pattern LIKE ?",
                          (new.strip(), old, N26_MERCHANT_RULE_PREFIX + '%'))
        self.out({'ok': 1})

    def do_DELETE(self):
        _, t, i = self.path.strip('/').split('/')
        if t in ('tx', 'balance', 'rule', 'goal', 'rec', 'valuation'):
            with db() as c:
                if t == 'tx':
                    c.execute('BEGIN IMMEDIATE')
                    before = reservation_shortfalls(c)
                    row = c.execute('SELECT rec_id,date FROM tx WHERE id=?', (i,)).fetchone()
                    if row and row['rec_id'] is not None:
                        c.execute('INSERT OR IGNORE INTO rec_skip VALUES(?,?)', (row['rec_id'], row['date'][:7]))
                if t == 'goal':
                    c.execute('DELETE FROM goal_allocation WHERE goal_id=?', (i,))
                if t == 'rec':
                    c.execute('DELETE FROM rec_skip WHERE rec_id=?', (i,))
                    c.execute("DELETE FROM tx WHERE rec_id=? AND substr(date,1,7)>=?",
                              (i, datetime.date.today().strftime('%Y-%m')))
                c.execute(f"DELETE FROM {t} WHERE id=?", (i,))
                if t == "tx" and worsens_reservations(c, before):
                    c.rollback()
                    return self.out({"error": "Libera primero el dinero reservado para objetivos."}, status=400)
        self.out({'ok': 1})


class H(RequestHandlers, BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass


def open_window():
    try:
        subprocess.Popen(f'start msedge --app={URL}', shell=True)
    except Exception:
        webbrowser.open(URL)


if __name__ == '__main__':
    init()
    try:
        srv = ThreadingHTTPServer(('127.0.0.1', PORT), H)
    except OSError:
        open_window()
        raise SystemExit
    open_window()
    srv.serve_forever()
