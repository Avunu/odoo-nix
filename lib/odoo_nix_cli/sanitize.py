"""`odoo db sanitize`: take the people out of a copy of a production database.

Odoo's neutralize stops a copy from acting (mail, crons, payments); it leaves
every name and record as it was. This blanks or fakes the data itself, so that a
copy can go to someone who may not see the original.

It denies by default. Every column that can hold text is blanked unless a rule
keeps or fakes it, so a field nobody has thought about loses its contents rather
than leaking them. Numbers, dates, booleans, selections and relations stay: they
are what makes a copy worth having. The rules are sanitize.toml beside this
file, then <module>/data/sanitize.toml of each installed module, in dependency
order, the later winning -- the shape of Odoo's own data/neutralize.sql.

Everything happens in one transaction, and before it commits the columns that
were kept are searched for the values that were replaced. Anything found rolls
the whole of it back. What is found is reported by place and never by value: the
report ends up in logs.

No Odoo import: this needs a psycopg2 connection and nothing else, and is
tested that way (tests/test_sanitize.py).
"""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
import tomllib
import uuid
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from itertools import pairwise
from pathlib import Path

BUILTIN_RULES = Path(__file__).with_name("sanitize.toml")
#: What every user's password is afterwards.
DEV_PASSWORD = "admin"

KINDS = (
    "name",
    "firstname",
    "lastname",
    "email",
    "phone",
    "street",
    "city",
    "zip",
    "number",
    "code",
    "blank",
)
#: Odoo field types whose values are not free text, whatever the column's type
#: (a company-dependent many2one is a jsonb column; a selection is a varchar).
STRUCTURED = {
    "boolean",
    "date",
    "datetime",
    "float",
    "integer",
    "many2one",
    "many2one_reference",
    "monetary",
    "reference",
    "selection",
}


class SanitizeError(Exception):
    """The database was not sanitized. The text never holds its data."""


@dataclass
class Rules:
    """One sanitize.toml."""

    source: str
    keep: list[str] = field(default_factory=list)
    clear: list[str] = field(default_factory=list)
    empty: list[str] = field(default_factory=list)
    allow: list[str] = field(default_factory=list)
    fake: dict[str, str] = field(default_factory=dict)

    @classmethod
    def parse(cls, text: str, source: str) -> Rules:
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise SanitizeError(f"{source}: {exc}") from None
        unknown = sorted(set(data) - {"keep", "clear", "empty", "allow", "fake"})
        if unknown:
            raise SanitizeError(f"{source}: unknown key {', '.join(unknown)}")
        for key in ("keep", "clear", "empty", "allow"):
            value = data.get(key, [])
            if not isinstance(value, list) or not all(
                isinstance(v, str) for v in value
            ):
                raise SanitizeError(f"{source}: {key} must be a list of strings")
        fake = data.get("fake", {})
        if not isinstance(fake, dict):
            raise SanitizeError(f"{source}: fake must be a table")
        for pattern in [*data.get("keep", []), *data.get("clear", []), *fake]:
            if pattern.count(".") != 1:
                raise SanitizeError(f'{source}: "{pattern}" is not "table.column"')
        for pattern in data.get("keep", []):
            # Would turn deny-by-default off for the whole database.
            if not pattern.replace("*", "").replace("?", "").strip("."):
                raise SanitizeError(f'{source}: keep = "{pattern}" keeps everything')
        for pattern, kind in fake.items():
            if kind not in KINDS:
                raise SanitizeError(
                    f'{source}: "{pattern}" = "{kind}": expected one of {", ".join(KINDS)}'
                )
        return cls(source, **data)

    def action(self, table: str, column: str) -> str | None:
        """What this file says of a column, the most careful answer first."""
        name = f"{table}.{column}"
        if any(fnmatchcase(name, p) for p in self.clear):
            return "clear"
        # A literal pattern says more than a wildcard one.
        for pattern in sorted(self.fake, key=lambda p: ("*" in p or "?" in p, p)):
            if fnmatchcase(name, pattern):
                return self.fake[pattern]
        if any(fnmatchcase(name, p) for p in self.keep):
            return "keep"
        return None


