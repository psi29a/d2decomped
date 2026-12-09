# Stores a pair of panel globals and fires a sound `FUN_004897e0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x4897e0..0x489838` with `objdump -d`, 2026-12-09.

```text
004897e0 MOV EAX,[0x7bcd34] / PUSH ESI / PUSH EDI   ; eax = the first global, edi = ECX, esi = EDX
004897eb MOV ECX,[0x7bce14]                        ; ecx = the second global
004897f3 JNE  (both tests below are inside the "old pair set" branch)
00489805 TEST EDI,EDI / JNE  id=1                  ; first argument non-zero: fire with id 1
00489809 TEST ESI,ESI / JNE  id=1 or skip
00489818 MOV ECX,3                                 ; one side of the old pair empty: id 3
0048981d PUSH 0 x3 / XOR EDX,EDX / CALL FUN_004b9a00
0048982a MOV [0x7bcd34],EDI / MOV [0x7bce14],ESI   ; the stores both routes end at
```

Eighty-nine bytes, a fastcall over ECX and EDX with no stack argument. Two dwords are involved: `DAT_007bcd34`
holds the first new value and `DAT_007bce14` the second, and both stores run whatever route the body takes —
the branch under test only decides whether the sound goes out.

The condition, taken from the four jump targets, is: fire unless neither global was set while neither argument
arrives, or unless both globals were set while both arguments do. The id passed in ECX is 3 exactly when one side
of the old pair was empty and both arguments arrived; it is 1 otherwise. EDX is zeroed at `0x489823` whatever it
arrived with, so the second argument reaches the globals while the sound gets a zero.

```sh
cd tools/emu
.venv/bin/python panel_pair_store.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004897e0` | `panel_pair_store` | Fastcall over ECX and EDX: writes the first argument to `DAT_007bcd34` and the second to `DAT_007bce14` whatever the route, and calls `FUN_004b9a00(id, 0, 0, 0, 0)` with id 3 when one side of the old pair was empty and both arguments arrived, id 1 otherwise, skipping the call only when neither global was set and nothing arrives or the pair was already set both ways. XrefsTo: no direct call site and no absolute pointer in the image (measured 2026-12-09) | no counterpart found in the tree |

## What belongs to it

`FUN_004b9a00` is the sound-start routine ui-module-frontier.md describes through `sound_slot_alloc` and
`sound_start_volume`, a thiscall whose id lands in ECX followed by EDX and three stack dwords; its own body
returns with `ret 0xc`. The two globals have neighbours here: `FUN_00489360` clears `DAT_007bcd34`,
`DAT_007bce14` and `DAT_007bce30`, fires the same routine with id 3 when either of them was set, then sets
`DAT_007bcbf0` to 0xb or 0xa and loads the `PANEL\trade` art — components/game/gamedata/gamedata.hpp:311 ties
that address range to the trade window's layout. A loop inside `FUN_0048b540` steps by 0x14 against
`DAT_007bce14`, so at least one of them bounds a walk over an array.

No document in docs/research/re/ assigns the pair a meaning yet, so this entry records the writes, the sound and
its id rule and stops there.

## Oracle

`tools/emu/panel_pair_store.py` replaces `FUN_004b9a00` with a stand-in that records ECX, EDX and the three stack
dwords, then reads both globals back. Fixed cases walk four states of the pair against four pairs of new values;
five mutants are checked — the sound call dropped, the id fixed at 3, the second global store dropped, the incoming
EDX forwarded to the sound instead of a zero, and the pair stored the wrong way round. Each mutant sits on a
combination where real and mutant differ, so each is caught at `--count 1` as well as on the default run.