# The level's SoundEnviron index — game.exe 1.14d

`FUN_004817a0` (`0x4817a0..0x4817cd`, 46 bytes, no arguments, plain `RET`)
walks a chain of lookups and returns the byte at the end of it. The
callers — `FUN_004b9890` (`0x4b98ab`), `FUN_004ba020` (`0x4ba2ce`),
`FUN_004dcaa0` (`0x4dcacd`), `FUN_004e42e0` (`0x4e432a`) and
`FUN_004cadb0` (`0x4cadbb`) — pass the answer to `FUN_00481920` (fastcall
ECX index), which returns `DAT_007bc9a8 + index * 0x58` when the table is
non-zero and `0 <= index < DAT_007bc9ac`, else 0; the row's `+0x1c` is
Material 1 (unit-sounds.md, sound.md).

```
004817a0  CALL 0x00463dd0                ; the client player: DAT_007a6a70
004817a5  TEST EAX,EAX
004817a7  JZ 0x004817bd                  ; no player: return 0
004817a9  PUSH EAX
004817aa  CALL 0x00620bb0                ; the player's room
004817af  TEST EAX,EAX
004817b1  JZ 0x004817bd                  ; no room: return 0
004817b3  PUSH EAX
004817b4  CALL 0x0061a1b0                ; the room's level id
004817b9  TEST EAX,EAX
004817bb  JNZ 0x004817c0                  ; no level id: return 0
004817bd  XOR EAX,EAX
004817bf  RET
004817c0  PUSH EAX
004817c1  CALL 0x0061db70                ; the level record
004817c6  MOVZX EAX,byte ptr [EAX + 0x21c]
004817cd  RET
```

Each lookup's answer is the next lookup's stack argument, and a zero
answer stops the walk at once. There is no check on `FUN_0061db70`'s
answer, so a zero record faults at `0x4817c6` on the byte at
`0x21c`.

## Oracle

`tools/emu/sound_env_index.py` runs `FUN_004817a0` and `FUN_00463dd0` as
game.exe wrote them (the client player is set through `DAT_007a6a70`).
The three later lookups are hooked at their entry and answered from the
case, with the stack argument recorded, so the model pins the chain.
Fixed cases cover a zero at each stage of the chain and return bytes 0,
1, 6 and 0xff; a zero level record expects the fault at `0x4817c6`.
`--mutation-check` plants six defects in the model (`stop_at_zero_dropped`,
`level_byte_wrong_offset`, `byte_as_word`, `room_lookup_skipped`,
`chain_arg_wrong`, `zero_return_nonzero`). Verified 2026-12-25: 200 cases
at the default count, and `--mutation-check` at the default count and at
`--count 1` on seeds 777 and 4242, each mutant caught. No MPQs are read.

`floor_material.py` hooked `FUN_004817a0` (returning 1 always) and
`FUN_00481920`; this oracle runs the former.