def builtin_rules() -> Rules:
    return Rules.parse(BUILTIN_RULES.read_text(), "odoo-nix")


@dataclass(frozen=True)
class Column:
    schema: str
    table: str
    name: str
    #: pg_type.typcategory: S string, U user (json, bytea, uuid), A array, …
    category: str
    type: str
    limit: int | None
    not_null: bool
    ttype: str | None
    has_id: bool
    unique: bool = False

    @property
    def free(self) -> bool:
        """Whether it can hold something somebody wrote."""
        return self.ttype not in STRUCTURED and self.category not in "BDNTP"


@dataclass
class Plan:
    empty: list[tuple[str, str]]
    #: (column, action), the action one of KINDS, "clear", "keep".
    columns: list[tuple[Column, str]]
    allow: list[str]

    def by(self, *actions: str) -> list[tuple[Column, str]]:
        return [(c, a) for c, a in self.columns if a in actions]


_COLUMNS = """
SELECT n.nspname, c.relname, a.attname, y.typcategory, y.typname,
       CASE WHEN y.typname IN ('varchar', 'bpchar') AND a.atttypmod > 4
            THEN a.atttypmod - 4 END,
       a.attnotnull,
       bool_or(i.attname IS NOT NULL),
       EXISTS (SELECT 1 FROM pg_index x
                WHERE x.indrelid = c.oid AND x.indisunique AND a.attnum = ANY (x.indkey))
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
  JOIN pg_type y ON y.oid = a.atttypid
  LEFT JOIN pg_attribute i ON i.attrelid = c.oid AND i.attname = 'id'
 WHERE c.relkind IN ('r', 'p') AND NOT c.relispartition
   AND a.attgenerated = ''
   AND n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema'
   AND NOT EXISTS (SELECT 1 FROM pg_depend d
                    WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid
                      AND d.deptype = 'e')
 GROUP BY 1, 2, 3, 4, 5, 6, 7, c.oid, a.attnum
 ORDER BY 1, 2, a.attnum
"""

_FOREIGN_KEYS = """
SELECT k.conname, rn.nspname, r.relname, a.attname, a.attnotnull,
       tn.nspname, t.relname, pg_get_constraintdef(k.oid)
  FROM pg_constraint k
  JOIN pg_class r ON r.oid = k.conrelid JOIN pg_namespace rn ON rn.oid = r.relnamespace
  JOIN pg_class t ON t.oid = k.confrelid JOIN pg_namespace tn ON tn.oid = t.relnamespace
  JOIN pg_attribute a ON a.attrelid = r.oid AND a.attnum = k.conkey[1]
 WHERE k.contype = 'f' AND k.conparentid = 0
"""


def _query(cr, statement, args=None) -> list[tuple]:
    cr.execute(statement, args)
    return cr.fetchall()


def read_columns(cr) -> list[Column]:
    """Every column of every table that is not PostgreSQL's or an extension's."""
    ttypes: dict[tuple[str, str], str] = {}
    for model, name, ttype in _query(
        cr, "SELECT model, name, ttype FROM ir_model_fields WHERE store ORDER BY id"
    ):
        key = (model.replace(".", "_"), name)
        # Two models on one table name: believe the one that holds text.
        if ttypes.get(key, "selection") in STRUCTURED:
            ttypes[key] = ttype
    return [
        Column(*row[:7], ttypes.get((row[1], row[2])), *row[7:])
        for row in _query(cr, _COLUMNS)
    ]


