# The `/fps` overlay toggle — game.exe 1.14d

`FUN_00477c60` (`0x477c60..0x477c81`, 34 bytes, no arguments, plain `RET`) is the
chat parser's `/fps` handler: `FUN_0047c420` calls it at `0x47c46a` after a
whole-line `_stricmp` against `/fps` (chat-commands.md). Two dwords hold the
overlay state: `0x7bb3a4` (the frame-rate overlay is on when non-zero) and
`0x7bb3ac` (one selects the `/fps` flavour of the overlay).

## The gate

```
00477c60  CMP dword ptr [0x007bb3ac], 0x0
00477c67  JNZ 0x00477c72          ; /fps already set: call FUN_00477c00
00477c69  CMP dword ptr [0x007bb3a4], 0x0
00477c70  JNZ 0x00477c77          ; overlay on, /fps clear: call nothing
00477c72  CALL 0x00477c00
00477c77  MOV dword ptr [0x007bb3ac], 0x1
00477c81  RET
```

`FUN_00477c00` runs when `0x7bb3ac` is non-zero or `0x7bb3a4` is zero. The
only case that calls nothing is the overlay already on with `0x7bb3ac`
clear. `0x7bb3ac` is set to one at the end, whatever ran before.

## `FUN_00477c00` — the `/framerate` handler

`0x477c00..0x477c60`, no arguments, plain `RET` on the way off. It clears
`0x7bb3ac`, then flips `0x7bb3a4`: zero becomes one, any non-zero value
becomes zero (`SETZ AL` on the old value). When the overlay went off it
returns at once. When the overlay went on it calls `FUN_004f5290`
(`0x4f5290..0x4f529b`: `JMP dword ptr [0x7c8cc0 + 0x4c]`, a driver-table
entry that returns the debug stats record, 3D only — video-drivers.md
`+0x4c`). A non-zero answer has the sixteen dwords at offsets `+0x4, +0x8,
+0x10, +0x14, +0x24, +0x28, +0x2c, +0x30, +0x34, +0x38, +0x48, +0x4c, +0x50,
+0x60, +0x64, +0x68` zeroed, and the function tail-jumps `FUN_005fe060`
(`0x5fe060..0x5fe06d`), which zeroes `0x88cb10` and `0x88cb0c`.

## Oracle

`tools/emu/fps_overlay.py` runs both functions as game.exe wrote them and
hooks only `FUN_004f5290` at its entry (logged, answered from the case:
zero, or a fresh record prefilled with `0xa5` bytes). `0x88cb10` and
`0x88cb0c` start as non-zero sentinels, so the model can tell whether the
tail jump happened. After each case the call log, both overlay dwords, the
record's bytes and both clear dwords are compared against a model. Fixed
cases cover the four gate combinations, non-zero magnitudes for both
dwords and a null record; `--mutation-check` plants ten defects in the
model (`call_skipped`, `call_always`, `call_on_ac_only`, `toggle_stays`,
`toggle_always_on`, `ac_not_forced`, `stats_on_off`, `record_not_zeroed`,
`record_zeroed_all`, `fe060_skipped`). Verified 2026-12-25: 200 cases at
the default count, and `--mutation-check` at the default count and at
`--count 1` on seeds 777 and 4242, each of the ten mutants caught. No MPQs are read.

`chat_parse.py` only hooked both toggles; this oracle runs them.
