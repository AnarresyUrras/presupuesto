"""Bounded, review-first N26 CSV import for an authorized shared space.

The raw statement is not persisted. Source identifiers retain only SHA-256
fingerprints and occurrence numbers, so overlapping exports can be reuploaded.
"""
import base64
import binascii
from collections import Counter, defaultdict
import csv
import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import re
import unicodedata

import app

MAX_BYTES = 1024 * 1024
MAX_ROWS = 1000
MAX_TEXT = 1000
PREFIX = "import:n26:"
HEADERS = {"booking date", "value date", "partner name", "partner iban", "type",
           "payment reference", "account name", "amount (eur)", "original amount",
           "original currency", "exchange rate"}
REQUIRED = {"booking date", "partner name", "type", "payment reference", "account name", "amount (eur)"}
LEGACY_REQUIRED = {"date", "payee", "transaction type", "payment reference", "amount (eur)"}
LEGACY_HEADERS = LEGACY_REQUIRED | {"account number", "amount (foreign currency)", "type foreign currency", "exchange rate"}


def clean(value):
    return " ".join(unicodedata.normalize("NFC", value).split())


def canonical(value):
    return clean(value).casefold()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def booked_date(value):
    value = value.strip()
    if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", value):
        value = datetime.datetime.strptime(value, "%d.%m.%Y").date().isoformat()
    if not app.valid_date(value) or not 2000 <= int(value[:4]) <= 2100:
        raise ValueError("Invalid booking date")
    return value


def signed_cents(value):
    value = value.strip()
    if not re.fullmatch(r"[+-]?\d{1,9}(?:[.,]\d{1,2})?", value):
        raise ValueError("Invalid EUR amount")
    try:
        cents = int(Decimal(value.replace(",", ".")) * 100)
    except InvalidOperation as exc:
        raise ValueError("Invalid EUR amount") from exc
    if not cents:
        raise ValueError("Zero amount")
    return cents


def parse_statement(encoded):
    if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_BYTES + 2) // 3):
        raise ValueError("Invalid CSV size")
    try:
        raw = base64.b64decode(encoded, validate=True)
        text = raw.decode("utf-8-sig", errors="strict")
    except (binascii.Error, UnicodeError) as exc:
        raise ValueError("Invalid CSV encoding") from exc
    if not raw or len(raw)>MAX_BYTES or "\x00" in text:
        raise ValueError("Invalid CSV data")
    recognized = []
    for delimiter in (",", ";", "\t"):
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        try:
            header = [canonical(x) for x in next(reader)]
        except (StopIteration, csv.Error):
            continue
        columns = set(header)
        modern = REQUIRED <= columns <= HEADERS
        legacy = LEGACY_REQUIRED <= columns <= LEGACY_HEADERS
        if len(header) == len(columns) and (modern or legacy):
            recognized.append((reader, header, modern))
    if len(recognized) != 1:
        raise ValueError("Unknown N26 CSV header")
    reader, header, modern = recognized[0]
    rows, counts, statement_accounts = [], Counter(), set()
    for i, record in enumerate(reader, 2):
        if i > MAX_ROWS + 1:
            raise ValueError("Too many CSV rows")
        if not record or all(not x.strip() for x in record):
            continue
        if len(record) != len(header) or any(len(x)>MAX_TEXT for x in record):
            raise ValueError("Invalid CSV row")
        fields = dict(zip(header, record))
        date = booked_date(fields["booking date" if modern else "date"])
        cents = signed_cents(fields["amount (eur)"])
        partner = clean(fields["partner name" if modern else "payee"])
        reference = clean(fields["payment reference"])
        transaction_type = clean(fields["type" if modern else "transaction type"])
        if not transaction_type:
            raise ValueError("Missing transaction type")
        if modern:
            account_name = clean(fields["account name"])
            if not account_name:
                raise ValueError("Missing statement account")
            statement_accounts.add(account_name)
        # Do not keep IBAN, foreign amounts or exchange rates. The booking date
        # and signed EUR amount, counterparty/reference/type establish identity.
        identity = digest([date, cents, canonical(partner), canonical(reference), canonical(transaction_type)])
        counts[identity] += 1
        source = f"{PREFIX}{identity}:{counts[identity]}"
        concept = " · ".join(dict.fromkeys(x for x in (partner, reference) if x)) or transaction_type
        rows.append(dict(key=source, date=date, cents=cents, concept=concept, transaction_type=transaction_type, merchant=canonical(partner)))
    if not rows or len(statement_accounts)>1:
        raise ValueError("Empty or multi-account CSV")
    return rows, next(iter(statement_accounts), None)