def make_plan(cr, rules: Iterable[Rules]) -> Plan:
    rules = list(rules)
    columns = read_columns(cr)
    tables = sorted({(c.schema, c.table) for c in columns})
    patterns = [p for r in rules for p in r.empty]
    empty = {t for t in tables if any(fnmatchcase(t[1], p) for p in patterns)}
    # A row that must point at an emptied one goes too.
    foreign = _query(cr, _FOREIGN_KEYS)
    grew = True
    while grew:
        grew = False
        for _k, rs, rt, _c, required, ts, tt, _d in foreign:
            if required and (ts, tt) in empty and (rs, rt) not in empty:
                empty.add((rs, rt))
                grew = True
    chosen = []
    for column in columns:
        if (column.schema, column.table) in empty:
            continue
        action = None
        for source in reversed(rules):
            action = source.action(column.table, column.name)
            if action:
                break
        if not column.free:
            # A number or a date goes only when it is named.
            if action == "clear":
                chosen.append((column, action))
            continue
        chosen.append((column, action or "blank"))
    return Plan(sorted(empty), chosen, [a for r in rules for a in r.allow])


# --- What replaces a value ---------------------------------------------------

#: Invented on purpose: a real surname in this list would be somebody's.
# fmt: off
_FIRST = [
    "Ada", "Alba", "Arlo", "Bea", "Boyd", "Cato", "Cleo", "Cora", "Dax", "Dora",
    "Edda", "Enzo", "Esme", "Ezra", "Faye", "Finn", "Gia", "Hugo", "Ida", "Ines",
    "Ivo", "Jada", "Jude", "Kai", "Lena", "Levi", "Lola", "Luca", "Mara", "Milo",
    "Nell", "Nico", "Noor", "Odin", "Opal", "Otto", "Pia", "Remy", "Rhea", "Saul",
    "Skye", "Theo", "Uma", "Vera", "Wade", "Wren", "Yara", "Zane", "Zeke", "Zora",
]
_LAST_A = [
    "Amber", "Ash", "Birch", "Bram", "Cinder", "Clover", "Copper", "Dusk", "Elder",
    "Ember", "Fable", "Fern", "Flint", "Frost", "Hazel", "Hollow", "Juniper", "Lark",
    "Linden", "Maple", "Marsh", "Mock", "Moss", "Nettle", "Onyx", "Pebble", "Quill",
    "Raven", "Reed", "Rowan", "Rune", "Sable", "Sample", "Sorrel", "Tansy", "Test",
    "Thistle", "Umber", "Willow", "Wisp",
]
_LAST_B = [
    "bell", "bottom", "bury", "combe", "croft", "dale", "fold", "garth", "hurst",
    "ley", "mere", "mont", "ridge", "stead", "thwaite", "wick",
]
_CITIES = [
    "Sampleton", "Testbury", "Mockford", "Dummerville", "Fakenham-on-Test",
    "Port Fixture", "New Example",
]
# fmt: on

