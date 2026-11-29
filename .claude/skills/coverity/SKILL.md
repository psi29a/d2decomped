---
name: coverity
description: Sweep Coverity Scan's open issues for d2decomped — list them with tools/coverity.py, read each at the commit the scan built, fix it with the house pattern for its checker (or triage it, with the maintainer's OK), and check the next scan. Use for "coverity sweep", "coverity issues", a CID, or "why does Coverity keep finding X".
---

# Coverity sweep

Coverity Scan builds main twice a day (`.github/workflows/coverity.yml`)
and reads the whole program, tests included. Its findings arrive after a
merge, so a sweep is a follow-up pull request. Reading the project's
issues needs the maintainer's Coverity credentials (`tools/coverity.py
--help`); a contributor without them can still fix a CID someone quotes.

## 1. List and read

```sh
git fetch origin && git switch -c coverity-sweep-<n> origin/main
python3 tools/coverity.py list                # open, untriaged, in the last scan
python3 tools/coverity.py show CID [CID ...]  # each issue, its line as the scan read it
```

`show` prints the line at the scanned commit (`at 10cc53438: ...`): main
moves between scans, so the current file's line can be another statement
or blank. Read the code there and at HEAD. Already fixed at HEAD? Nothing
to do; it drops off at the next scan. The reported line is where the
checker's event is, which may be a use rather than the declaration. A
lambda shows up twice (`operator ()` and `_FUN`): one fix closes both.

## 2. Fix, by checker

| Checker | The fix here |
|---|---|
| COPY_INSTEAD_OF_MOVE | `std::move` on the last use, or build in place (`emplace_back()`, then fill). Check the name isn't read later, in a loop's next pass too. |
| AUTO_CAUSES_COPY | Name the type (`const CalcEnv env = merc ? merc_calc_env() : calc_env();`), or `const auto&` where a reference is right. A copy on purpose names its type and says why (`// kept to put back`). |
| PASS_BY_VALUE | `const&`; a function that changes it copies once, inside. |
| UNCAUGHT_EXCEPT | `int main() try { ... } catch (const std::exception& error)` (tests/README.md). |
| TAINTED_SCALAR | `tests/case_input.hpp`'s `arg_in` / `read_in`. Bound the value the loop runs to, not a difference (662638: `last - first <= N` didn't count). |
| CHECKED_RETURN | Check it; if dropping it is right, `static_cast<void>(...)` with why. |
| FORWARD_NULL, REVERSE_INULL, INVALIDATE_ITERATOR | Check before use: `find` against `end()`, a pointer before `->`, an index instead of a reference across a `push_back`. |
| ASSERT_SIDE_EFFECT | Call first, assert after: `const bool sent = host->send(...); assert(sent);`. |
| COPY_PASTE_ERROR, IDENTICAL_BRANCHES, DEADCODE, OVERRUN, UNINIT | Often a real bug. In ported code, check game.exe before changing what d2d does: that's a port (AGENTS.md "Fix or port": a test, the address). |

AGENTS.md §7 "Move, don't copy" and tests/README.md "Moves, a caught main,
bounded input" are the same rules written for new code.

## 3. Triage, only with the maintainer's OK

Triage writes to Coverity, so it's an outward action: ask first, each time.

```sh
python3 tools/coverity.py triage CID --as fp|intentional --comment "why, in a line"
```

Past verdicts, for the same cases: False Positive for UNINIT on a
struct a read fills (MPQ, compcode tables) and for a USE_AFTER_MOVE the
code never reaches; Intentional for a wrap a hash or RNG relies on
(INTEGER_OVERFLOW), `time()` kept to 32 bits (Y2K38_SAFETY), and a copy
kept to restore later.

## 4. Commit and check

- One commit per fix kind, the CIDs in its subject:
  `coverity: four tests move what they hand on (CIDs 662647, 662659)`.
- `python3 tools/presubmit.py --quick`, the touched tests, then the whole
  `ctest` with the game data (AGENTS.md §4 step 5).
- After the next scan of main, `list` again. A CID still open means the
  fix didn't satisfy the checker: read `show` again and fix it another way.

## 5. When a class keeps coming back

```sh
python3 tools/coverity.py history    # d2d's own issues, fixed ones too: by checker, tests or code, the week it arrived
```

A checker that keeps arriving is a rule to add, not a sweep to repeat: a
line in tests/README.md or AGENTS.md §7, a check in `.clang-tidy`, or a
`tools/pr_guard.py` check if it can be decided from the text. The last
line of `history` gives the last scan's build: a file that failed to
compile under `cov-build` isn't analyzed at all, and the workflow's
`coverity-build-log` artifact names it.
