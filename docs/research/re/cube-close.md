# The Horadric Cube's close — game.exe 1.14d

`FUN_0048a500` (`0x48a500..0x48a531`, 50 bytes, no arguments, plain `RET`) is
the close for UI screen 0x1a, called once from `FUN_00455ae0` at `0x455de4`
(menu.md):

```
0048a500  CMP dword ptr [0x007bcbf0], 0xe
0048a507  JNZ 0x0048a518
0048a509  MOV dword ptr [0x007bcbf0], 0x0
0048a513  CALL 0x0048a050
0048a518  MOV ECX, dword ptr [0x007bcc30]
0048a51e  TEST ECX, ECX
0048a520  JZ 0x0048a531
0048a522  CALL 0x00478a00                ; fastcall ECX the art pointer
0048a527  MOV dword ptr [0x007bcc30], 0x0
0048a531  RET
```

When the panel state `0x7bcbf0` is 0xe it is cleared and `FUN_0048a050`
runs; when the cube art `0x7bcc30` is non-zero it is freed through
`FUN_00478a00` and the slot cleared. The two guards are independent: a
state other than 0xe still frees the art.

## `FUN_0048a050` — the 0x1a close

`0x48a050..0x48a0c3`, no arguments:

- `0x7bcc10` is cleared, then `FUN_00455f20` is called with ECX 0x1a,
  EDX 1 and one stack word 0.
- When `0x7bcc54` is zero, `FUN_00478600` sends the C->S 0x4f packet
  (CL 0x4f, EDX 0x17, two stack words 0) and `0x7bcc54` becomes 1.
- When `0x7bcc50` is non-zero, `FUN_00463990` looks up the unit
  (fastcall ECX `DAT_00721e54`, EDX 2); a non-zero answer makes
  `FUN_00480930` run (fastcall ECX 2, EDX `DAT_00721e54`), and
  `0x7bcc50` is cleared either way.

## Oracle

`tools/emu/cube_close.py` runs both functions as game.exe wrote them and
hooks only their leaf callees: `FUN_00455f20` (nstack 1), `FUN_00478600`
(nstack 2), `FUN_00463990` (answered from the case), `FUN_00480930` and
`FUN_00478a00`. Fixed cases cover the state gate on and off, the art slot
full and empty, the 0x4f send armed and already sent, the unit flag set
and clear, and the unit lookup succeeding and failing; afterwards the
call log and the five globals are compared against a model.
`--mutation-check` plants eight defects in the model (`state_gate_dropped`,
`state_not_cleared`, `art_gate_dropped`, `art_not_cleared`,
`send_guard_dropped`, `send_flag_not_set`, `clear_unconditional`,
`packet_args_wrong`). Verified 2026-12-25: 200 cases at the default count,
and `--mutation-check` at the default count and at `--count 1` on seeds
777 and 4242, each mutant caught. No MPQs are read.

`ui_dispatch.py` only hooked `FUN_0048a500`; this oracle runs it and
`FUN_0048a050`.