# value -> replacement, in SQL so that a table is one UPDATE. md5 is a mixer
# here, not a protection: the salt is random, used once and kept nowhere.
_FAKE_FUNCTION = """
CREATE FUNCTION pg_temp.odoo_nix_fake(kind text, value text) RETURNS text
LANGUAGE plpgsql IMMUTABLE AS $body$
DECLARE
  norm text := lower(btrim(regexp_replace(value, '\\s+', ' ', 'g')));
  h text; f text; l text; out text := ''; ch text;
  a int; b int; c int;
  first text[] := %(first)s; last_a text[] := %(last_a)s;
  last_b text[] := %(last_b)s; cities text[] := %(cities)s;
BEGIN
  -- Nothing to hide, or a template's expression, which holds no value.
  IF value IS NULL OR norm = '' OR (kind = 'email' AND value LIKE '%%{{%%') THEN
    RETURN value;
  END IF;
  IF kind IN ('phone', 'number') THEN
    norm := regexp_replace(norm, '[^0-9a-z]', '', 'g');
  ELSIF kind = 'email' THEN
    norm := coalesce(substring(norm from '[^\\s<>"]+@[^\\s<>"]+'), norm);
  END IF;
  IF kind IN ('name', 'firstname', 'lastname') THEN
    -- Word by word, so that a first name, a last name and the two together agree
    -- and a family keeps one name. "Company, First Last" is the person,
    -- "Last, First" is turned round.
    IF kind = 'name' AND norm ~ ',\\s*\\S' THEN
      f := btrim(split_part(norm, ',', 2));
      norm := CASE WHEN f LIKE '%% %%' THEN f ELSE f || ' ' || btrim(split_part(norm, ',', 1)) END;
    END IF;
    f := split_part(norm, ' ', 1);
    l := substring(norm from '[^ ]+$');
    h := md5(%(salt)s || f);
    f := first[1 + ('x' || substr(h, 1, 7))::bit(28)::int %% cardinality(first)];
    h := md5(%(salt)s || l);
    l := last_a[1 + ('x' || substr(h, 1, 7))::bit(28)::int %% cardinality(last_a)]
      || last_b[1 + ('x' || substr(h, 8, 7))::bit(28)::int %% cardinality(last_b)];
    RETURN CASE WHEN kind = 'firstname' THEN f
      WHEN kind = 'lastname' OR norm NOT LIKE '%% %%' THEN l ELSE f || ' ' || l END;
  END IF;
  IF kind = 'code' THEN
    -- The same shape: a letter for a letter, a digit for a digit.
    h := md5(%(salt)s || regexp_replace(norm, '[^0-9a-z]', '', 'g'));
    FOR i IN 1..length(value) LOOP
      ch := substr(value, i, 1);
      a := ('x' || substr(md5(h || i), 1, 7))::bit(28)::int;
      out := out || CASE WHEN ch ~ '[0-9]' THEN (a %% 10)::text
        WHEN ch ~ '[a-z]' THEN chr(97 + a %% 26)
        WHEN ch ~ '[^[:alnum:]]' THEN ch ELSE chr(65 + a %% 26) END;
    END LOOP;
    RETURN out;
  END IF;
  h := md5(%(salt)s || norm);
  a := ('x' || substr(h, 1, 7))::bit(28)::int;
  b := ('x' || substr(h, 8, 7))::bit(28)::int;
  c := ('x' || substr(h, 15, 7))::bit(28)::int;
  RETURN CASE kind
    WHEN 'email' THEN 'user-' || substr(h, 1, 12) || '@example.com'
    WHEN 'phone' THEN '+1555' || lpad((a %% 10000000)::text, 7, '0')
    WHEN 'street' THEN (1 + a %% 9999)::text || ' '
      || last_a[1 + b %% cardinality(last_a)] || ' Example Street'
    WHEN 'city' THEN cities[1 + a %% cardinality(cities)]
    WHEN 'zip' THEN '00000'
    WHEN 'number' THEN '000' || lpad(a::text, 9, '0')
  END;
END $body$
"""


