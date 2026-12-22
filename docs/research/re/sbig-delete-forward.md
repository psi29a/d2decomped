# SOURCE: SBig delete forward — game.exe 1.14d

`FUN_0052a600`, the forwarder srp-client-start.md shows in action ("delete a" at
`0x528737`, "delete the result" at `0x52874a`). Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x52a600 0x52a610 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_0052a600` | `sbig_delete_forward` | seven bytes, `51 e8 3a a8 ef ff c3`: `PUSH ECX` / `CALL FUN_00424e40` (`sbig_delete`, ret 4) / bare RET — the pointer in ECX goes to sbig_delete as its one stack word and the callee's EAX comes back through, so nothing is left on the stack and no other register changes. It is the calling-convention twin of `sbig_delete_head` (`FUN_0041d330`, which forwards `[ECX]` instead). XrefsTo (2026-12-22): 31 call sites in 10 functions, the SRP exchange helpers of srp-sha.md — `srp_client_start` (`0x528737`, `0x52874a`), `FUN_00528660` (the salt/verifier creator), `FUN_00528630`, `FUN_005285a0`, `FUN_00528760`, `FUN_005280c0`, `FUN_005281d0`, `FUN_00528970`, `FUN_005289f0`, `FUN_00528ac0` — each deleting an SBig number it just computed. | counterpart of no d2d code: the port computes its SRP numbers in C++ (not compared) |

## Reading

Disasm 0x52a600..0x52a610 (2026-12-22): `PUSH ECX` / `CALL 0x00424e40` / `RET`. sbig_delete
(names.tsv) reads its pointer from `[EBP+8]`, runs `sbig_clear` on a non-null one before
the free, and ends on `RET 4`; the thunk's push is that argument, so the call leaves the
entry ESP. The raw bytes past the RET are `cc cc cc cc`.

## Oracle

`tools/emu/sbig_delete_forward.py` hooks sbig_delete to record the pointer it receives
instead of letting the real free run, then compares against a one-line model — the same
shape as `sbig_delete_head.py` uses for its sibling. 50 cases at the default count and
both mutations ("forwards the head field instead", "forwards null instead of the pointer")
caught at the default count and at `--count 1`.

```
cd d2decomped/tools/emu && .venv/bin/python sbig_delete_forward.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python sbig_delete_forward.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```