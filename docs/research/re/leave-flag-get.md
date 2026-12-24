# SOURCE: leave flag get — game.exe 1.14d

`FUN_0044da30`, the getter over `DAT_007a0620`, the leave flag net-join.md names. Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x44da30 0x44da40 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_0044da30` | `leave_flag_get` | six bytes, `a1 20 06 7a 00 c3`: `MOV EAX,[0x007a0620]` / bare RET — hands back the dword at `DAT_007a0620`, the leave flag (net-join.md:1195, quests-act4.md). FUN_0044dd60 sets it to 1 inside the leave sequence that also writes 0x7a0674 through set_left_game and calls set_quit_program (net-join.md; leave_game_inline.py proved that sequence on 2026-12-16). XrefsTo (2026-12-22): 27 call sites, each a `TEST`/gate read — belt_box_click_handled and d2d_belt_popup_on_strip among them, plus the controls key wrappers documented in belt-box-click-handled.md, controls-delete-key-clear-binding.md, controls-enter-key-open-binding.md, controls-esc-key-cancel-edit.md and controls-leave-path-message.md | no counterpart for the getter; d2d reads its own session state instead |

## Reading

Disasm 0x44da30..0x44da40 (2026-12-22): `MOV EAX,[0x007a0620]` then a bare `RET`; the raw
bytes are `a1 20 06 7a 00 c3`. The writer sits in FUN_0044dd60 (`mov [0x7a0620], 1`, plain
RET, one caller FUN_00482ef0 at 0x4832ca — net-join.md). Readers gate on the answer: for
example belt-box-click-handled.md records `CALL FUN_0044da30 / TEST EAX,EAX / JNE`, and the
five controls documents each show the same gate in their key handlers.

## Oracle

`tools/emu/leave_flag_get.py` runs the six bytes through `_leaf_rig` — a direct-load dword
getter, so the rig exercises the byte-order variants; the zero-edge carry keeps a single-case
run honest. The harness mutations ("flip result bit", "wrong stack cleanup") plus the direct-load
variants ("incoming eax", "low word only", "reversed bytes", "zero result") are caught at the
default count and at `--count 1`.

```
cd d2decomped/tools/emu && .venv/bin/python leave_flag_get.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python leave_flag_get.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```