def _expression(column: Column, action: str):
    """The SQL that replaces a column's value."""
    from psycopg2 import sql

    name = sql.Identifier(column.name)
    json = column.type in ("json", "jsonb")
    if action not in ("blank", "clear"):
        # A translated field is {"en_US": "…", …}; one language is enough.
        value = (
            sql.SQL(
                "CASE WHEN jsonb_typeof({c}::jsonb) = 'object' THEN "
                "coalesce({c}::jsonb->>'en_US', (SELECT min(v) FROM jsonb_each_text({c}::jsonb) e(k, v))) "
                "ELSE {c}::text END"
            ).format(c=name)
            if json
            else sql.SQL("{}::text").format(name)
        )
        new = sql.SQL("pg_temp.odoo_nix_fake({}, {})").format(
            sql.Literal(action), value
        )
        if column.unique and column.has_id and action in ("name", "code", "street"):
            # Two real values can share a fake, which a unique index refuses. Not
            # so a long code, such as a uuid, that other columns may repeat.
            new = sql.SQL(
                "(SELECT CASE WHEN {k} AND length(f) >= 12 THEN f ELSE f || {d} || id END "
                "FROM (SELECT {n} AS f) q)"
            ).format(
                k=sql.Literal(action == "code"),
                d=sql.Literal("-" if action == "code" else " "),
                n=new,
            )
    elif column.not_null or column.name in ("name", "display_name", "complete_name"):
        # What a list or a form is unreadable without: say which row it is.
        if not column.free:
            raise SanitizeError(
                f"{column.table}.{column.name} cannot be cleared: it is required and not text"
            )
        label = column.table.replace("_", " ")
        if column.has_id:
            new = sql.SQL("{} || id").format(sql.Literal(f"{label} "))
        else:
            new = sql.Literal("")
    else:
        return sql.SQL("NULL")
    if json:
        return sql.SQL(
            "CASE WHEN {c} IS NOT NULL THEN jsonb_build_object('en_US', {n})::{t} END"
        ).format(c=name, n=new, t=sql.Identifier(column.type))
    if column.category == "A":
        return sql.SQL("'{}'")
    if column.type == "bytea":
        return sql.SQL("''::bytea")
    if column.type == "uuid":
        return sql.SQL("gen_random_uuid()")
    if column.limit:
        new = sql.SQL("left({}, {})").format(new, sql.Literal(column.limit))
    return sql.SQL("CASE WHEN {c} IS NOT NULL THEN ({n})::{t} END").format(
        c=name, n=new, t=sql.Identifier(column.type)
    )


# --- Looking for what should be gone -------------------------------------------

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"\+?\(?\d[\d\s().+/-]{7,}\d")
_WORD = re.compile(r"\w+")
_CODE = re.compile(r"[\w-]+")
_TAG = re.compile(r"<[^>]*>")
#: Longest run of words compared; a longer value is known by its first words.
_WORDS = 6


def _digits(text: str) -> str:
    # The last ten: with or without a country code is the same number.
    return re.sub(r"\D", "", text)[-10:]


class Known:
    """The real values, in the forms a text could repeat them in."""

    def __init__(self, allow: Iterable[str] = ()):
        self.emails: set[str] = set()
        self.numbers: set[str] = set()
        self.codes: set[str] = set()
        #: first two words -> the whole runs that start with them
        self.phrases: dict[tuple[str, str], set[tuple[str, ...]]] = {}
        allow = [a.lower() for a in allow]
        self.allow = {tuple(_WORD.findall(a)) for a in allow}
        self.allow_codes = set(allow)
        self.allow_emails = {a for a in allow if "@" in a}

    def add(self, kind: str, value: str) -> None:
        if kind == "email":
            found = {m.lower() for m in _EMAIL.findall(value)}
            self.emails |= found - self.allow_emails
        elif kind in ("phone", "number"):
            number = _digits(value)
            if len(number) >= 7:
                self.numbers.add(number)
        elif kind == "code":
            # Short or all letters, a code is a word like any other.
            code = value.lower()
            if (
                len(code) >= 5
                and re.search(r"\d", code)
                and code not in self.allow_codes
            ):
                self.codes.add(code)
        elif kind in ("name", "street"):
            words = tuple(_WORD.findall(value.lower()))[:_WORDS]
            # One word, or "Main Street", is as likely to be a coincidence.
            if len(words) >= (3 if kind == "street" else 2) and words not in self.allow:
                self.phrases.setdefault(words[:2], set()).add(words)

    def find(self, text: str) -> str | None:
        """What kind of real value a text repeats."""
        if "@" in text and any(m.lower() in self.emails for m in _EMAIL.findall(text)):
            return "email"
        if any(_digits(m) in self.numbers for m in _PHONE.findall(text)):
            return "phone or account number"
        if self.codes and any(w.lower() in self.codes for w in _CODE.findall(text)):
            return "code"
        if self._phrase(text):
            return "name or address"
        # Markup between the words: "<b>Ada</b> Birchbell".
        if "<" in text and self._phrase(_TAG.sub(" ", text)):
            return "name or address"
        return None

    def _phrase(self, text: str) -> bool:
        words = [w.lower() for w in _WORD.findall(text)]
        for i, pair in enumerate(pairwise(words)):
            for phrase in self.phrases.get(pair, ()):
                if tuple(words[i : i + len(phrase)]) == phrase:
                    return True
        return False


