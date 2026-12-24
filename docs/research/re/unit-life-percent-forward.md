# SOURCE: unit life percent forward — game.exe 1.14d

`FUN_005dd280`, the forwarder four monster-AI threshold checks call with their unit.
Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x5dd280 0x5dd290 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_005dd280` | `unit_life_percent_forward` | seven bytes, `51 e8 9a 4c 04 00 c3`: `PUSH ECX` / `CALL FUN_00621f20` / bare RET — the pointer in ECX goes to `FUN_00621f20`, the whole-point life percentage (stat 6 >> 8 × 100 / max_life >> 8, which d2d ports as `monster.life_pct()`, components/game/ai/units.hpp:499), as its one stack word (the callee reads `[EBP+8]` and ends on `RET 4`), and the callee's EAX comes back through. XrefsTo (2026-12-22): four call sites, `0x5e31bb`, `0x5eff8a`, `0x5f07e9` and `0x5f1939`; three compare the answer against a signed table word at `[base + byte[+0x6d] * 2 + 0x56]` (disasm of each site), the fourth against the constant 25. `tools/emu/mon_ais.py:364` hooks it beside the real callee while replaying AI thinks. | counterpart of no d2d code for the thunk itself; the ported number is `monster.life_pct()` (not compared) |

## Reading

Disasm 0x5dd280..0x5dd290 (2026-12-22): `PUSH ECX` / `CALL 0x00621f20` / `RET`. The raw
bytes past the RET are `cc cc cc cc`. `FUN_00621f20` (monsters.md and monster-ai.md cite it
as "life %") takes its pointer on the stack and returns the percentage in EAX.

## Oracle

`tools/emu/unit_life_percent_forward.py` hooks `FUN_00621f20` to record the pointer it
receives instead of letting the stat reads run, then compares against a one-line model —
the same shape `sbig_delete_head.py` uses for its sibling thunk. 50 cases at the default
count and both mutations ("forwards the head field instead", "forwards null instead of
the pointer") caught at the default count and at `--count 1`.

```
cd d2decomped/tools/emu && .venv/bin/python unit_life_percent_forward.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python unit_life_percent_forward.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```