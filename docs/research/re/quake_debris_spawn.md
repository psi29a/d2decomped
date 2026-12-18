# FUN_004ce850 — `quake_debris_spawn`

One Andariel quake tick's debris missile. collision.md:2468 groups it with `FUN_004ce530` and
`FUN_004cecc0` as the quake-debris spawn helpers and collision.md:2498 describes its shape;
`XrefsTo 0x4ce850` on 2026-12-18 lists the one call site that doc names, `004d53a0 -> 004ce850
[UNCONDITIONAL_CALL]` inside `FUN_004d5310` (`andycontrol0`).

## Shape

Read from `0x4ce850..0x4ce9f6`, 422 bytes, 2026-12-18.

```text
fastcall + three stack words, ret 0xc — ECX the unit, EDX the missile,
                                        [ebp+0x8] row, [ebp+0xc] age, [ebp+0x10] frame
004ce857  row < 0 -> return                                       ; TEST ESI,ESI / JL
004ce868  table = [0x744304]; row >= [table+0xb6c] -> return
004ce879  record = [table+0xb64] + row*0x1a4; zero -> return
004ce88b  sign16 word[record+0x1e] > 0 -> FUN_004ce650(unit, missile, that word, frame)
004ce8a2  sign16 word[record+0x34] > 0 and age == 0x13b
                                         -> FUN_004b9a00(unit, 0, 0, 0, that word)
004ce8c7  age odd -> return                                        ; AND 0x80000001 + sign fixup
004ce8dc  frame < 3 and (age & 0xf) != 0 -> return                 ; AND 0x8000000f + sign fixup
004ce8f4  magnitude = 1 / 2 / 3 / 4 for frame under 3 / 6 / 9 / else
004ce91b  jitter 0; magnitude > 1 -> two draws, each less magnitude >> 1
004ce94f  block = memset(0x5c bytes)
004ce96d  block[0xb] = FUN_0064a280(missile); block[0xc] = FUN_0064a210(missile)
004ce981  x, y from the pointer at missile+0x2c, plus the jitter
004ce9e8  FUN_004cd540(block) with ECX the block; the result is discarded
```

The two age gates are the compiler's AND-then-sign-fixup pair: the mask keeps the sign bit and the
`DEC / OR / INC` that follows cancels it, so what decides is `age & 1` for the first and
`age & 0xf` for the second, negative ages included.

## The three callees

| address | convention | what this function passes |
| --- | --- | --- |
| `FUN_004b9a00` | `ret 0xc` | ECX the sign-extended `+0x34` word, EDX the unit, three zero stack words |
| `FUN_004cd540` | plain `ret` | ECX the block; it reads `[block+0x10]` as a Missiles.txt row id |
| `FUN_004ce650` | `ret 0x8` | ECX the unit, EDX the missile, the sign-extended `+0x1e` word and the frame |

`FUN_0064a280` and `FUN_0064a210` are the missile's skill and level: each takes one stack word,
answers 0 unless that pointer is non-null, its first dword is 3 and its `+0x14` sub-record is
non-null, and otherwise returns the word at `+0xa` (skill) or `+0xc` (level) sign-extended.

## The jitter

`seed_rand_below` (`FUN_0045c3e0`, `names.tsv:616`) is called twice with ECX = `missile+0x20` and
EDX the magnitude, so the draws step the missile's own seed pair. collision.md:2516 calls that
seed the global one; the disassembly passes `LEA ECX,[EDI+0x20]` at `004ce92c` and `004ce93c` with
EDI holding the EDX missile from `004ce85d`, and the oracle's seed observable moves those two
dwords, so the pair is the missile's. Each answer loses `magnitude >> 1` before it lands.

## The spawn block

`0x5c` bytes zeroed by the call at `004ce957`, then filled and handed to `FUN_004cd540`:

| word | value |
| --- | --- |
| `[0]` | 1 |
| `[1]` | the unit (ECX at entry) |
| `[4]` | the row argument |
| `[0xb]` | `FUN_0064a280(missile)`, the skill |
| `[0xc]` | `FUN_0064a210(missile)`, the level |
| `[5]` | x plus the first jitter |
| `[6]` | y plus the second jitter |

x and y read one field, the pointer at `missile+0x2c`. For missile types 2, 4 and 5 it is a data
block and the dwords at `+0xc` and `+0x10` come back directly; for the other types it is a path and
`path_get_x` / `path_get_y` (`FUN_006488c0` / `FUN_00648900`, `names.tsv:3546`) return the words at
`+2` and `+6` zero-extended. A null pointer reads 0 on the path side; the data side has no null
check.

## The caller

`FUN_004d5310` (`andycontrol0`) reaches this function once, at `004d53a0`, and collision.md:2537
records that it passes the row's `+0x22` short field as the row and the missile's age as the gate,
only while that age sits in `[0x74, 0x137)`. The frame argument is `FUN_004cc950`'s result.

## The oracle

`tools/emu/quake_debris_spawn.py` runs FUN_004ce850 against game.exe 1.14d with a Missiles.txt
table block at `0x744304` (row base and count), a row array, one unit block, one missile block and
the sub-record and `+0x2c` source block a case needs. The three callees above are hooked and
record their arguments; `seed_rand_below`, the two missile getters, the two path reads and the
zeroing run for real. The observables are the recorded calls, the spawned block, the missile's seed
after the run, ESP and EIP. 36 fixed cases carry the row gates, both record fields and their
signs, the tick gate, the two age gates including negative ages, the four magnitudes, both x/y
sources and their null forms, the skill reads and the block's fields. Run
`cd tools/emu && .venv/bin/python quake_debris_spawn.py --exe /path/to/game.exe --count 1 --mutation-check`
(2026-12-18): it reports 36 fixed cases and 30 caught mutants, each firing on a fixed case.
