# The /framerate overlay toggle (`FUN_00477c00`) — game.exe 1.14d

`FUN_00477c00` (`0x477c00..0x477c5f`, 96 bytes, no arguments) is the
`/framerate` chat command; chat-commands.md documents it as "flips
0x7bb3a4 and clears 0x7bb3ac" from reading `chat_parse_line`. This note
records the full trace, including the tail into `clear_88cb0c`, and its
oracle.

## The call sites

Two xrefs (`XrefsTo 00477c00`, measured 2026-12-26): `FUN_0047c420`
(`chat_parse_line`, chat-commands.md) at `0x47c498`, the `/framerate`
branch, and `FUN_00477c60` (`/fps`) at `0x477c72` — which calls it only
when the fps flag `0x7bb3ac` is set or the overlay is off, then sets
`0x7bb3ac = 1` (chat-commands.md, read not run there).

## The function

```
00477c00  XOR EAX,EAX
00477c02  PUSH ESI
00477c03  XOR ESI,ESI
00477c05  CMP dword ptr [0x007bb3a4],ESI ; the overlay flag against 0
00477c0b  MOV dword ptr [0x007bb3ac],ESI ; the fps flag <- 0
00477c11  SETZ AL                        ; AL = (old == 0)
00477c14  CMP EAX,ESI
00477c16  MOV [0x007bb3a4],EAX           ; the overlay flag <- (old == 0)
00477c1b  JZ 0x00477c5e                  ; turned off: POP ESI, RET
00477c1d  CALL 0x004f5290                ; renderer_stats (video-drivers.md +0x4c)
00477c22  CMP EAX,ESI
00477c24  JZ 0x00477c58                  ; null record: skip the zeroing
00477c26..00477c55  sixteen dwords of the record get 0:
          +4, +8, +0x10, +0x14, +0x24, +0x28, +0x2c, +0x30, +0x34, +0x38,
          +0x48, +0x4c, +0x50, +0x60, +0x64, +0x68
00477c58  POP ESI
00477c59  JMP 0x005fe060                 ; tail into clear_88cb0c
00477c5e  POP ESI
00477c5f  RET
```

The overlay flag `0x7bb3a4` toggles: the new value is `old == 0`, so any
nonzero old value — not only 1 — turns it off, and the function returns at
once without touching the record or running the tail. When it turns on,
`renderer_stats` (`FUN_004f5290`: the Glide / Direct3D stats record at
`0x7c90c8`, software renderers answer 0) has its sixteen counter dwords
zeroed when non-null; `+0x4c` is the slot video-drivers.md documents.
The tail into `clear_88cb0c` (`FUN_005fe060`: `0x88cb10` and `0x88cb0c`
both get 0, then `RET`) runs on both the zeroed and the null-record path.
ESI is saved and restored; the function takes no arguments.

## Oracle

`tools/emu/framerate_overlay_toggle.py` runs `FUN_00477c00` and the tail's
`clear_88cb0c` as game.exe wrote them; only `renderer_stats` is hooked,
answering a scripted record pointer or null. Every case pre-plants the two
flags and both cleared globals with sentinels and fills a patterned record
block, then compares the ordered call log, the four globals, every byte of
the block, the preserved registers (ESI carries a sentinel through the
PUSH / POP) and the stack pointer. Fixed cases cover the full on path, the
off path (early return), an on path with a null stats record (the tail
still runs) and a nonzero-but-one old overlay flag; random cases re-roll
them. `--mutation-check` plants six defects in the model
(`the_fps_flag_is_not_cleared`, `the_overlay_toggle_latches_on`,
`the_stats_call_is_skipped_when_on`, `an_offset_is_missing_from_the_clear_list`,
`the_null_record_skips_the_clear`,
`the_clear_runs_also_when_the_overlay_goes_off`). Verified 2026-12-26: 300
cases at the default count, and `--mutation-check` at the default count and
at `--count 1` on seeds 777 and 4242, every mutant caught by a fixed case.
No MPQs are read.