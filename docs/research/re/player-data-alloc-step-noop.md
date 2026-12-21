# SOURCE: player data alloc step no-op — game.exe 1.14d

`FUN_0066a250`, the final step `units.md:183-184` lists in the construction of
the player data ("`+0x4c` = 0, then `FUN_0066a250`"). Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x66a250 0x66a270 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_0066a250` | `player_data_alloc_step_noop` | three bytes, `C2 04 00`, a bare `RET 4`: the one stack word (the data pointer the caller pushed) is dropped and no register, flag or memory changes; EAX passes through. XrefsTo (2026-12-21) shows one call site, `0x622047` in `player_data_alloc` (`0x621f90`, names.tsv), after the store of 0 at data +0x4c and as the last action before the alloc returns; units.md:183-184 lists it there. | counterpart of no d2d code: the verified port finishes its player-data construction directly, so there is nothing to compare (not compared) |

## Reading

Disasm 0x66a250..0x66a270 (2026-12-21): `0066a250 RET 4`. The sibling
`0066a260` (`player_data_release_noop`, quest-kind and release families in
this range) is the empty step on the free side; units.md:183-184 lists both in
the player-data sequences.

## Oracle

`tools/emu/player_data_alloc_step_noop.py` runs through `_leaf_rig`, the shared
harness for short leaves: the function executes byte-for-byte from the image
with seeded registers (EAX taking edge and random values), a stop address, and
the harness's four-byte stack cleanup expectation. 300 cases at the default
count; `--mutation-check` catches both of the harness mutations ("flip result
bit", "wrong stack cleanup"), at the default count and at `--count 1`:

```
cd d2decomped/tools/emu && .venv/bin/python player_data_alloc_step_noop.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python player_data_alloc_step_noop.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```