#: Rows whose text is a module's source file, by Odoo's own account of it: a
#: view nobody has edited, a module's manifest, a model or field made in code.
_SHIPPED = {
    "ir_model": "state = 'base'",
    "ir_model_fields": "state = 'base'",
    "ir_module_module": "true",
    "ir_ui_view": "arch_fs IS NOT NULL AND NOT coalesce(arch_updated, false)",
}


def _stream(
    cr, column: Column, *, distinct: bool = False, skip: str = "false"
) -> Iterator[tuple]:
    """A column's texts, a batch at a time: (id or None, text)."""
    from psycopg2 import sql

    ident = sql.SQL("id" if column.has_id and not distinct else "NULL")
    named = cr.connection.cursor(name=f"odoo_nix_{secrets.token_hex(4)}")
    named.itersize = 5000
    try:
        named.execute(
            sql.SQL(
                "SELECT {d} {i}, {c}::text FROM {s}.{t} WHERE {c} IS NOT NULL AND NOT ({k})"
            ).format(
                k=sql.SQL(skip),
                d=sql.SQL("DISTINCT" if distinct else ""),
                i=ident,
                c=sql.Identifier(column.name),
                s=sql.Identifier(column.schema),
                t=sql.Identifier(column.table),
            )
        )
        yield from named
    finally:
        named.close()


def _collect(cr, plan: Plan) -> Known:
    known = Known(plan.allow)
    for column, action in plan.by("name", "email", "phone", "number", "street", "code"):
        for _id, value in _stream(cr, column, distinct=True):
            known.add(action, value)
    return known


def find_leaks(cr, plan: Plan, known: Known) -> list[str]:
    """Where a kept column repeats a real value: "table.column: kind (3 rows, id 7)"."""
    leaks = []
    for column, _action in plan.by("keep"):
        if column.type == "bytea":
            continue
        hits: dict[str, list] = {}
        for ident, text in _stream(
            cr, column, skip=_SHIPPED.get(column.table, "false")
        ):
            kind = known.find(text)
            if kind:
                hits.setdefault(kind, []).append(ident)
        for kind, ids in hits.items():
            where = f", first id {ids[0]}" if ids[0] is not None else ""
            leaks.append(
                f"{column.table}.{column.name}: {kind} ({len(ids)} row(s){where})"
            )
    return leaks


# --- The work ------------------------------------------------------------------


def _empty(cr, plan: Plan) -> None:
    """TRUNCATE the emptied tables together. A foreign key into them from a table
    that stays is nulled, dropped for the TRUNCATE (which refuses on the
    constraint's existence, not on a row) and put back."""
    from psycopg2 import sql

    if not plan.empty:
        return
    gone = set(plan.empty)
    restore = []
    for con, rs, rt, col, _required, ts, tt, definition in _query(cr, _FOREIGN_KEYS):
        if (ts, tt) not in gone or (rs, rt) in gone:
            continue
        table = sql.SQL("{}.{}").format(sql.Identifier(rs), sql.Identifier(rt))
        cr.execute(
            sql.SQL("ALTER TABLE {} DROP CONSTRAINT {}").format(
                table, sql.Identifier(con)
            )
        )
        cr.execute(
            sql.SQL("UPDATE {t} SET {c} = NULL WHERE {c} IS NOT NULL").format(
                t=table, c=sql.Identifier(col)
            )
        )
        restore.append(
            sql.SQL("ALTER TABLE {} ADD CONSTRAINT {} {}").format(
                table, sql.Identifier(con), sql.SQL(definition.replace("%", "%%"))
            )
        )
    cr.execute(
        sql.SQL("TRUNCATE {}").format(
            sql.SQL(", ").join(
                sql.SQL("{}.{}").format(sql.Identifier(s), sql.Identifier(t))
                for s, t in sorted(gone)
            )
        )
    )
    for statement in restore:
        cr.execute(statement)
    # Their external ids point at nothing now.
    cr.execute(
        "DELETE FROM ir_model_data WHERE replace(model, '.', '_') = ANY(%s)",
        ([t for _s, t in gone],),
    )


