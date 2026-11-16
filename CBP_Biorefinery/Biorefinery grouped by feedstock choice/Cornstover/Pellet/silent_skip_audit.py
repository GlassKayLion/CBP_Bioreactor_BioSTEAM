#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
silent_skip_audit.py
====================

Finds corrections that silently do nothing.

THE BUG CLASS
-------------
The model scripts contain many blocks of the form::

    try:
        FE.stream.NaOH.price *= NAOH_INFL
    except AttributeError:
        pass

If the name is wrong (the stream is really called ``caustic``), BioSTEAM raises
AttributeError, the ``except`` swallows it, and the correction is skipped with no
message. That is exactly how the NaOH price correction went unapplied.

WHAT THIS SCRIPT DOES
---------------------
1. STATIC step (plain Python, no BioSTEAM needed). It parses the source files and
   lists every ``try`` block whose ``except`` handler is silent (only ``pass``,
   ``continue`` or a bare ``return``) and could swallow a lookup error (AttributeError,
   KeyError, LookupError, Exception, BaseException, a bare ``except``), plus every
   ``with suppress(...)`` block of the same kind. For each such block it extracts the
   ``FE.<...>`` lookups inside the body, for example ``FE.stream.caustic.price``.

2. LIVE step (needs the built flowsheet ``FE``). For every extracted lookup it checks, by
   READING ONLY (getattr / inspect.getattr_static / vars), whether:

   * the name resolves (OK) or is MISSING (AttributeError / KeyError). A missing stream or
     unit ID gets "did you mean" suggestions, and the table of purchased feeds is printed
     so you can spot the real name. Any OTHER exception while reading (for example an
     IndexError) is reported as READ_ERROR, because the surrounding code may guard it;
   * for an augmented assignment (``x.y *= v``) the attribute is also READ first, so an
     absent attribute is MISSING, not NEW_ATTR;
   * for an assignment (``FE.x.y = value`` or ``*=``): it would raise because the
     attribute is a read-only property (READ_ONLY) or the object has no ``__dict__``
     and no such slot (SLOTS_ERROR), or it would silently CREATE a brand-new
     attribute that nothing in BioSTEAM reads (NEW_ATTR);
   * for a ``.price`` assignment: the stream is a purchased FEED (it reaches the TEA),
     or is INTERNAL between two units or an ORPHAN (the price has no effect). This is
     the Urea / Urea_purchased bug class (ROLE_WARN).

WHAT IT NEVER DOES
------------------
It never assigns, simulates, solves, samples or seeds anything. It does not write any
file unless you pass ``--out``. It cannot tell you whether a value is the right number,
and it cannot audit names that are computed at run time (those are listed as DYNAMIC).

KNOWN GAPS OF THE STATIC SCAN (a lookup in these forms is NOT found)
* an alias, for example ``s = FE.stream`` outside the ``try`` and ``s.NaOH.price`` inside;
* a handler that does more than pass / continue / return (for example ``x = None``);
* ``getattr(obj, name, default)`` with three arguments (it cannot raise);
* an assignment to an attribute of a ``getattr(...)`` result, for example
  ``getattr(FE.stream, 'x').price = v`` (only the ``FE.stream.x`` read is checked);
* a ``try`` with several handlers is judged by its first silent masking handler.
If you add code in those styles, read it by hand.

``--build-etj 0``: the ETJ-only names (R201-R203, dehyd_recycle, S203, Hydrogen_In, RN, RD,
SAF) are created by the model only when ``build_etj`` is true, so for ``--build-etj 0``
their MISSING (or NEW_ATTR, when another unit shares the ID) results are tagged "conditional"
and are not counted as failures.

HOW TO RUN
----------
From the Pellet folder, in your BioSTEAM environment (py39).

Inventory only, no BioSTEAM needed::

    python silent_skip_audit.py --static

Build once and audit (one cost year per Python process; the build solves the price, so
it takes as long as a normal baseline build)::

    python silent_skip_audit.py --build-etj 0
    python silent_skip_audit.py --build-etj 1
    python silent_skip_audit.py --build-etj 0 --cost-year 2024 \
        --cepci <v> --electricity-price <v> --cornstover-price <v>