def accounts(conn):
    names = conn.execute("""SELECT name FROM account_type WHERE kind='cash'
       UNION SELECT account FROM balance
       UNION SELECT account FROM tx
       UNION SELECT dest FROM tx WHERE kind='ahorro'
       UNION SELECT account FROM rec
       UNION SELECT dest FROM rec WHERE kind='ahorro'""").fetchall()
    investments = {canonical(r[0]) for r in conn.execute("SELECT name FROM account_type WHERE kind='investment'")}
    result = {}
    for row in names:
        if isinstance(row[0], str) and row[0].strip() and canonical(row[0]) not in investments:
            result.setdefault(canonical(row[0]), row[0].strip())
    return result


def account_effect(row, account):
    effect = 0
    if canonical(row['account'] or '') == account:
        effect += row['amount'] if row['kind']=='ingreso' else -row['amount']
    if row['kind']=='ahorro' and canonical(row['dest'] or '') == account:
        effect += row['amount']
    try:
        return int(Decimal(str(effect)).quantize(Decimal('0.01')) * 100)
    except (InvalidOperation, ValueError):
        return None


def plan(conn, account, encoded):
    if not isinstance(account, str) or len(account)>100 or canonical(account) not in accounts(conn):
        raise ValueError("Choose an existing bank account")
    account = accounts(conn)[canonical(account)]
    target = canonical(account)
    parsed, statement_name = parse_statement(encoded)
    # Scope is the selected database and account. A source previously imported
    # to another account is ambiguous: do not import the same bank record twice.
    candidates = defaultdict(list)
    previous_sources = {}
    for existing in conn.execute("SELECT id,date,kind,category,concept,amount,source,account,dest FROM tx WHERE date BETWEEN ? AND ? OR source LIKE 'import:n26:%'",
                                 (min(r['date'] for r in parsed), max(r['date'] for r in parsed))):
        if (existing['source'] or '').startswith(PREFIX):
            previous_sources.setdefault(existing['source'], []).append(existing)
        if existing['kind'] not in ('ingreso','gasto','ahorro'):
            continue
        effect = account_effect(existing, target)
        if effect:
            candidates[(existing['date'], effect)].append(existing)
    remembered = {r['pattern'][len(app.N26_MERCHANT_RULE_PREFIX):]:r['category']
                  for r in conn.execute("SELECT pattern,category FROM rule WHERE pattern LIKE ? ORDER BY id",
                                        (app.N26_MERCHANT_RULE_PREFIX+'%',)) if r['category']}
    # When a partially classified statement is uploaded again, use only its
    # exact previously imported N26 rows and their current categories. Never
    # infer from ambiguous manual matches or free-text descriptions.
    prior_categories=defaultdict(set)
    for row in parsed:
        if not row['merchant']:
            continue
        for prev in previous_sources.get(row['key'], []):
            category=clean(prev['category'] or '')
            if target in {canonical(prev['account'] or ''),canonical(prev['dest'] or '')} and category and category!='Sin categoría':
                prior_categories[row['merchant']].add(category)
    result, legacy_rows = [], []
    for row in parsed:
        prior = previous_sources.get(row['key'], [])
        if prior and any(target not in {canonical(x['account'] or ''), canonical(x['dest'] or '')} for x in prior):
            raise ValueError("Statement was imported to another account")
        # Distinct repeated N26 rows are preserved by occurrence ordinal. Only
        # manual/recurring/other imported entries are possible duplicates.
        possible = [dict(id=x['id'], concept=x['concept'] or '', category=x['category'] or '')
                    for x in candidates[(row['date'],row['cents'])]
                    if not (x['source'] or '').startswith(row['key'].rsplit(':',1)[0]+':')]
        learned = remembered.get(row['merchant']) if row['merchant'] else None
        previous=prior_categories.get(row['merchant'],set())
        inferred=next(iter(previous)) if not learned and len(previous)==1 else None
        legacy_category,tags = app.apply_rules(conn,row['concept'],'','')
        status='duplicate' if prior else 'possible' if possible else 'new'
        metadata=dict(status=status,candidates=possible[:5],candidate_count=len(possible))
        legacy_rows.append(dict(**{k:v for k,v in row.items() if k!='merchant'},**metadata,category=legacy_category,tags=tags))
        category=learned or inferred or legacy_category
        if prior:
            # The duplicate is already stored, so display its actual category.
            category=prior[0]['category'] or 'Sin categoría'
        result.append(dict(**row, **metadata,category=category,tags=tags,remembered=bool(learned),inferred=bool(inferred)))
    dates = {row['date'] for row in parsed}
    same_day = sorted({r[0] for r in conn.execute("SELECT date,account FROM balance")
                       if canonical(r[1] or '')==target and r[0] in dates})
    summary = dict(account=account, statement_account=statement_name, rows=result,
                   same_day_snapshots=same_day,
                   aggregate_overlap=bool(conn.execute("SELECT 1 FROM tx WHERE source LIKE 'resumen:%' AND substr(date,1,7) BETWEEN ? AND ? LIMIT 1",
                        (min(r['date'][:7] for r in parsed),max(r['date'][:7] for r in parsed))).fetchone()))
    # Preserve the old confirmation protocol for a review that is already
    # open during deployment. Its exact old deduplication state still has to
    # match, and it cannot create learned suggestions without a new opt-in.
    summary['legacy_review_id'] = digest({**summary,'rows':legacy_rows})
    summary['review_id'] = digest(summary)
    return summary


