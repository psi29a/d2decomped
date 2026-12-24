# SOURCE: player data release no-op — game.exe 1.14d

`FUN_0066a260`, the step `units.md` lists in the release sequence of
`player_data_free` (units.md:76 and units.md:183-184) and that
game-calls.tsv records as called by `FUN_00622060`. Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x66a260 0x66a280 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_0066a260` | `player_data_release_noop` | one byte, `C3`, a bare RET: the function changes no register, flag or memory and gives back the incoming EAX. XrefsTo (2026-12-21) shows one call site, `0x6220c6` in `player_data_free` (`0x622060`, names.tsv), between the last handle-pair release of the loop at units.md:183 and the block free at Units.cpp line 0xf76. The step it once stood for is not visible in 1.14d; the neighbouring `0066a270` (`stub_66a270`) is a bare RET too. | counterpart of no d2d code: the ported caller runs its own release without an empty step, so there is nothing to compare (not compared) |

## Reading

Disasm 0x66a260..0x66a280 (2026-12-21): `0066a260 RET`. The caller
`player_data_free` (ported; its Ghidra comment names the oracle docs)
releases six handles in pairs over the block at `+0x14`, then calls this
function with no arguments of its own, frees the block on line 0xf76 and
zeroes `+0x14`. Because a bare RET touches nothing, EAX arrives at the
caller as it left; the caller ignores the answer.

## Oracle

`tools/emu/player_data_release_noop.py` runs through `_leaf_rig`, the shared
harness for short leaves: it executes the function byte-for-byte from the
image with seeded registers (EAX taking edge and random values), a declared
input region and a stop address, then compares EAX against the model (the
incoming EAX), the store list (none), the final ESP (entry plus the return
word only) and the preserved callee-saved registers. 300 cases at the default
count; `--mutation-check` catches both of the harness mutations
("flip result bit", "wrong stack cleanup"), at the default count and at
`--count 1`:

```
cd d2decomped/tools/emu && .venv/bin/python player_data_release_noop.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python player_data_release_noop.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```