Audit a flowsheet you already built (for example the final flowsheet after the pellet
scenario and the WWT splice, which is the one the baselines actually use)::

    from silent_skip_audit import scan_files, audit_flowsheet, print_report
    entries = scan_files(['pellet_scenario_poplar.py', 'tier_b_live_splice_cornstover.py'])
    print_report(audit_flowsheet(FE, entries), FE)

Exit code: 0 = no hard problems; 1 = at least one undocumented MISSING / READ_ONLY /
SLOTS_ERROR (with ``--strict`` also NEW_ATTR, ROLE_WARN and READ_ERROR); 2 = the audit
could not run (bad usage, a requested file not found, nothing to audit, import failure,
or the model build raised). Exit 1 therefore always means "the audit ran and found
something".

STATUS
------
*** NOT EXECUTED AGAINST THE PROJECT'S BIOSTEAM BUILD. *** Tested only on mock objects
(test_silent_skip_audit.py) and on the static scan of the real source files. The live
step's assumptions about BioSTEAM objects are: a Flowsheet resolves ``FE.stream.<ID>``,
``FE.unit.<ID>`` and ``FE.<unit ID>`` by getattr (the project code relies on this, e.g.
``FE.stream.Urea_purchased``, ``FE.BT``); a Stream has ``ID``, ``source``, ``sink``,
``price`` (as ``check_basis_T2.py`` relies on); registries are iterable or expose
``.data``. If a line raises, that is information, not something to hide.
"""
from __future__ import annotations

import argparse
import ast
import difflib
import inspect
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_ROOTS = ('FE',)

# Files scanned by --static when --files is not given (only those that exist are used).
DEFAULT_STATIC_FILES = (
    'cbp_etj_biorefinery_cornstover_kubis.py',
    'scenario_ii_integration_driver_cornstover.py',
    'tier_b_live_splice_cornstover.py',
    'kubis_anaerobic_only_wwt_splice.py',
    'pellet_scenario_poplar.py',
    'cellulosic_tea_etj_kubis.py',
    'ethanol_only_mesp_cornstover_kubis_wwt_fork.py',
    'ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py',
    'saf_config_a_2024_solids_bt_full_wwt.py',
    'saf_config_b_2024_kubis_wwt_pellet.py',
    'ethanol_only_uncertainty_cornstover_kubis_wwt_fork.py',
    'kubis_saf_biorefinery.py',
)

# Exception names whose silent handler can hide a failed lookup.
_MASKING = {'AttributeError', 'KeyError', 'LookupError', 'Exception', 'BaseException'}

# Lookups the source comments say are deliberate no-ops. They are still reported (never
# hidden) but tagged and not counted as failures.
_DOCUMENTED = {
    'FE.stream.DAP': "source comment: legacy fallback, a harmless no-op once the template "
                     "stream was renamed",
    'FE.stream.Urea': "source comment: internal pass-through stream with no TEA effect; "
                      "Urea_purchased is the priced feed",
}

# Names the model creates only when build_etj is true (the Kubis model builds the ETJ system
# inside ``if build_etj:``; the price/catalyst assignments to them run unconditionally inside
# silent try blocks). A MISSING result for these is expected when the flowsheet was built
# with build_etj=False.
_ETJ_ONLY = ('FE.R201', 'FE.R202', 'FE.R203', 'FE.stream.dehyd_recycle', 'FE.unit.S203',
             'FE.stream.Hydrogen_In', 'FE.stream.RN', 'FE.stream.RD', 'FE.stream.SAF')

_MISSING = object()
_NOKEY = object()
_DEF_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


# --------------------------------------------------------------------------------------
# STATIC STEP
# --------------------------------------------------------------------------------------
def _const_key(sl):
    if type(sl).__name__ == 'Index':          # Python < 3.9 wraps the subscript
        sl = sl.value
    if isinstance(sl, ast.Constant) and isinstance(sl.value, (str, int)):
        return sl.value
    return _NOKEY


def _chain(node, roots):
    """Return (root_name, [(kind, value), ...]) for ``ROOT.a.b['k']``, else None.
    kind is 'attr' or 'key'."""
    parts = []
    cur = node
    while True:
        if isinstance(cur, ast.Attribute):
            parts.append(('attr', cur.attr))
            cur = cur.value
        elif isinstance(cur, ast.Subscript):
            key = _const_key(cur.slice)
            if key is _NOKEY:
                return None
            parts.append(('key', key))
            cur = cur.value
        elif isinstance(cur, ast.Name):
            if cur.id in roots and parts:
                parts.reverse()
                return cur.id, parts
            return None
        else:
            return None


def _fmt(root, parts):
    s = root
    for kind, val in parts:
        s += f".{val}" if kind == 'attr' else f"[{val!r}]"
    return s


def _walk_no_defs(stmt):
    """ast.walk over a statement, without descending into nested function, lambda or class
    bodies (those do not run inside the ``try``)."""
    if isinstance(stmt, _DEF_NODES):
        return
    stack = [stmt]
    while stack:
        n = stack.pop()
        yield n
        for ch in ast.iter_child_nodes(n):
            if isinstance(ch, _DEF_NODES):
                continue
            stack.append(ch)


def _handler_names(h):
    t = h.type
    if t is None:
        return ['<bare>']
    nodes = t.elts if isinstance(t, ast.Tuple) else [t]
    out = []
    for n in nodes:
        if isinstance(n, ast.Name):
            out.append(n.id)
        elif isinstance(n, ast.Attribute):
            out.append(n.attr)
        else:
            out.append('<?>')
    return out


def _masks_lookup(h):
    return any(n in _MASKING or n in ('<bare>', '<?>') for n in _handler_names(h))


def _is_silent(h):
    for st in h.body:
        if isinstance(st, (ast.Pass, ast.Continue)):
            continue
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant):
            continue
        if isinstance(st, ast.Return) and (
                st.value is None or (isinstance(st.value, ast.Constant) and st.value.value is None)):
            continue
        return False
    return True


def _root_parts(arg, roots):
    """(root, parts) for an expression that is ``ROOT`` or a lookup chain rooted at ROOT."""
    if isinstance(arg, ast.Name) and arg.id in roots:
        return arg.id, []
    return _chain(arg, roots)


def _collect(body, roots):
    """Lookups rooted at one of ``roots`` inside a guarded body.
    Returns (list of (lineno, root, parts, is_store, is_aug), list of dynamic linenos)."""
    raw, dynamic = [], []
    for stmt in body:
        nodes = list(_walk_no_defs(stmt))
        aug_targets = {id(n.target) for n in nodes if isinstance(n, ast.AugAssign)}
        for node in nodes:
            if isinstance(node, (ast.Attribute, ast.Subscript)):
                c = _chain(node, roots)
                if c:
                    store = isinstance(getattr(node, 'ctx', None), ast.Store)
                    raw.append((node.lineno, c[0], c[1], store, id(node) in aug_targets))
                elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Name):
                    # FE.stream[sid]: the key is a variable, so the name cannot be audited
                    if _root_parts(node.value, roots) is not None:
                        dynamic.append(node.lineno)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                fn, args = node.func.id, node.args
                if fn == 'getattr' and len(args) == 2:
                    rp = _root_parts(args[0], roots)
                    if rp is None:
                        continue
                    a1 = args[1]
                    if isinstance(a1, ast.Constant) and isinstance(a1.value, str):
                        raw.append((node.lineno, rp[0], rp[1] + [('attr', a1.value)], False, False))
                    else:
                        dynamic.append(node.lineno)
                elif fn == 'setattr' and len(args) == 3:
                    rp = _root_parts(args[0], roots)
                    if rp is None:
                        continue
                    a1 = args[1]
                    if isinstance(a1, ast.Constant) and isinstance(a1.value, str):
                        raw.append((node.lineno, rp[0], rp[1] + [('attr', a1.value)], True, False))
                    else:
                        dynamic.append(node.lineno)
    return raw, dynamic


def _prune(raw):
    """Deduplicate. Drop a non-store lookup that is a strict prefix of a longer one, or that
    repeats a store of the same chain (the store check already resolves it). A plain store
    and an augmented store of the same chain stay separate entries (they behave differently
    when the attribute is absent)."""
    uniq = {}
    for lineno, root, parts, store, aug in raw:
        uniq.setdefault((root, tuple(parts), store, bool(aug)), lineno)
    keys = list(uniq)
    keep = []
    for (root, parts, store, aug) in keys:
        if not store:
            if any(r2 == root and len(p2) > len(parts) and p2[:len(parts)] == parts
                   for (r2, p2, _s2, _a2) in keys):
                continue
            if (root, parts, True, False) in uniq or (root, parts, True, True) in uniq:
                continue
        keep.append((uniq[(root, parts, store, aug)], root, list(parts), store, aug))
    return sorted(keep, key=lambda x: (x[0], _fmt(x[1], x[2]), x[4]))


def _suppress_names(item):
    """Exception names of ``with suppress(A, B):`` (also ``contextlib.suppress``), else None."""
    ce = item.context_expr
    if not isinstance(ce, ast.Call):
        return None
    f = ce.func
    fname = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else None)
    if fname != 'suppress':
        return None
    names = []
    for n in ce.args:
        names.append(n.id if isinstance(n, ast.Name) else (n.attr if isinstance(n, ast.Attribute) else '<?>'))
    return names or ['<?>']


def scan_text(src, filename='<string>', roots=DEFAULT_ROOTS):
    """Static scan of one source text. Returns a list of entry dicts."""
    tree = ast.parse(src, filename=filename)
    roots = tuple(roots)
    entries = []

    def add(guard_line, handler_line, exc, body):
        raw, dynamic = _collect(body, roots)
        for lineno, root, parts, store, aug in _prune(raw):
            entries.append(dict(file=filename, line=lineno, try_line=guard_line,
                                handler_line=handler_line, handler_exc=exc,
                                root=root, parts=parts, chain=_fmt(root, parts),
                                store=store, aug=aug, dynamic=False))
        for lineno in sorted(set(dynamic)):
            entries.append(dict(file=filename, line=lineno, try_line=guard_line,
                                handler_line=handler_line, handler_exc=exc,
                                root=roots[0], parts=[], chain='<root> lookup with a non-constant name',
                                store=False, aug=False, dynamic=True))

    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            silent = [h for h in node.handlers if _masks_lookup(h) and _is_silent(h)]
            if silent:
                h = silent[0]
                add(node.lineno, h.lineno, '/'.join(_handler_names(h)), node.body)
        elif isinstance(node, ast.With):
            for item in node.items:
                names = _suppress_names(item)
                if names and any(n in _MASKING or n == '<?>' for n in names):
                    add(node.lineno, node.lineno, 'suppress(' + '/'.join(names) + ')', node.body)
    seen, unique = set(), []
    for e in entries:                    # nested guards would otherwise report one lookup twice
        k = (e['file'], e['line'], e['chain'], e['store'], e['aug'], e['dynamic'])
        if k not in seen:
            seen.add(k)
            unique.append(e)
    unique.sort(key=lambda e: (e['file'], e['line'], e['chain'], e['aug']))
    return unique


def _resolve_path(f):
    p = Path(f)
    if p.is_absolute():
        return p
    if p.exists():                      # relative to the current directory
        return p.resolve()
    return HERE / p                      # else relative to this script's folder


def scan_files(files, roots=DEFAULT_ROOTS):
    """Static scan of several files. A requested file that does not exist raises
    FileNotFoundError (a silent skip would look like a clean audit); a directory, an
    unreadable file or non-UTF-8 text raises OSError / UnicodeDecodeError, and a file that
    is not valid Python raises SyntaxError. main() turns all of these into exit code 2."""
    out = []
    for f in files:
        p = _resolve_path(f)
        if not p.exists():
            raise FileNotFoundError(f"source file not found: {p}")
        out.extend(scan_text(p.read_text(encoding='utf-8'), filename=p.name, roots=roots))
    return out


def print_inventory(entries):
    print(f"\n== Silent-except lookups: {len(entries)} found in "
          f"{len({e['file'] for e in entries})} file(s) ==")
    last = None
    for e in entries:
        if e['file'] != last:
            print(f"\n  {e['file']}")
            last = e['file']
        kind = _kind(e)
        extra = '  (dynamic name, cannot be audited)' if e['dynamic'] else ''
        print(f"    L{e['line']:<5} {kind} {e['chain']}   "
              f"[except {e['handler_exc']} at L{e['handler_line']}: silent]{extra}")


# --------------------------------------------------------------------------------------
# LIVE STEP (read-only)
# --------------------------------------------------------------------------------------
def _registry_objs(reg):
    if reg is None:
        return []
    for getter in (lambda: list(reg), lambda: list(reg.data.values())):
        try:
            return getter()
        except Exception:  # noqa: BLE001 -- not a registry of that shape; try the next
            continue
    return []


def _registry_ids(reg):
    ids = []
    for o in _registry_objs(reg):
        i = getattr(o, 'ID', None)
        if isinstance(i, str):
            ids.append(i)
    return ids


def _looks_like_stream(o):
    try:
        return (all(hasattr(o, a) for a in ('ID', 'source', 'sink', 'price'))
                and not hasattr(o, 'ins'))
    except Exception:  # noqa: BLE001
        return False


def _role_of(s):
    if s is None:
        return ''
    src, snk = getattr(s, 'source', None), getattr(s, 'sink', None)
    if src is None and snk is not None:
        return 'feed (purchased input)'
    if src is not None and snk is None:
        return 'system outlet (product or waste)'
    if src is None and snk is None:
        return 'orphan (not wired to any unit)'
    return 'internal (between two units)'


def _suggest(cur, kind, val, FE):
    cands = _registry_ids(cur)
    if not cands and cur is FE:
        cands = _registry_ids(getattr(FE, 'stream', None)) + _registry_ids(getattr(FE, 'unit', None))
    if not cands and kind == 'attr':
        try:
            cands = [n for n in dir(cur) if not n.startswith('_')]
        except Exception:  # noqa: BLE001
            cands = []
    return difflib.get_close_matches(str(val), cands, n=3, cutoff=0.5)


def _check_store(parent, name):
    """Would ``parent.<name> = value`` work, and would it create something new?
    Inspection only; nothing is assigned."""
    t = type(parent)
    try:
        cls_attr = inspect.getattr_static(t, name)
    except AttributeError:
        cls_attr = _MISSING
    note = ''
    if t.__setattr__ is not object.__setattr__:
        note = ' (class defines a custom __setattr__, so this verdict is approximate)'
    if isinstance(cls_attr, property):
        if cls_attr.fset is None:
            return ('READ_ONLY',
                    f"'{name}' is a property without a setter on {t.__name__}; the assignment "
                    f"raises AttributeError, which the silent except hides" + note)
        return 'OK', 'settable property' + note
    try:
        inst_dict = vars(parent)
    except TypeError:
        inst_dict = None
    if cls_attr is not _MISSING or (inst_dict is not None and name in inst_dict):
        return 'OK', 'existing attribute' + note
    if inst_dict is None:
        return ('SLOTS_ERROR',
                f"{t.__name__} has no '{name}' and no __dict__; the assignment raises "
                f"AttributeError, which the silent except hides" + note)
    return ('NEW_ATTR',
            f"{t.__name__} has no attribute '{name}' today; the assignment would silently "
            f"CREATE it, so it only matters if the model code reads that exact name" + note)


def _evaluate(FE, e):
    cur = FE
    last_stream = None
    parts = e['parts']
    for i, (kind, val) in enumerate(parts):
        if _looks_like_stream(cur):
            last_stream = cur
        is_last = i == len(parts) - 1
        if is_last and e['store']:
            if kind == 'key':
                return dict(status='UNTESTED', role=_role_of(last_stream), suggestions=[],
                            detail='item assignment cannot be tested without side effects')
            if e.get('aug'):
                # ``x.y *= v`` reads x.y first, so an absent attribute raises, it is not created
                try:
                    getattr(cur, val)
                except (AttributeError, KeyError) as exc:
                    return dict(status='MISSING', role=_role_of(last_stream),
                                suggestions=_suggest(cur, kind, val, FE),
                                detail=(f"{_fmt(e['root'], parts)} does not exist "
                                        f"({type(exc).__name__}); an augmented assignment reads it "
                                        f"first, and the silent except hides this"))
                except Exception as exc:  # noqa: BLE001
                    return dict(status='READ_ERROR', role=_role_of(last_stream), suggestions=[],
                                detail=(f"reading {_fmt(e['root'], parts)} raised "
                                        f"{type(exc).__name__}: {exc}"))
            status, detail = _check_store(cur, val)
            role = _role_of(cur if _looks_like_stream(cur) else last_stream)
            if (status == 'OK' and val == 'price' and _looks_like_stream(cur)
                    and role.startswith(('internal', 'orphan'))):
                status = 'ROLE_WARN'
                detail = (f"price is set on a stream that is {role}; it does not reach the TEA "
                          f"material cost (compare the purchased feed instead)")
            return dict(status=status, role=role, suggestions=[], detail=detail)
        try:
            cur = cur[val] if kind == 'key' else getattr(cur, val)
        except (AttributeError, KeyError) as exc:      # this is the finding
            return dict(status='MISSING', role=_role_of(last_stream),
                        suggestions=_suggest(cur, kind, val, FE),
                        detail=(f"{_fmt(e['root'], parts[:i + 1])} does not exist "
                                f"({type(exc).__name__}); the silent except hides this"))
        except Exception as exc:  # noqa: BLE001 -- e.g. IndexError: the code may guard it
            return dict(status='READ_ERROR', role=_role_of(last_stream), suggestions=[],
                        detail=(f"reading {_fmt(e['root'], parts[:i + 1])} raised "
                                f"{type(exc).__name__}: {exc}; the surrounding code may guard "
                                f"against this, so read it by hand"))
    if _looks_like_stream(cur):
        last_stream = cur
    return dict(status='OK', role=_role_of(last_stream), suggestions=[], detail='resolves')


def _documented_note(chain):
    for key, note in _DOCUMENTED.items():
        if chain == key or chain.startswith(key + '.') or chain.startswith(key + '['):
            return note
    return ''


def _conditional_note(chain, build_etj):
    if build_etj is not False:
        return ''
    for key in _ETJ_ONLY:
        if chain == key or chain.startswith(key + '.') or chain.startswith(key + '['):
            return ("conditional: the model creates this only when build_etj=1. In a build_etj=0 "
                    "flowsheet it should be absent; if it exists, it is a DIFFERENT unit or stream "
                    "that happens to share the ID (for example the NREL pretreatment also has an "
                    "R201), so read the class named in the detail line")
    return ''


def audit_flowsheet(FE, entries, build_etj=None):
    """Evaluate each static entry against the live flowsheet. Read-only.
    Pass build_etj=False if the flowsheet was built without the ETJ system, so the
    ETJ-only names are tagged 'conditional' instead of counted as failures."""
    results = []
    for e in entries:
        r = dict(e)
        if e['dynamic']:
            r.update(status='DYNAMIC', role='', suggestions=[],
                     detail='name computed at run time; not audited')
        else:
            r.update(_evaluate(FE, e))
        r['documented'] = _documented_note(e['chain'])
        r['conditional'] = (_conditional_note(e['chain'], build_etj)
                            if r['status'] in ('MISSING', 'NEW_ATTR') else '')
        results.append(r)
    return results


def feed_table(FE):
    rows = []
    for s in _registry_objs(getattr(FE, 'stream', None)):
        if _looks_like_stream(s) and _role_of(s).startswith('feed'):
            try:
                price = float(s.price)
            except Exception:  # noqa: BLE001
                price = None
            try:
                flow = float(s.F_mass)
            except Exception:  # noqa: BLE001
                flow = None
            rows.append((s.ID, price, flow))
    return sorted(rows)


_HARD = ('MISSING', 'READ_ONLY', 'SLOTS_ERROR')
_SOFT = ('NEW_ATTR', 'ROLE_WARN', 'READ_ERROR')


def _kind(r):
    if r['store']:
        return 'AUG ' if r.get('aug') else 'SET '
    return 'READ'


def summarize(results):
    """Counts per status, plus the number of undocumented hard problems and warnings.
    Results tagged 'documented' or 'conditional' are listed but not counted."""
    counts = {}
    hard = soft = 0
    for r in results:
        counts[r['status']] = counts.get(r['status'], 0) + 1
        if r.get('documented') or r.get('conditional'):
            continue
        if r['status'] in _HARD:
            hard += 1
        elif r['status'] in _SOFT:
            soft += 1
    return counts, hard, soft


def print_report(results, FE=None):
    order = {s: i for i, s in enumerate(
        ('MISSING', 'READ_ONLY', 'SLOTS_ERROR', 'NEW_ATTR', 'ROLE_WARN', 'READ_ERROR',
         'DYNAMIC', 'UNTESTED', 'OK'))}
    print("\n== Live audit (read-only) ==")
    for r in sorted(results, key=lambda r: (order.get(r['status'], 99), r['file'], r['line'])):
        tag = ''
        if r.get('documented'):
            tag += f"  [documented: {r['documented']}]"
        if r.get('conditional'):
            tag += f"  [{r['conditional']}]"
        print(f"  [{r['status']:<11}] {r['file']}:{r['line']}  {_kind(r)} {r['chain']}{tag}")
        if r['status'] != 'OK':
            print(f"                 {r['detail']}")
        if r['suggestions']:
            print(f"                 did you mean: {', '.join(r['suggestions'])}")
        elif r['role'] and r['status'] in ('OK', 'ROLE_WARN'):
            print(f"                 stream role: {r['role']}")
    counts, hard, soft = summarize(results)
    print("\n== Summary ==")
    print("  " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items(), key=lambda kv: order.get(kv[0], 99))))
    print(f"  hard problems, not documented or conditional (MISSING/READ_ONLY/SLOTS_ERROR): {hard}")
    print(f"  warnings, not documented or conditional (NEW_ATTR/ROLE_WARN/READ_ERROR): {soft}")
    if FE is not None:
        rows = feed_table(FE)
        print(f"\n== Streams with no source and a sink ({len(rows)}): compare against any MISSING name ==")
        print("   (a stream listed here is not necessarily still part of the TEA system)")
        for sid, price, flow in rows:
            p = 'n/a' if price is None else f"{price:.6g}"
            f_ = 'n/a' if flow is None else f"{flow:,.1f}"
            print(f"    {sid:<30} price={p:<12} F_mass={f_} kg/hr")
    print("\n  Limits: this checks that names resolve and assignments could take effect. It does "
          "not check that a value is correct, and it only sees the flowsheet state you passed in.")
    return hard, soft


# --------------------------------------------------------------------------------------
# COMMAND LINE
# --------------------------------------------------------------------------------------
def _bootstrap_sys_path(here=None):
    """Put the folders on sys.path that the project's own scripts add before importing the
    Kubis model (copied from the bootstrap block of ethanol_only_mesp_cornstover_kubis_wwt_fork.py:
    the Cornstover folder, the CBP_Biorefinery folder found by its 'cbp_reactor.py', the ATJ
    folder, this folder, and Poplar/scenario_ii_implementation).
    Returns (folders_added, note). If the CBP_Biorefinery or ATJ folder cannot be found, only
    the folders that can be derived are added and ``note`` says what was skipped; the import
    then fails with its own clear error instead of this script guessing."""
    here = Path(here if here is not None else HERE).resolve()

    def find(start, sentinel):
        cur = start.resolve()
        for _ in range(10):
            if (cur / sentinel).exists():
                return cur
            if cur.parent == cur:
                break
            cur = cur.parent
        return None

    wanted = [here.parent]                       # the Cornstover folder
    note = ''
    cbp = find(here, 'cbp_reactor.py')
    if cbp is None:
        note = "no folder containing 'cbp_reactor.py' found above this script; CBP_Biorefinery paths not added"
    else:
        wanted.append(cbp)
        atj_parent = find(cbp.parent, 'ATJ')
        if atj_parent is None:
            note = "no folder containing 'ATJ' found above CBP_Biorefinery; ATJ path not added"
        else:
            wanted.append(atj_parent / 'ATJ')
        wanted.append(cbp / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation')
    wanted.append(here)
    added = []
    for p in reversed(wanted):                   # reversed so the first entry ends up first on sys.path
        sp = str(p)
        if sp not in sys.path:
            sys.path.insert(0, sp)
            added.append(sp)
    return added, note


def _json_safe(results):
    out = []
    for r in results:
        d = {k: v for k, v in r.items() if k != 'parts'}
        out.append(d)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Find corrections hidden behind silent try/except.")
    ap.add_argument('--static', action='store_true', help="inventory only; no BioSTEAM needed")
    ap.add_argument('--files', nargs='+', default=None,
                    help="source files to scan (default: the project's active scripts)")
    ap.add_argument('--roots', nargs='+', default=list(DEFAULT_ROOTS),
                    help="variable names that hold the flowsheet in the scanned code (default: FE)")
    ap.add_argument('--build-etj', type=int, choices=(0, 1), default=None)
    ap.add_argument('--cost-year', choices=('2019', '2024'), default='2019')
    ap.add_argument('--cepci', type=float, default=None)
    ap.add_argument('--electricity-price', type=float, default=None)
    ap.add_argument('--cornstover-price', type=float, default=None)
    ap.add_argument('--out', default=None, help="write the results to this JSON file")
    ap.add_argument('--strict', action='store_true', help="also fail on NEW_ATTR / ROLE_WARN / READ_ERROR")
    a = ap.parse_args(argv)

    if a.static:
        files = a.files or [f for f in DEFAULT_STATIC_FILES if (HERE / f).exists()]
        if not files:
            print("No source files to scan (none of the default files were found next to this script).")
            return 2
        try:
            entries = scan_files(files, roots=a.roots)
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            print(f"Static scan could not run: {type(exc).__name__}: {exc}")
            return 2
        print_inventory(entries)
        if a.out:
            Path(a.out).write_text(json.dumps(_json_safe(entries), indent=1), encoding='utf-8')
        return 0

    if a.build_etj is None:
        ap.error("give --static, or --build-etj 0|1 to build and audit")
    kw = dict(build_etj=bool(a.build_etj), cost_year=a.cost_year)
    if a.cost_year == '2024':
        missing = [n for n, v in (('--cepci', a.cepci), ('--electricity-price', a.electricity_price),
                                  ('--cornstover-price', a.cornstover_price)) if v is None]
        if missing:
            ap.error("cost-year 2024 requires " + ", ".join(missing)
                     + " (the builder rejects 2019 defaults for a 2024 build)")
        kw.update(cepci=a.cepci, electricity_price=a.electricity_price,
                  cornstover_price=a.cornstover_price)

    added, note = _bootstrap_sys_path()
    if note:
        print(f"  [path setup] {note}")
    try:
        import cbp_etj_biorefinery_cornstover_kubis as T1
    except Exception as exc:  # noqa: BLE001
        print(f"Could not import the Kubis model module: {type(exc).__name__}: {exc}")
        print("  The model does 'from parameters import ...' before it sets its own paths, so the "
              "folders below must be on sys.path first (same set-up as the fork scripts).")
        print("  folders added to sys.path by this script: " + (", ".join(added) if added else "none"))
        return 2

    files = a.files or ['cbp_etj_biorefinery_cornstover_kubis.py']
    try:
        entries = scan_files(files, roots=a.roots)
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        print(f"Static scan could not run: {type(exc).__name__}: {exc}")
        return 2
    if not entries:
        print("The static scan found no silent-except lookups in the requested files, so there "
              "is nothing to audit. Check --files and --roots before reading that as a clean result.")
        return 2
    print(f"\nBuilding cost_year={a.cost_year}, build_etj={bool(a.build_etj)} "
          f"(this solves the price, so it takes as long as a normal baseline build)...")
    try:
        res = T1.build_integrated_biorefinery(**kw)
        FE = res['F']
    except Exception as exc:  # noqa: BLE001 -- the audit could not run; do not mimic "found problems"
        print(f"The model build failed, so nothing was audited: {type(exc).__name__}: {exc}")
        return 2
    results = audit_flowsheet(FE, entries, build_etj=bool(a.build_etj))
    hard, soft = print_report(results, FE)
    if a.out:
        Path(a.out).write_text(json.dumps(_json_safe(results), indent=1), encoding='utf-8')
    return 1 if (hard or (a.strict and soft)) else 0


if __name__ == '__main__':
    sys.exit(main())
