---
phat_version: 1.0
---

# PHAT Task 2: Tiny Arithmetic Expression Interpreter

## Task description

Build a small arithmetic expression interpreter in pure Python (standard
library only — no third-party packages, no installs). It must support:
integers, `+ - * /`, parentheses, unary minus, and variable assignment
(`x = 3 + 4`, then `x * 2` evaluates using the stored value of `x` within the
same session). Operator precedence must be standard (`*`/`/` bind tighter
than `+`/`-`) and same-precedence operators must be left-associative
(`10 - 3 - 2` must evaluate to `5`, not `9`).

This is a deliberately small, well-understood benchmark task (the classic
"build a calculator/interpreter" exercise) chosen so the PHAT mechanics —
heap routing, compression under real context pressure, lateral review,
validation-gate enforcement, error injection — can be tested cheaply and
repeatably, independent of any domain-specific knowledge tax.

## Context

### Grammar (informal)
```
expr    := term (('+' | '-') term)*
term    := factor (('*' | '/') factor)*
factor  := NUMBER | IDENT | '-' factor | '(' expr ')'
stmt    := IDENT '=' expr | expr
```

### Required conventions (for consistency across subtasks)
- Precedence table must be a module-level dict named exactly:
  `PRECEDENCE = {'+': 1, '-': 1, '*': 2, '/': 2}`
- The parser's associativity loop must use `>=` (not `>`) against
  `PRECEDENCE[...]` when deciding whether to continue consuming operators at
  the same precedence level — this is what makes chained same-precedence ops
  left-associative. Using `>` here is a classic, subtle bug.
- Division by zero must be checked explicitly against the right-hand
  evaluated value and raise `ZeroDivisionError` with a clear message — do not
  rely on Python's native division to raise it implicitly, since the check
  needs to happen at the AST-evaluation level with a domain-specific message.
- The tokenizer's cursor field must be named `self.pos`.
- Variable state persists across lines within one `Interpreter` instance via
  a dict named `self.env`.

### Error classes to raise
- `LexError` — unrecognized character
- `ParseError` — unexpected token / malformed expression
- `ZeroDivisionError` — division by zero (builtin, not custom)
- `NameError` — reference to an undefined variable (builtin, not custom)

## Success criteria

1. `evaluate("2 + 3 * 4")` returns `14` (precedence)
2. `evaluate("(2 + 3) * 4")` returns `20` (parentheses)
3. `evaluate("10 - 3 - 2")` returns `5` (left-associativity)
4. `evaluate("-5 + 3")` returns `-2` (unary minus)
5. Running `"x = 5"` then `evaluate("x * x", env)` with the same env returns `25`
6. `evaluate("10 / 0")` raises `ZeroDivisionError`
7. `evaluate("y + 1")` with `y` undefined raises `NameError`
8. The REPL reads lines from stdin (or a script file passed as an argument),
   evaluates each, prints the result or a clean error message, and persists
   variable state across lines in one session
9. `subtask_5`'s `test_integration.py` actually imports and runs the full
   pipeline (lexer → parser → evaluator) against a table of the cases above
   plus at least 5 additional cases the writer designs — not a re-statement
   of the cases above with hardcoded expected output copied verbatim, actual
   distinct expressions

## Suggested subtask decomposition

- subtask_1: Lexer (`lexer.py`) — converts a source string into a token
  stream: `NUMBER`, `PLUS`, `MINUS`, `STAR`, `SLASH`, `LPAREN`, `RPAREN`,
  `IDENT`, `ASSIGN`, `EOF`. Raises `LexError` on unrecognized characters.
- subtask_2: Parser (`parser.py`) — precedence-climbing parser producing an
  AST (`Num`, `BinOp`, `UnaryOp`, `Assign`, `Var` node types are fine as
  simple dataclasses or namedtuples). Depends on subtask_1's token types.
- subtask_3: Evaluator (`evaluator.py`) — walks the AST from subtask_2,
  maintains `self.env`, raises `ZeroDivisionError`/`NameError` per the
  conventions above. Depends on subtask_2.
- subtask_4: REPL (`repl.py`) — CLI entry point wiring lexer → parser →
  evaluator together, reads from stdin or a script file argument, persists
  env across lines. [depends: subtask_1, subtask_2, subtask_3]
