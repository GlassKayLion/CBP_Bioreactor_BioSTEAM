#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_silent_skip_audit.py -- mock-object tests for silent_skip_audit.py.

Run (no BioSTEAM and no pytest needed):   python test_silent_skip_audit.py

*** These tests use MOCK objects only. They show the audit logic is self-consistent; they
do NOT show it works on the real BioSTEAM flowsheet. ***
"""
import contextlib
import io
import json
import sys
import tempfile
import traceback
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import silent_skip_audit as A  # noqa: E402


# ----------------------------------------------------------------------- mock objects
class MockStream:
    def __init__(self, ID, price=1.0, source=None, sink=None, F_mass=10.0):
        self.ID, self.price, self.source, self.sink, self.F_mass = ID, price, source, sink, F_mass


class MockUnit:
    def __init__(self, ID):
        self.ID = ID
        self.ins = ()


class UnitWithPrice:
    """Has ID, source, sink and price like a stream, but also has .ins like a unit."""
    def __init__(self):
        self.ID, self.source, self.sink, self.price, self.ins = 'FU', None, None, 1.0, ()


class MockReg:
    """Iterable registry with attribute and item access by ID, like a Flowsheet registry."""
    def __init__(self, objs):
        self._d = {o.ID: o for o in objs}

    def __iter__(self):
        return iter(self._d.values())

    def __getattr__(self, k):
        d = self.__dict__.get('_d', {})
        if k in d:
            return d[k]
        raise AttributeError(k)

    def __getitem__(self, k):
        return self._d[k]


class ReadOnlyThing:
    @property
    def natural_gas_price(self):
        return 1.0


class SlotsThing:
    __slots__ = ('known',)

    def __init__(self):
        self.known = 1


class PlainThing:
    def __init__(self):
        self.process_water_price = 0.1


class GuardThing:
    def __init__(self):
        self.ins = (1, 2)


class MockFE:
    def __init__(self):
        u1, u2 = MockUnit('U1'), MockUnit('U2')
        self.unit = MockReg([u1, u2])
        self.stream = MockReg([
            MockStream('caustic', 0.139, source=None, sink=u1),        # purchased feed
            MockStream('CSL', 0.07, source=None, sink=u1),             # purchased feed
            MockStream('Urea', 0.2, source=u1, sink=u2),               # internal
            MockStream('Urea_purchased', 1.4, source=None, sink=u1),   # purchased feed
            MockStream('lonely', 0.5, source=None, sink=None),         # orphan
            MockStream('ethanol', 2.0, source=u2, sink=None),          # system outlet
        ])
        self.PWC = PlainThing()
        self.BT = ReadOnlyThing()
        self.SL = SlotsThing()
        self.GT = GuardThing()
        self.FU = UnitWithPrice()
        self.R201 = PlainThing()      # a different unit that shares an ETJ-style ID


def snapshot(fe):
    return ({s.ID: (s.price, s.F_mass) for s in fe.stream}, dict(vars(fe.PWC)), fe.GT.ins,
            fe.FU.price, hasattr(fe.SL, 'not_a_slot'))


SRC = '''
try:
    FE.stream.NaOH.price *= 0.86
except AttributeError:
    pass
try:
    FE.stream.caustic.price *= 0.81
except AttributeError:
    pass
try:
    FE.stream.Urea.price = 0.245
except AttributeError:
    pass
try:
    FE.stream.Urea_purchased.price = 0.245
except AttributeError:
    pass
try:
    FE.stream.lonely.price = 1
except AttributeError:
    pass
try:
    FE.stream.ethanol.price = 1
except AttributeError:
    pass
try:
    FE.BT.natural_gas_price = 0.127
except AttributeError:
    pass
try:
    FE.SL.not_a_slot = 1
except AttributeError:
    pass
try:
    FE.PWC.reverse_osmosis_water_price = 0.1
    FE.PWC.process_water_price = 0.2
except AttributeError:
    pass
try:
    FE.stream["corn_stover"].price = 1
except (AttributeError, KeyError):
    pass
try:
    FE.stream["CSL"].price = 1
except (KeyError, AttributeError):
    pass
try:
    FE.stream.DAP.price = 1
except AttributeError:
    pass
try:
    _u = getattr(FE, unit_id)
except AttributeError:
    pass
try:
    x = getattr(FE, "PWC")
except Exception:
    pass
try:
    FE.stream.ghost.price = 1       # non-silent handler: must be ignored
except AttributeError:
    print("could not set")
try:
    FE.stream.ghost2.price = 1      # handler for an unrelated exception type: must be ignored
except ValueError:
    pass
try:
    FE.stream.ghost3.price = 1      # bare except: silent and masking
except:
    pass
try:
    def later():
        FE.stream.inside_def.price = 1   # deferred, not executed in the try: must be ignored
except AttributeError:
    pass
try:
    g = lambda: FE.stream.inside_lambda.price   # deferred: must be ignored
except AttributeError:
    pass
try:
    FE.stream.ethanol.imol['g', 'Ethanol'] = 1e-6   # tuple key: only .imol is a lookup
except AttributeError:
    pass
try:
    other.stream.NaOH.price = 1     # not rooted at FE: ignored
except AttributeError:
    pass
try:
    FE.PWC.process_water_price *= 2          # augmented assignment on an existing attribute
except AttributeError:
    pass
try:
    FE.PWC.absent_attr *= 2                  # augmented assignment on an absent attribute
except AttributeError:
    pass
try:
    FE.PWC.plain_new = 1                     # plain assignment creating an attribute
except AttributeError:
    pass
try:
    FE.stream[sid].price = 1                 # variable key
except KeyError:
    pass
try:
    getattr(FE.stream, "NaOH_getattr")       # getattr on a chain with a constant name
except AttributeError:
    pass
try:
    setattr(FE.stream.caustic, "price", 1)   # setattr on a feed
except AttributeError:
    pass
try:
    setattr(FE.stream.Urea, "price", 1)      # setattr on an internal stream
except AttributeError:
    pass
try:
    x = getattr(FE.stream, "CSL_default", None)   # three-argument getattr cannot raise
except AttributeError:
    pass
import contextlib
with contextlib.suppress(AttributeError):
    FE.stream.suppressed_a.price = 1
from contextlib import suppress
with suppress(KeyError, AttributeError):
    FE.stream.suppressed_b.price = 1
with suppress(ValueError):
    FE.stream.suppressed_c.price = 1         # unrelated exception: ignored
def f():
    try:
        FE.stream.return_guard.price = 1
    except AttributeError:
        return
    try:
        FE.stream.assign_guard.price = 1
    except AttributeError:
        x = None                              # does more than pass: not silent
try:
    FE.GT.ins[3]                              # guarded elsewhere: IndexError, not a missing name
except AttributeError:
    pass
try:
    FE.stream["CSL"] = 1                      # item assignment
except AttributeError:
    pass
try:
    FE.FU.price = 1                           # has .ins, so not a stream
except AttributeError:
    pass
try:
    FE.PWC.price = 1                          # plain object, not a stream
except AttributeError:
    pass
'''

_results = []


def check(label, ok, detail=''):
    _results.append((label, bool(ok)))
    print(f"  [{'OK  ' if ok else 'FAIL'}] {label}" + (f"  -- {detail}" if detail and not ok else ''))


def run_main(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        try:
            code = A.main(argv)
        except SystemExit as e:
            code = e.code
    return code, buf.getvalue()


class FakeBuilder:
    """Stands in for build_integrated_biorefinery."""
    def __init__(self, fe, raise_exc=None, no_F=False):
        self.fe, self.raise_exc, self.no_F, self.kw = fe, raise_exc, no_F, None

    def __call__(self, **kw):
        self.kw = kw
        if self.raise_exc:
            raise self.raise_exc
        return {'sys': object()} if self.no_F else {'F': self.fe}


MODNAME = 'cbp_etj_biorefinery_cornstover_kubis'


@contextlib.contextmanager
def fake_model(builder=None, unimportable=False):
    old = sys.modules.get(MODNAME, _MISSING)
    if unimportable:
        sys.modules[MODNAME] = None
    else:
        m = types.ModuleType(MODNAME)
        m.build_integrated_biorefinery = builder
        sys.modules[MODNAME] = m
    try:
        yield
    finally:
        if old is _MISSING:
            sys.modules.pop(MODNAME, None)
        else:
            sys.modules[MODNAME] = old


_MISSING = object()


def tmp_source(td, name, text):
    p = Path(td) / name
    p.write_text(text, encoding='utf-8')
    return str(p)


def one(text, fe=None, build_etj=None):
    return A.audit_flowsheet(fe or MockFE(), A.scan_text(text, 'm.py'), build_etj=build_etj)


def main():
    fe = MockFE()
    before = snapshot(fe)
    entries = A.scan_text(SRC, 'mock.py')
    by = {(e['chain'], e['store']): e for e in entries}
    chains = {e['chain'] for e in entries}

    print("\n== static extraction ==")
    check("NaOH set found", ('FE.stream.NaOH.price', True) in by)
    check("augmented assignment is flagged aug", by[('FE.stream.NaOH.price', True)]['aug'] is True)
    check("plain assignment is not flagged aug", by[('FE.stream.Urea.price', True)]['aug'] is False)
    check("silent handler with print is ignored", 'FE.stream.ghost.price' not in chains)
    check("handler for unrelated ValueError is ignored", 'FE.stream.ghost2.price' not in chains)
    check("bare except is treated as masking", 'FE.stream.ghost3.price' in chains)
    check("lookup inside a nested def is ignored", 'FE.stream.inside_def.price' not in chains)
    check("lookup inside a lambda is ignored", 'FE.stream.inside_lambda.price' not in chains)
    check("non-FE root is ignored", not any(c.startswith('other') for c in chains))
    check("tuple-key subscript leaves only the .imol lookup",
          'FE.stream.ethanol.imol' in chains and not any("('g'" in c for c in chains))
    check("constant string key extracted", ("FE.stream['corn_stover'].price", True) in by)
    dyn = [e for e in entries if e['dynamic']]
    check("variable-name lookups flagged DYNAMIC (getattr non-constant, variable key)", len(dyn) == 2, str(len(dyn)))
    check("getattr(FE, 'PWC') with constant name is a normal lookup", ('FE.PWC', False) in by)
    check("getattr(FE.stream, 'const') on a chain is a lookup", ('FE.stream.NaOH_getattr', False) in by)
    check("setattr(FE.stream.caustic, 'price', v) is a store", ('FE.stream.caustic.price', True) in by)
    check("three-argument getattr is not a lookup", 'FE.stream.CSL_default' not in chains)
    check("the prefix FE.stream.NaOH is pruned in favour of the longer chain",
          ('FE.stream.NaOH', False) not in by)
    check("a store target is never pruned", ('FE.stream.Urea.price', True) in by)
    check("both PWC sets found in one try", ('FE.PWC.reverse_osmosis_water_price', True) in by
          and ('FE.PWC.process_water_price', True) in by)
    check("with suppress(AttributeError) found (contextlib.suppress form)", 'FE.stream.suppressed_a.price' in chains)
    check("with suppress(KeyError, AttributeError) found (bare name form)", 'FE.stream.suppressed_b.price' in chains)
    check("with suppress(ValueError) ignored", 'FE.stream.suppressed_c.price' not in chains)
    check("handler that is only 'return' is silent", 'FE.stream.return_guard.price' in chains)
    check("handler that assigns is not silent", 'FE.stream.assign_guard.price' not in chains)
    r = A.scan_text("try:\n    FE.stream.x.price = FE.stream.x.price\nexcept AttributeError:\n    pass\n", 'm.py')
    check("a read repeating a store of the same chain is merged into one entry", len(r) == 1 and r[0]['store'])
    r = A.scan_text("try:\n    FE.a.b = 1\nexcept AttributeError:\n    pass\ntry:\n    FE.a.b\nexcept AttributeError:\n    pass\n", 'm.py')
    check("the same chain in two different try blocks is kept twice", len(r) == 2)
    r = A.scan_text("try:\n    FE.PWC.q = 1\n    FE.PWC.q *= 2\nexcept AttributeError:\n    pass\n", 'm.py')
    check("a plain store and an augmented store of one chain stay separate entries",
          len(r) == 2 and {x['aug'] for x in r} == {False, True}, str([(x['chain'], x['aug']) for x in r]))
    rr = A.audit_flowsheet(MockFE(), r)
    st = {x['aug']: x['status'] for x in rr}
    check("... plain on an absent attribute is NEW_ATTR, augmented is MISSING", st == {False: 'NEW_ATTR', True: 'MISSING'}, str(st))
    r = A.scan_text("try:\n    with contextlib.suppress(AttributeError):\n        FE.stream.nest.price = 1\nexcept AttributeError:\n    pass\n", 'm.py')
    check("a lookup under two nested guards is reported once", len(r) == 1, str(len(r)))

    print("\n== live audit on mock flowsheet ==")
    res = {(r['chain'], r['store']): r for r in A.audit_flowsheet(fe, entries)}

    r = res[('FE.stream.NaOH.price', True)]
    check("NaOH is MISSING", r['status'] == 'MISSING', r['status'])
    check("augmented assignment on a missing stream mentions the attribute error", 'AttributeError' in r['detail'])
    r = res[('FE.stream.caustic.price', True)]
    check("caustic price set on a feed is OK", r['status'] == 'OK' and r['role'].startswith('feed'),
          f"{r['status']} {r['role']}")
    r = res[('FE.stream.Urea.price', True)]
    check("Urea price on an internal stream is ROLE_WARN", r['status'] == 'ROLE_WARN', r['status'])
    check("Urea is tagged documented", bool(r['documented']))
    r = res[('FE.stream.Urea_purchased.price', True)]
    check("Urea_purchased is a feed and OK", r['status'] == 'OK' and r['role'].startswith('feed'),
          f"{r['status']} {r['role']}")
    check("Urea_purchased is not tagged documented (prefix match must not leak)", not r['documented'])
    r = res[('FE.stream.lonely.price', True)]
    check("orphan stream price is ROLE_WARN", r['status'] == 'ROLE_WARN', r['status'])
    r = res[('FE.stream.ethanol.price', True)]
    check("price on a system outlet is OK (it is a product price)",
          r['status'] == 'OK' and r['role'].startswith('system outlet'), f"{r['status']} {r['role']}")
    r = res[('FE.BT.natural_gas_price', True)]
    check("read-only property assignment is READ_ONLY", r['status'] == 'READ_ONLY', r['status'])
    r = res[('FE.SL.not_a_slot', True)]
    check("slots object without that slot is SLOTS_ERROR", r['status'] == 'SLOTS_ERROR', r['status'])
    r = res[('FE.PWC.reverse_osmosis_water_price', True)]
    check("plain object without the attribute is NEW_ATTR", r['status'] == 'NEW_ATTR', r['status'])
    r = [x for x in A.audit_flowsheet(fe, entries) if x['chain'] == 'FE.PWC.process_water_price' and x['store']]
    check("existing plain attribute is OK for both the plain and the augmented form (two separate try blocks)",
          len(r) == 2 and all(x['status'] == 'OK' for x in r), str([x['status'] for x in r]))
    r = res[('FE.PWC.absent_attr', True)]
    check("augmented assignment on an ABSENT attribute is MISSING, not NEW_ATTR", r['status'] == 'MISSING', r['status'])
    r = res[('FE.PWC.plain_new', True)]
    check("plain assignment on an absent attribute is NEW_ATTR", r['status'] == 'NEW_ATTR', r['status'])
    r = res[("FE.stream['corn_stover'].price", True)]
    check("missing registry key is MISSING", r['status'] == 'MISSING', r['status'])
    r = res[("FE.stream['CSL'].price", True)]
    check("existing registry key is OK", r['status'] == 'OK', r['status'])
    r = res[('FE.stream.DAP.price', True)]
    check("DAP is MISSING and tagged documented", r['status'] == 'MISSING' and bool(r['documented']))
    check("dynamic entries have status DYNAMIC", all(x['status'] == 'DYNAMIC' for x in A.audit_flowsheet(fe, dyn)))
    r = res[('FE.stream.ethanol.imol', False)]
    check("a read of a non-existent attribute on a stream is MISSING (mock has no imol)",
          r['status'] == 'MISSING', r['status'])
    r = res[('FE.stream.NaOH_getattr', False)]
    check("getattr-form lookup of a missing stream is MISSING", r['status'] == 'MISSING', r['status'])
    r = [x for x in A.audit_flowsheet(fe, entries) if x['chain'] == 'FE.stream.Urea.price']
    check("plain-assignment form AND setattr form on an internal stream are both ROLE_WARN (two entries)",
          len(r) == 2 and all(x['status'] == 'ROLE_WARN' for x in r), str([x['status'] for x in r]))
    r = res[('FE.GT.ins[3]', False)]
    check("a guarded-looking IndexError read is READ_ERROR, not MISSING", r['status'] == 'READ_ERROR', r['status'])
    r = res[("FE.stream['CSL']", True)]
    check("item assignment is UNTESTED", r['status'] == 'UNTESTED', r['status'])
    r = res[('FE.FU.price', True)]
    check("an object with .ins is not treated as a stream (no ROLE_WARN)", r['status'] == 'OK' and r['role'] == '',
          f"{r['status']} {r['role']!r}")
    r = res[('FE.PWC.price', True)]
    check("price on a non-stream object is NEW_ATTR, never ROLE_WARN", r['status'] == 'NEW_ATTR', r['status'])

    print("\n== suggestions and feed table ==")
    near = one("try:\n    FE.stream.Caustic.price = 1\nexcept AttributeError:\n    pass\n")[0]
    check("near-miss name gets a 'did you mean'", 'caustic' in near['suggestions'], str(near['suggestions']))
    near = one("try:\n    FE.stream['Caustic'].price = 1\nexcept KeyError:\n    pass\n")[0]
    check("near-miss registry KEY gets a 'did you mean'", 'caustic' in near['suggestions'], str(near['suggestions']))
    far = one("try:\n    FE.stream.zzzzzz.price = 1\nexcept AttributeError:\n    pass\n")[0]
    check("a name with no near neighbour gets no suggestion", far['suggestions'] == [])
    rows = A.feed_table(fe)
    ids = [x[0] for x in rows]
    check("feed table lists purchased feeds only", ids == ['CSL', 'Urea_purchased', 'caustic'], str(ids))
    check("feed table carries price and flow", rows[0][1] == 0.07 and rows[0][2] == 10.0, str(rows[0]))

    print("\n== conditional (ETJ-only) names ==")
    etj = "try:\n    FE.stream.RN.price = 1\nexcept AttributeError:\n    pass\n"
    check("RN missing with build_etj=False is tagged conditional", bool(one(etj, build_etj=False)[0]['conditional']))
    check("RN missing with build_etj=True is NOT tagged", not one(etj, build_etj=True)[0]['conditional'])
    check("RN missing with build_etj unknown is NOT tagged", not one(etj, build_etj=None)[0]['conditional'])
    other = "try:\n    FE.stream.NaOH.price = 1\nexcept AttributeError:\n    pass\n"
    check("a non-ETJ missing name is never tagged conditional", not one(other, build_etj=False)[0]['conditional'])
    c1 = A.summarize(one(etj, build_etj=False))[1]
    c2 = A.summarize(one(etj, build_etj=True))[1]
    check("conditional MISSING is not counted as hard; unconditional is", c1 == 0 and c2 == 1, f"{c1} {c2}")
    c3 = A.summarize(one("try:\n    FE.stream.DAP.price = 1\nexcept AttributeError:\n    pass\n"))
    check("documented MISSING is not counted as hard", c3[0].get('MISSING') == 1 and c3[1] == 0, str(c3))
    r201 = "try:\n    FE.R201.catalyst_price = 1\nexcept AttributeError:\n    pass\n"
    rr = one(r201, build_etj=False)[0]
    check("R201 that exists as another unit is NEW_ATTR and tagged conditional with build_etj=False",
          rr['status'] == 'NEW_ATTR' and bool(rr['conditional']), f"{rr['status']} {bool(rr['conditional'])}")
    check("... and is a counted warning with build_etj=True", A.summarize(one(r201, build_etj=True))[2] == 1)
    check("... and not counted when conditional", A.summarize(one(r201, build_etj=False))[2] == 0)
    check("the detail line names the class of the unit that owns the ID", 'PlainThing' in rr['detail'], rr['detail'])
    c4 = A.summarize(one("try:\n    FE.PWC.plain_new = 1\nexcept AttributeError:\n    pass\n"))
    check("NEW_ATTR counts as a warning, not a hard problem", c4[1] == 0 and c4[2] == 1, str(c4))

    print("\n== read-only guarantee and summary ==")
    A.audit_flowsheet(fe, entries)
    check("audit changed nothing on the flowsheet (prices, flows, attributes, slots)", snapshot(fe) == before)
    counts, hard, soft = A.summarize(A.audit_flowsheet(fe, entries))
    check("summary counts are consistent", sum(counts.values()) == len(entries))
    check("hard and soft counts are both positive on this source", hard >= 3 and soft >= 3, f"{hard} {soft}")

    print("\n== path setup (same sys.path set-up as the fork scripts) ==")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td).resolve()
        (root / 'ATJ').mkdir()
        cbp = root / 'CBP_Biorefinery'
        here = cbp / 'Biorefinery grouped by feedstock choice' / 'Cornstover' / 'Pellet'
        here.mkdir(parents=True)
        (cbp / 'cbp_reactor.py').write_text('', encoding='utf-8')
        saved = list(sys.path)
        try:
            added, note = A._bootstrap_sys_path(here)
            expect = {str(here.parent), str(cbp), str(root / 'ATJ'), str(here),
                      str(cbp / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation')}
            check("all five project folders are added when the tree is found", set(added) == expect and note == '',
                  f"{sorted(set(added) ^ expect)} {note!r}")
            check("the Cornstover folder (where parameters.py lives) is on sys.path", str(here.parent) in sys.path)
            check("the folder order matches the fork scripts (Cornstover first)", sys.path[0] == str(here.parent), sys.path[0])
            added2, _ = A._bootstrap_sys_path(here)
            check("running it twice adds nothing the second time", added2 == [])
        finally:
            sys.path[:] = saved
        lone = root / 'lonely'
        lone.mkdir()
        saved = list(sys.path)
        try:
            added, note = A._bootstrap_sys_path(lone)
            check("without cbp_reactor.py above, it adds only what it can and says so",
                  str(lone.parent) in added and str(lone) in added and 'cbp_reactor.py' in note, f"{added} {note!r}")
        finally:
            sys.path[:] = saved
    with tempfile.TemporaryDirectory() as td2:
        root2 = Path(td2).resolve()
        half = root2 / 'half' / 'x' / 'y'
        half.mkdir(parents=True)
        (root2 / 'half' / 'cbp_reactor.py').write_text('', encoding='utf-8')
        saved = list(sys.path)
        try:
            added, note = A._bootstrap_sys_path(half)
            check("without an ATJ folder above, it adds CBP_Biorefinery but notes the ATJ gap",
                  str(root2 / 'half') in added and 'ATJ' in note and not any(a.endswith('/ATJ') for a in added),
                  f"{added} {note!r}")
        finally:
            sys.path[:] = saved

    print("\n== command line ==")
    with tempfile.TemporaryDirectory() as td:
        bad_src = tmp_source(td, 'bad.py', other)
        good_src = tmp_source(td, 'good.py', "try:\n    FE.stream.caustic.price *= 0.8\nexcept AttributeError:\n    pass\n")
        warn_src = tmp_source(td, 'warn.py', "try:\n    FE.PWC.plain_new = 1\nexcept AttributeError:\n    pass\n")
        none_src = tmp_source(td, 'none.py', "x = 1\n")
        etj_src = tmp_source(td, 'etj.py', etj)
        syn_src = tmp_source(td, 'syntax_error.py', "def (:\n")

        b = FakeBuilder(MockFE())
        with fake_model(b):
            code, out = run_main(['--build-etj', '0', '--files', bad_src])
            check("problems found -> exit 1", code == 1, f"{code}")
            check("the builder was called with build_etj=False and cost_year='2019' only",
                  b.kw == {'build_etj': False, 'cost_year': '2019'}, str(b.kw))
            check("the report names the missing stream", 'FE.stream.NaOH.price' in out and 'MISSING' in out)
            b.kw = None
            code, out = run_main(['--build-etj', '1', '--files', good_src])
            check("clean source -> exit 0", code == 0, f"{code}")
            check("--build-etj 1 passes build_etj=True", b.kw == {'build_etj': True, 'cost_year': '2019'}, str(b.kw))
            code, _ = run_main(['--build-etj', '0', '--files', warn_src])
            check("warning only -> exit 0 without --strict", code == 0, f"{code}")
            code, _ = run_main(['--build-etj', '0', '--files', warn_src, '--strict'])
            check("warning only -> exit 1 with --strict", code == 1, f"{code}")
            code, _ = run_main(['--build-etj', '0', '--files', etj_src])
            check("ETJ-only name missing with --build-etj 0 -> exit 0", code == 0, f"{code}")
            code, _ = run_main(['--build-etj', '1', '--files', etj_src])
            check("ETJ-only name missing with --build-etj 1 -> exit 1", code == 1, f"{code}")
            code, out = run_main(['--build-etj', '0', '--files', str(Path(td) / 'nope.py')])
            check("a missing source file -> exit 2", code == 2, f"{code}")
            code, out = run_main(['--build-etj', '0', '--files', none_src])
            check("zero entries to audit -> exit 2, not a clean pass", code == 2 and 'nothing to audit' in out, f"{code}")
            code, _ = run_main(['--build-etj', '0', '--files', syn_src])
            check("a source file with a syntax error -> exit 2", code == 2, f"{code}")
            code, _ = run_main(['--static', '--files', str(Path(td) / 'nope.py')])
            check("--static with a missing file -> exit 2", code == 2, f"{code}")
            code, out = run_main(['--static', '--files', bad_src])
            check("--static with a file -> exit 0 and lists the lookup", code == 0 and 'FE.stream.NaOH.price' in out, f"{code}")
            rerr_src = tmp_source(td, 'rerr.py', "try:\n    FE.GT.ins[3]\nexcept AttributeError:\n    pass\n")
            code, _ = run_main(['--build-etj', '0', '--files', rerr_src])
            check("READ_ERROR only -> exit 0 without --strict", code == 0, f"{code}")
            code, _ = run_main(['--build-etj', '0', '--files', rerr_src, '--strict'])
            check("READ_ERROR only -> exit 1 with --strict", code == 1, f"{code}")
            dyn_src = tmp_source(td, 'dyn.py', "try:\n    FE.stream[sid].price = 1\nexcept KeyError:\n    pass\n")
            code, out = run_main(['--build-etj', '0', '--files', dyn_src])
            check("DYNAMIC only -> exit 0 (not counted as a failure)", code == 0 and 'DYNAMIC' in out, f"{code}")
            nonutf = Path(td) / 'latin.py'
            nonutf.write_bytes(b"x = '\xe9'\n")
            code, _ = run_main(['--build-etj', '0', '--files', str(nonutf)])
            check("a non-UTF-8 source file -> exit 2", code == 2, f"{code}")
            code, _ = run_main(['--build-etj', '0', '--files', td])
            check("a directory given as a source file -> exit 2", code == 2, f"{code}")
            code, _ = run_main(['--static', '--files', syn_src])
            check("--static with a syntax-error file -> exit 2", code == 2, f"{code}")
            saved = A.DEFAULT_STATIC_FILES
            A.DEFAULT_STATIC_FILES = ()
            try:
                code, _ = run_main(['--static'])
            finally:
                A.DEFAULT_STATIC_FILES = saved
            check("--static with no default files found -> exit 2", code == 2, f"{code}")
            import os
            cwd = os.getcwd()
            os.chdir(td)
            try:
                code, _ = run_main(['--static', '--files', 'bad.py'])
            finally:
                os.chdir(cwd)
            check("a relative --files path resolves against the current directory", code == 0, f"{code}")
            st_json = Path(td) / 'static.json'
            code, _ = run_main(['--static', '--files', bad_src, '--out', str(st_json)])
            check("--static --out writes the inventory JSON",
                  code == 0 and json.loads(st_json.read_text(encoding='utf-8'))[0]['chain'] == 'FE.stream.NaOH.price')
            out_json = Path(td) / 'result.json'
            code, _ = run_main(['--build-etj', '0', '--files', bad_src, '--out', str(out_json)])
            data = json.loads(out_json.read_text(encoding='utf-8'))
            check("--out writes parseable JSON with statuses and without internal parts",
                  data and data[0]['status'] == 'MISSING' and 'parts' not in data[0], str(data[:1]))
            check("no file is written without --out", not (Path(td) / 'silent_skip_audit_result.json').exists())

        b24 = FakeBuilder(MockFE())
        with fake_model(b24):
            code, _ = run_main(['--build-etj', '0', '--cost-year', '2024', '--cepci', '1.5',
                                '--electricity-price', '2.5', '--cornstover-price', '3.5', '--files', good_src])
            check("2024 passes exactly the three prices given and nothing else",
                  b24.kw == {'build_etj': False, 'cost_year': '2024', 'cepci': 1.5,
                             'electricity_price': 2.5, 'cornstover_price': 3.5}, str(b24.kw))
            code, _ = run_main(['--build-etj', '0', '--cost-year', '2024', '--files', good_src])
            check("2024 without prices is rejected (exit 2)", code == 2, f"{code}")

        with fake_model(FakeBuilder(MockFE(), raise_exc=ValueError("2019 default"))):
            code, out = run_main(['--build-etj', '0', '--files', good_src])
            check("a builder exception -> exit 2 (not 1) with the reason printed",
                  code == 2 and 'ValueError' in out and '2019 default' in out, f"{code}")
        with fake_model(FakeBuilder(MockFE(), no_F=True)):
            code, _ = run_main(['--build-etj', '0', '--files', good_src])
            check("a build result without the flowsheet key -> exit 2", code == 2, f"{code}")
        with fake_model(unimportable=True):
            code, out = run_main(['--build-etj', '0', '--files', good_src])
            check("model module import failure -> exit 2", code == 2 and 'Could not import' in out, f"{code}")
            check("... and the message explains the 'parameters' path requirement", "'from parameters import" in out, out[-300:])
        code, _ = run_main([])
        check("no mode given -> exit 2", code == 2, f"{code}")

    bad = [lbl for lbl, ok in _results if not ok]
    print(f"\n{len(_results) - len(bad)}/{len(_results)} checks passed")
    if bad:
        print("FAILED:", *bad, sep="\n  ")
    return 1 if bad else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
