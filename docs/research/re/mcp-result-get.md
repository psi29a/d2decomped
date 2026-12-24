# SOURCE: mcp result get — game.exe 1.14d

`FUN_00449c00`, the dword getter over `DAT_0079929c` that bnet_poll and the frontend read as
the pending command. Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x449c00 0x449c10 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_00449c00` | `mcp_result_get` | six bytes, `a1 9c 92 79 00 c3`: `MOV EAX,[0x0079929c]` / bare RET — hands back the dword at `DAT_0079929c`, which mcp-connect-wait.md calls `mcp_result` (the connect path stores 0xb and 2 there, publish_arg_79929c copies a stack argument into it) and bn-poll.md reads as "the command" that steers the handshake and packet dispatch. XrefsTo (2026-12-22): sixteen call sites — three in `frontend_char_enter` (0x434b66, 0x434b74, 0x434bcd), one in the unnamed FUN_00432400 (0x43243d), one in `frontend_mcp_check` (0x4349f0), four in the unnamed FUN_00435e10 (0x435e38, 0x435f03, 0x435f2e, 0x4360fd), one in the unnamed FUN_0043b520 (0x43b5b8), three in `bnet_poll` (0x4415ec, 0x44168a, 0x44179b), two in the unnamed FUN_00441a90 (0x441b30, 0x441b5a) and one in an unnamed block at 0x443897 | no counterpart for the getter; the mcp words stay game-side state |

## Reading

Disasm 0x449c00..0x449c10 (2026-12-22): `MOV EAX,[0x0079929c]` then a bare `RET`. The raw
bytes are `a1 9c 92 79 00 c3`. The siblings in the same page are getters and setters over the
 neighbouring mcp words (read_dword_7992e8, publish_arg_79929c in names.tsv); mcp-connect-wait.md
 disassembles the writers (`MOV dword ptr [0x0079929c],0xb` at 0x449fdf, `...,0x2` at 0x44a057),
 and bn-poll.md documents the command switch that consumes this getter's answer.

## Oracle

`tools/emu/mcp_result_get.py` runs the six bytes through `_leaf_rig` — a direct-load dword
getter, so the rig exercises the byte-order variants; the zero-edge carry keeps a single-case
run honest. The harness mutations ("flip result bit", "wrong stack cleanup") plus the direct-load
variants ("incoming eax", "low word only", "reversed bytes", "zero result") are caught at the
default count and at `--count 1`.

```
cd d2decomped/tools/emu && .venv/bin/python mcp_result_get.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python mcp_result_get.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```