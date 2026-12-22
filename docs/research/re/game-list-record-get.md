# SOURCE: game list record get — game.exe 1.14d

`FUN_00449d50`, the getter mcp-connect.md:136 lists ("returns `0x799108`, the
game list record"). Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x449d50 0x449d70 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_00449d50` | `game_list_record_get` | six bytes, `b8 08 91 79 00 c3`: `MOV EAX,0x799108` then a bare RET — the fixed address of the game-list record, the 0x18c-byte block mcp-connect.md:63 describes; nothing is read or written. XrefsTo (2026-12-21) shows one call site, `0x4415cf` in `bnet_poll` (`FUN_00441500`). The neighbouring `FUN_00449d60` zeroes the same record with a 0x18c memset. | counterpart of no d2d code: this getter has no ported counterpart (not compared) |

## Reading

Disasm 0x449d50..0x449d70 (2026-12-21): `MOV EAX,0x799108` / `RET`, then the
zeroing sibling's frame (`PUSH 0x18c` / `PUSH 0x0` / `PUSH 0x799108` into the
memset at `0x681ef0`). chatdlg.md:214 records the MCP side filling the record
(`FUN_0044b2d0`).

## Oracle

`tools/emu/game_list_record_get.py` runs through `_leaf_rig`, the shared harness
for short leaves: the function executes byte-for-byte from the image with seeded
registers and a stop address; the model returns the fixed 0x799108. 300 cases at
the default count; `--mutation-check` catches both of the harness mutations
("flip result bit", "wrong stack cleanup"), at the default count and at
`--count 1`:

```
cd d2decomped/tools/emu && .venv/bin/python game_list_record_get.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python game_list_record_get.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```