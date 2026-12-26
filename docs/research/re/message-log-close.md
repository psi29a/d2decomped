# UI: the message log's window close (`FUN_004a01a0`) — game.exe 1.14d

`FUN_004a01a0` (`0x4a01a0..0x4a01d5`, 54 bytes, no arguments, plain `RET`) is
the close for the message log, called once from `FUN_00455ae0` at `0x455df7`
(UI dispatch case 0x18). The two slots it tears down are the ones
`message_log_open` (`FUN_004a0050`, message-log-open.md) sets:
`0x7bf1b0` is the log's window handle and `0x7bf1b4` is the log's control
object.

```
004a01a0  MOV ECX, dword ptr [0x007bf1b0]
004a01a6  TEST ECX, ECX
004a01a8  JZ 0x004a01b9
004a01aa  CALL 0x004b8020                ; fastcall ECX the window handle
004a01af  MOV dword ptr [0x007bf1b0], 0x0
004a01b9  MOV ECX, dword ptr [0x007bf1b4]
004a01bf  TEST ECX, ECX
004a01c1  JZ 0x004a01d5
004a01c3  MOV EAX, dword ptr [ECX]       ; the object's vtable
004a01c5  MOV EDX, dword ptr [EAX]       ; vtable slot 0
004a01c7  PUSH 0x1
004a01c9  CALL EDX                       ; ECX the object, one stack argument 1
004a01cb  MOV dword ptr [0x007bf1b4], 0x0
004a01d5  RET
```

When the window handle `0x7bf1b0` is non-zero it is closed through
`FUN_004b8020` and the slot cleared; when the control `0x7bf1b4` is
non-zero its vtable slot 0 is called with argument 1 and the slot cleared.
The two guards are independent, and the window is closed first.

## Oracle

`tools/emu/message_log_close.py` runs the function as game.exe wrote it and
hooks only its two callees: `FUN_004b8020` (nstack 0) and the vtable slot-0
target, standing in at `FUN_004a0050` (nstack 1; a real function start that
this oracle never runs for real). Fixed cases cover both slots empty,
window only, control only, both set, and the handle 0xffffffff; afterwards
the call log and the two globals are compared against a model.
`--mutation-check` plants six defects in the model (`window_gate_dropped`,
`window_not_cleared`, `destroy_gate_dropped`, `destroy_not_cleared`,
`destroy_arg_wrong`, `order_swapped`). Verified 2026-12-25: 200 cases at
the default count, and `--mutation-check` at the default count and at
`--count 1` on seeds 777 and 4242, each mutant caught. No MPQs are read.

`ui_state.py` only hooked `FUN_004a01a0` as a stand-in getter and
`ui_dispatch.py` only listed it in the dispatch table; this oracle runs it
for real.