def _rewrite(cr, plan: Plan) -> None:
    from psycopg2 import Error, sql

    cr.execute(
        _FAKE_FUNCTION,
        {
            "salt": secrets.token_hex(16),
            "first": _FIRST,
            "last_a": _LAST_A,
            "last_b": _LAST_B,
            "cities": _CITIES,
        },
    )
    tables: dict[tuple[str, str], list[tuple[Column, str]]] = {}
    for column, action in plan.columns:
        if action != "keep":
            tables.setdefault((column.schema, column.table), []).append(
                (column, action)
            )
    for (schema, table), columns in tables.items():
        sets = [
            sql.SQL("{} = {}").format(sql.Identifier(c.name), _expression(c, a))
            for c, a in columns
        ]
        some = [
            sql.SQL("{} IS NOT NULL").format(sql.Identifier(c.name))
            for c, _a in columns
        ]
        statement = sql.SQL("UPDATE {}.{} SET {} WHERE {}").format(
            sql.Identifier(schema),
            sql.Identifier(table),
            sql.SQL(", ").join(sets),
            sql.SQL(" OR ").join(some),
        )
        try:
            cr.execute(statement)
        except Error as exc:
            # Not str(exc): its DETAIL line quotes the row.
            where = exc.diag.constraint_name or exc.diag.column_name or "no constraint"
            raise SanitizeError(
                f"{table}: {exc.diag.message_primary if exc.pgcode == '42883' else type(exc).__name__} "
                f"({where}). Give the column a rule in a data/sanitize.toml."
            ) from None


#: Settings that identify the database or the site, set anew.
_PARAMETERS = {
    "database.uuid": lambda: str(uuid.uuid4()),
    "database.secret": lambda: str(uuid.uuid4()),
    "web.base.url": lambda: "http://localhost:8069",
}


def _parameters(cr) -> None:
    """ir_config_parameter is where modules keep API keys, so only values that
    cannot be one stay: a boolean or a short number."""
    cr.execute(
        r"""
        DELETE FROM ir_config_parameter
         WHERE key <> ALL(%s)
           AND value !~ '^(True|False|true|false|-?[0-9]{1,6}(\.[0-9]{1,4})?)$'
        """,
        (["database.create_date", *_PARAMETERS],),
    )
    cr.execute(
        "DELETE FROM ir_config_parameter WHERE key ~* '(secret|token|passw|api_?key|credential)' "
        "AND key <> ALL(%s)",
        (list(_PARAMETERS),),
    )
    for key, value in _PARAMETERS.items():
        cr.execute(
            "UPDATE ir_config_parameter SET value = %s WHERE key = %s", (value(), key)
        )


def _password_hash(password: str) -> str:
    """passlib's pbkdf2_sha512, which Odoo checks passwords with."""

    def encode(raw: bytes) -> str:
        return base64.b64encode(raw).decode().rstrip("=").replace("+", ".")

    salt, rounds = secrets.token_bytes(16), 25000
    digest = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, rounds)
    return f"$pbkdf2-sha512${rounds}${encode(salt)}${encode(digest)}"


