# SOURCE: int3 breakpoint stub — game.exe 1.14d

`FUN_0041c160`, the one-byte break the error reporter calls on its IDCANCEL branch.
Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x41c160 0x41c170 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_0041c160` | `int3_breakpoint_stub` | one byte, `cc`: a software breakpoint sitting between FUN_0041c140's closing `RET` at 0x41c15e and the next entry at 0x41c170 (Ghidra labels it `__break10`, game-functions.tsv); the byte right after it, at 0x41c161, is a `c3` and cc padding follows up to 0x41c170. XrefsTo (2026-12-22): one call site, `0x41cf3a`, inside FUN_0041caf0 — the error reporter of source-error-detail.md pumps `MessageBoxA` through the IAT slot `[0x6cc464]` and switches on its result: a 7 (IDNO) with a non-zero fifth argument returns 1, and a 2 (IDCANCEL) calls this stub before pushing 1 and calling FUN_0041c360. Run as entered it traps once and then returns through the `c3` at 0x41c161 | no counterpart for the stub itself |

## Reading

Disasm 0x41c150..0x41c180 (2026-12-22): FUN_0041c140 (which starts at 0x41c140) ends in `RET` at
0x41c15e; 0x41c160 decodes as a lone `INT3`; the next Ghidra entry is 0x41c170. A pefile read
of 0x41c160..0x41c16f (2026-12-22) gives `cc c3` followed by cc padding, so the stub is a
breakpoint whose trailing RET sends any call straight back. The caller context, disasm
0x41cee0..0x41cf45: after `CALL 0x41c1e0` (the storm unlock of source-module.md), `[EBP+0x18]`
(the allow-continue argument) and the dialog result in EDI drive two branches — result 7 with
allow-continue set returns 1, result 2 calls this stub at 0x41cf3a.

## Oracle

`tools/emu/int3_breakpoint_stub.py` runs the entry under `emu.Emu` with a UC_HOOK_INTR counter
(x86 reports INT3 as interrupt vector 3) and a code-range trace over 0x41c160..0x41c162, then
compares against a one-line model — the same shape the other leaf oracles use. It asserts one
trap, the two executed addresses `[0x41c160, 0x41c161]`, the six incoming registers back out
unchanged (EAX, EBX, ECX, EDX, ESI, EDI) and an untouched scratch block. 50 cases at the default
count and both mutations ("expects a second breakpoint trap", "expects eax with its low bit
flipped") caught at the default count and at `--count 1`.

```
cd d2decomped/tools/emu && .venv/bin/python int3_breakpoint_stub.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python int3_breakpoint_stub.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```