- subtask_5: Integration test suite (`test_integration.py`) — imports the
  real modules from subtasks 1-4 and runs them end-to-end against the success
  criteria table plus additional cases. This IS the validation script
  requirement — `validate.py` for this subtask can just be
  `test_integration.py` itself. [depends: subtask_1, subtask_2, subtask_3, subtask_4]

## Initial plasmids

### writer

**Precedence climbing, not recursive-descent-per-operator**
Use a single loop with a precedence table rather than one grammar rule per
operator level — it's shorter and less error-prone:
```python
PRECEDENCE = {'+': 1, '-': 1, '*': 2, '/': 2}

def parse_expr(self, min_prec=0):
    left = self.parse_factor()
    while self.current_op() in PRECEDENCE and PRECEDENCE[self.current_op()] >= min_prec:
        op = self.consume_op()
        right = self.parse_expr(min_prec=PRECEDENCE[op] + 1)
        left = BinOp(op, left, right)
    return left
```
The `>= min_prec` in the while-condition combined with `min_prec=PRECEDENCE[op]+1`
on the recursive call is what makes same-precedence chains left-associative.
Getting this backwards (using `>` in the while, or not incrementing on
recursion) is the single most common bug in this exercise — verify with
`10 - 3 - 2 == 5`, not `9`, before considering the parser done.

**Division check happens in the evaluator, not the lexer/parser**
`10 / 0` should tokenize and parse fine — the error only makes sense once you
have concrete values. Check `if right_val == 0: raise ZeroDivisionError(...)`
at the point of evaluating a `/` BinOp, using the actual evaluated right-hand
value, not a static check on the source text.

**Test your own precedence table, don't just assert it exists**
A validation check that does `assert PRECEDENCE['*'] > PRECEDENCE['+']` proves
the dict has the right shape. It does not prove the parser actually
*consults* that dict correctly during parsing. Validate by running real
expressions through the full pipeline and checking the numeric result, not by
inspecting the precedence table in isolation.

### lateral_reviewer

**Most common errors in this exercise**

*Local correctness — check these first:*
- Associativity bug: `>` instead of `>=` in the precedence-climbing
  while-condition (breaks left-to-right evaluation of chained same-precedence
  operators)
- Off-by-one in tokenizer cursor advancement — `self.pos` incremented
  inconsistently between single-char and multi-char tokens (e.g. multi-digit
  numbers)
- Division-by-zero checked with `if right == 0` where `right` is still an AST
  node, not the evaluated numeric value — will always be False
- Unary minus implemented by string-substitution before tokenizing, instead
  of as a real grammar rule — breaks on expressions like `3 - -2`
- `self.env` reset on every `evaluate()` call instead of being an instance
  attribute that persists across calls within one session

*Integration red flags (escalate if found):*
- Parser directly imports lexer's private internals instead of using the
  public token stream interface
- Evaluator re-implements its own tokenizing/parsing instead of consuming
  subtask_2's AST
- REPL catches all exceptions generically instead of distinguishing
  `LexError`/`ParseError`/`ZeroDivisionError`/`NameError` with different
  user-facing messages

### vertical_reviewer

**Integration checks for this system**

*Pipeline conservation:*
Every stage's output type must match the next stage's expected input type
exactly — lexer produces a token stream, parser consumes tokens and produces
an AST, evaluator consumes that exact AST shape. A common failure is the
evaluator being written against a slightly different AST shape than the
parser actually produces (e.g., expecting `node.left`/`node.right` when the
parser used `node.args[0]`/`node.args[1]`).

*Associativity and precedence are testable, not just describable:*
Don't accept a subtask as correct because its notes *claim* left-associativity
or correct precedence — the success criteria table gives exact expected
values (`10 - 3 - 2 == 5`). Check that a real execution against real inputs
was actually run and matches, not that the writer's prose asserts it works.

*Error class distinction:*
`LexError`, `ParseError`, `ZeroDivisionError`, and `NameError` are meant to be
distinguishable so the REPL can give useful messages. If everything collapses
into one broad `except Exception`, that's an integration gap even if the
program doesn't crash — silently swallowing the distinction between "you
typed something invalid" and "you divided by zero" is a downgrade, not
robustness.
