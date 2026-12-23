# Installing the handler tables: FUN_0044dd20

`FUN_0044dd20` (name `handler_tables_install`) takes no arguments and returns
nothing. It registers three fixed message-handler tables on the main window.
net-join.md's family table lists the shape ("as `FUN_0044dce0` with
`FUN_00451db0` for the call"); this document names it, gives the disassembly
and the oracle.

## Disassembly (0x44dd20..0x44dd59, measured 2026-12-16)

```asm
0044dd20  PUSH 0x1
0044dd22  CALL FUN_004f59a0        ; the window-handle getter: bare ret, reads DAT_0x7c8cbc
0044dd27  MOV EDX,0x70f2c4         ; the handler table
0044dd2c  MOV ECX,EAX
0044dd2e  CALL FUN_00451db0        ; ret 4: installs the rows below the table
0044dd33  PUSH 0x2
0044dd35  CALL FUN_004f59a0
0044dd3a  MOV EDX,0x70f348
0044dd3f  MOV ECX,EAX
0044dd41  CALL FUN_00451db0
0044dd46  PUSH 0x2
0044dd48  CALL FUN_004f59a0
0044dd4d  MOV EDX,0x70f360
0044dd52  MOV ECX,EAX
0044dd54  CALL FUN_00451db0
0044dd59  RET
```

## The pushed word does double duty

`FUN_004f59a0` (window_handle_get, net-join.md "D2Win shutdown") is a bare
`ret` over `mov eax,[0x7c8cbc]`: it ignores the pushed word, which stays on
the stack. `FUN_00451db0` then reads that word as its first stack argument
(`mov edi,[ebp+8]` at 0x451dda): the count of 12-byte handler rows it takes
from the table at EDX, registering each through `FUN_00451c70` with the
handle in ECX. Its `ret 4` pops the word, so the three pushes and the three
`ret 4`s balance and the function ends on a bare `ret`. A null handle takes
the fatal path (line 0x153). The counts and tables: (1, 0x70f2c4),
(2, 0x70f348), (2, 0x70f360) — the sibling `FUN_0044dce0` runs the same
three pairs through `FUN_00451e10`.

## Callers

`FUN_004a5200` (the screen setup that builds the screen's objects before
`controls_init`, controls-mouse-handled.md) and `FUN_004a5de0` (net-join.md).
Measured 2026-12-16.

## Oracle

`tools/emu/handler_tables_install.py` runs the entry under unicorn with both
callees hooked: the getter (nstack 0, like the real bare `ret`) records the
pushed index and answers a fake HWND; the installer (nstack 1, like the real
`ret 4`) records ECX, EDX and its count. Each case compares the trace against
the model — get/install per pair in order — plus the kept EBX/ESI/EDI
sentinels, EIP and the stack pointer. The entry has one input state, so the
fixed cases repeat the same call. The mutation check plants seven model
faults (`pair_order_swapped`, `first_pair_missing`, `last_pair_missing`,
`index_not_passed`, `handle_not_passed`, `table_off_by_one`,
`getter_skipped`); each is caught at the default count and at `--count 1`
(measured 2026-12-16).

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00451f10`, `FUN_00451f20`, `FUN_00453640`, `FUN_00468170`, `FUN_00469230`, `FUN_00469270`, `FUN_004692b0`, `FUN_004692f0`, `FUN_00469330`, `FUN_00469370`, `FUN_004693b0`, `FUN_0046aa20` | registers / unregisters {kind,key,handler} rows on the window through Storm SMsg (0x420bf0..0x420c50) | has no Win32 window controls: SDL events go to each panel's own input function (session/update.cpp) |
