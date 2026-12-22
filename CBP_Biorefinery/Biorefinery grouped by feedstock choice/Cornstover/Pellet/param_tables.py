"""Load parameters.py into compact dictionaries that keep each value's section and source note.

    from param_tables import load
    P = load()            # finds parameters.py in this folder or any folder above it

    P.value['CEPCI']                          -> 800
    P.note['CEPCI']                           -> 'Chemical Engineering Plant Cost Index, 2024 annual avg'
    P.section['CEPCI']                        -> 'SECTION 3 - TEA Economic Basis'
    P.by_section['SECTION 3 - TEA Economic Basis'] -> {'CEPCI': 800, 'ELECTRICITY_PRICE': 0.0813, ...}
    P.frame()                                 -> DataFrame: value, units/source, section
    P.unsourced()                             -> names whose comment cites no reference

Values come from importing the module, so derived constants (A = B * C) are correct.
Sections and notes come from reading the source, so every value keeps its reference.
"""
import ast
import importlib.util
import io
import tokenize
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Parameters:
    value: dict = field(default_factory=dict)       # NAME -> value
    note: dict = field(default_factory=dict)        # NAME -> trailing comment (units + reference)
    section: dict = field(default_factory=dict)     # NAME -> section heading it sits under
    by_section: dict = field(default_factory=dict)  # section -> {NAME: value}

    def frame(self):
        import pandas as pd
        return pd.DataFrame(
            [(n, self.value[n], self.note.get(n, ''), self.section.get(n, ''))
             for n in self.value],
            columns=['parameter', 'value', 'units / source', 'section'],
        ).set_index('parameter')

    def unsourced(self):
        """Names whose trailing comment names no reference -- the provenance check."""
        return [n for n, c in self.note.items()
                if not any(ch.isdigit() for ch in c) and '[' not in c]


def find(name='parameters.py', start=None):
    """Locate `name` in the current directory, then in each directory above it, then
    beside this file and above that. parameters.py lives in the Cornstover folder but
    most scripts run from Cornstover/Pellet, so a bare relative path misses it."""
    name = Path(name)
    if name.is_absolute():
        if not name.exists():
            raise FileNotFoundError(name)
        return name
    roots = [Path(start) if start else Path.cwd(), Path(__file__).resolve().parent]
    for root in roots:
        for folder in [root, *root.resolve().parents]:
            candidate = folder / name
            if candidate.is_file():
                return candidate
    raise FileNotFoundError(
        f"could not find {name} in {roots[0]} or any directory above it, "
        f"nor beside param_tables.py. Pass the full path to load().")


def load(path='parameters.py', quiet=True):
    path = find(path)
    src = path.read_text()

    # 1. values: import the module, so computed constants come out right
    spec = importlib.util.spec_from_file_location(f'_params_{path.stem}', path)
    mod = importlib.util.module_from_spec(spec)
    if quiet:
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            spec.loader.exec_module(mod)
    else:
        spec.loader.exec_module(mod)

    # 2. metadata: section headings and trailing comments, by line number
    headings, trailing = {}, {}
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type != tokenize.COMMENT:
            continue
        text = tok.string.lstrip('#').strip()
        if tok.line.lstrip().startswith('#'):          # a comment on its own line
            if text.upper().startswith('SECTION'):
                headings[tok.start[0]] = text.replace('\u2014', '-').strip()
        else:                                          # a comment after code
            trailing[tok.start[0]] = text

    # 3. join them on the assignment line
    P = Parameters()
    for node in ast.parse(src).body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or not target.id.isupper():
            continue
        name = target.id
        if not hasattr(mod, name):
            continue
        line = max((ln for ln in headings if ln < node.lineno), default=None)
        sec = headings.get(line, '(no section)')
        P.value[name] = getattr(mod, name)
        P.note[name] = trailing.get(node.lineno, '')
        P.section[name] = sec
        P.by_section.setdefault(sec, {})[name] = getattr(mod, name)
    return P


if __name__ == '__main__':
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else 'parameters.py'
    print(f'reading {find(target)}')
    P = load(target)
    print(f'{len(P.value)} parameters in {len(P.by_section)} sections\n')
    for sec, d in P.by_section.items():
        print(f'{sec}  ({len(d)})')
        for n, v in list(d.items())[:3]:
            print(f'    {n:32s} {v!r:>18}   {P.note[n][:46]}')
        if len(d) > 3:
            print(f'    ... {len(d) - 3} more')
    print(f'\nno reference in the trailing comment ({len(P.unsourced())}):')
    print('   ', ', '.join(P.unsourced()) or 'none')