def handle_n26(request, path):
    """Called exclusively under cloud_financial's shared-space authorization."""
    try:
        body = request.body()
        allowed = {"account","data"} | ({"review_id","selected"} if path.endswith('/commit') else set())
        if not isinstance(body,dict) or set(body)!=allowed:
            raise ValueError("Invalid import request")
        with app.db() as conn:
            # Preview itself must not generate recurring records or change data.
            conn.execute('BEGIN IMMEDIATE' if path.endswith('/commit') else 'BEGIN')
            review = plan(conn,body['account'],body['data'])
            if path.endswith('/preview'):
                return request.out(review)
            selected=body['selected']
            if not isinstance(selected,list) or not selected or len(selected)>MAX_ROWS:
                raise ValueError("Invalid selection")
            legacy = all(isinstance(choice,dict) and 'remember' not in choice for choice in selected)
            if body['review_id']!=review['review_id'] and not (legacy and body['review_id']==review['legacy_review_id']):
                return request.out({'error':'Los movimientos han cambiado. Revisa de nuevo el extracto.'},status=409)
            by_key={r['key']:r for r in review['rows']}
            seen=set()
            prepared=[]
            learn=defaultdict(set)
            for choice in selected:
                if (not isinstance(choice,dict) or set(choice) not in ({'key','category','allow_possible'},{'key','category','allow_possible','remember'}) or
                    type(choice.get('remember',False)) is not bool or
                    not isinstance(choice['key'],str) or not isinstance(choice['category'],str) or len(choice['category'])>120 or
                    type(choice['allow_possible']) is not bool):
                    raise ValueError("Invalid selection")
                row=by_key.get(choice['key'])
                if not row or choice['key'] in seen or row['status']=='duplicate' or (row['status']=='possible' and not choice['allow_possible']):
                    raise ValueError("Duplicate or ambiguous selection")
                seen.add(choice['key'])
                category=clean(choice['category']) or 'Sin categoría'
                if choice.get('remember') and row['merchant'] and category!='Sin categoría':
                    learn[row['merchant']].add(category)
                prepared.append((row['date'],'ingreso' if row['cents']>0 else 'gasto',category,row['concept'],abs(row['cents'])/100,
                                 row['key'],row['tags'],review['account']))
            before=app.reservation_shortfalls(conn)
            # Date-only bank records are treated as covered by a snapshot on
            # that date, not as post-snapshot manual movements. No balance rows
            # are created or overwritten.
            conn.executemany("INSERT INTO tx(date,kind,category,concept,amount,source,tags,account,dest,created) VALUES(?,?,?,?,?,?,?,?,'',NULL)",prepared)
            if app.worsens_reservations(conn,before):
                conn.rollback()
                return request.out({'error':'Libera primero el dinero reservado para objetivos.'},status=400)
            saved,conflicts=0,0
            for merchant,categories in learn.items():
                if len(categories)!=1:
                    # No guessing when two selected entries propose different
                    # categories for the same merchant. Keep any previous rule.
                    conflicts+=1
                    continue
                pattern=app.N26_MERCHANT_RULE_PREFIX+merchant
                category=next(iter(categories))
                existing=conn.execute('SELECT id FROM rule WHERE pattern=? ORDER BY id',(pattern,)).fetchall()
                if existing:
                    conn.execute('UPDATE rule SET category=? WHERE pattern=?',(category,pattern))
                else:
                    conn.execute("INSERT INTO rule(pattern,category,tags) VALUES(?,?,'')",(pattern,category))
                saved+=1
            conn.commit()
            return request.out({'imported':len(prepared),'last_month':max(x[0][:7] for x in prepared),'remembered':saved,'suggestion_conflicts':conflicts})
    except (ValueError,TypeError,KeyError,csv.Error,UnicodeError,OverflowError):
        # Never echo statement data, raw content or parsing exception text.
        return request.out({'error':'CSV de N26 o selección no válidos. Comprueba el formato, la cuenta y los posibles duplicados.'},status=400)