def _users(cr) -> None:
    """Everybody signs in with their (fake) login and DEV_PASSWORD, and the
    administrator as `admin`. The users Odoo looks up itself keep no password."""
    cr.execute(
        "UPDATE res_users SET password = %s WHERE active",
        (_password_hash(DEV_PASSWORD),),
    )
    # auth_totp_mail_enforce would send a code to an address that is now fake.
    cr.execute("DELETE FROM ir_config_parameter WHERE key = 'auth_totp.policy'")
    for name, login in (
        ("user_root", "__system__"),
        ("public_user", "public"),
        ("default_user", "default"),
        ("template_portal_user_id", "portaltemplate"),
        ("user_admin", "admin"),
    ):
        cr.execute(
            """
            UPDATE res_users u SET login = %s,
                   password = CASE WHEN %s = 'admin' THEN u.password END
              FROM ir_model_data d
             WHERE d.module = 'base' AND d.name = %s AND d.model = 'res.users'
               AND u.id = d.res_id
            """,
            (login, login, name),
        )


def _partners(cr) -> None:
    """The parts of a partner's name that Odoo derives from one another."""
    columns = {
        c
        for (c,) in _query(
            cr,
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'res_partner'",
        )
    }
    cr.execute(
        "UPDATE res_partner p SET name = c.name FROM res_company c WHERE c.partner_id = p.id"
    )
    if {"firstname", "lastname"} <= columns:  # OCA partner_firstname
        # It keeps a company's whole name as the last name.
        cr.execute(
            "UPDATE res_partner SET lastname = name WHERE coalesce(firstname, '') = ''"
        )
        cr.execute(
            "UPDATE res_partner SET name = concat_ws(' ', firstname, lastname) WHERE firstname <> ''"
        )
    if "complete_name" in columns:
        cr.execute("UPDATE res_partner SET complete_name = name")


def _external_ids(cr) -> None:
    """An imported record's external id is often the customer's name or number."""
    cr.execute(
        """
        UPDATE ir_model_data d SET name = replace(d.model, '.', '_') || '_' || d.id
         WHERE NOT EXISTS (SELECT 1 FROM ir_module_module m WHERE m.name = d.module)
        """
    )


def _large_objects(cr) -> None:
    cr.execute("SELECT count(lo_unlink(oid)) FROM pg_largeobject_metadata")


def is_neutralized(cr) -> bool:
    rows = _query(
        cr,
        "SELECT value FROM ir_config_parameter WHERE key = 'database.is_neutralized'",
    )
    return bool(rows) and str(rows[0][0]).lower() == "true"


def sanitize(conn, rules: Iterable[Rules], say=lambda _message: None) -> Plan:
    """Sanitize the database `conn` is connected to, or leave it as it was.

    Refuses one that is not neutralized. That is what a copy is and production
    is not, so it is also what stands between this and the wrong database.
    """
    conn.autocommit = False
    try:
        with conn.cursor() as cr:
            if not is_neutralized(cr):
                raise SanitizeError(
                    "this database is not neutralized, so it may be production. Sanitizing "
                    "destroys data: do it on a copy (`odoo db duplicate --neutralize`)."
                )
            plan = make_plan(cr, rules)
            say(f"reading the values to replace, from {len(plan.columns)} text columns")
            known = _collect(cr, plan)
            say(f"emptying {len(plan.empty)} tables")
            _empty(cr, plan)
            say("replacing and blanking")
            _rewrite(cr, plan)
            _parameters(cr)
            _users(cr)
            _partners(cr)
            _external_ids(cr)
            _large_objects(cr)
            say("searching what was kept for real values")
            leaks = find_leaks(cr, plan, known)
            if leaks:
                raise SanitizeError(
                    "real values are still in columns the rules keep. Nothing was changed.\n  "
                    + "\n  ".join(leaks)
                )
            views = _query(cr, "SELECT schemaname, matviewname FROM pg_matviews")
            from psycopg2 import sql

            for schema, view in views:
                cr.execute(
                    sql.SQL("REFRESH MATERIALIZED VIEW {}.{}").format(
                        sql.Identifier(schema), sql.Identifier(view)
                    )
                )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    # An UPDATE leaves the old row on its page and the planner's statistics hold
    # samples of the old values, until these.
    conn.autocommit = True
    with conn.cursor() as cr:
        say("rewriting the tables, without the old rows")
        cr.execute("VACUUM (FULL, ANALYZE)")
    return plan
