# SOURCE: quest kind 8 step no-op — game.exe 1.14d

`FUN_005991b0`, the "q8 on MonStats 0xe5" special case that preset-specials.md:146
lists inside the quest-binding section of `FUN_005436b0`. Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x5991b0 0x5991d0 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_005991b0` | `quest_kind_8_step_noop` | three bytes, `C2 04 00`, a bare `RET 4`: the one stack word (the record pointer) is dropped and no register, flag or memory changes; EAX passes through. XrefsTo (2026-12-21) shows one call site, `0x543744` in `FUN_005436b0`, on the arm where the quest id word is 8 and the record's +4 tag is 0xe5 (the preset-specials.md:146 "q8 on MonStats 0xe5" case); after the call that arm links the record with `FUN_005435c0` as its other arms do. | counterpart of no d2d code: the verified port runs its quest-binding special cases around this empty step, so there is nothing to compare (not compared) |

## Reading

Disasm 0x5991b0..0x5991d0 (2026-12-21): `005991b0 RET 4`. The caller
`FUN_005436b0` (d2d verified, components/rules/uniques.hpp:98; the Andariel
spawn path in act1-end.md:598 reaches it) pushes the record pointer, sets
ECX/EDX from its own registers and calls this stub, discards nothing further,
then links. The sibling `0x59c3b0` ("q0xc on MonStats 0xfa", preset-specials.md:147)
is the same shape at kind 0xc — traced as T599.

## Oracle

`tools/emu/quest_kind_8_step_noop.py` runs through `_leaf_rig`, the shared
harness for short leaves: the function executes byte-for-byte from the image
with seeded registers (EAX taking edge and random values), a stop address, and
the harness's four-byte stack cleanup expectation. 300 cases at the default
count; `--mutation-check` catches both of the harness mutations ("flip result
bit", "wrong stack cleanup"), at the default count and at `--count 1`:

```
cd d2decomped/tools/emu && .venv/bin/python quest_kind_8_step_noop.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python quest_kind_8_step_noop.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```