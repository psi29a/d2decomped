# FUN_0045d900 — `life_mana_position_unpack`

Traced 2026-12-18 with tools/emu/life_mana_position_unpack.py. 166 bytes,
`0x45d900..0x45d9a5`, a plain `RET` with no stack words: EAX carries the
packet's first bytes and ESI the destination. net-packets.md:46 lists it first
among "A pre-pass unpacks 0x18, 0x95, 0x96 (`FUN_0045d900`, `FUN_0045da90`,
`FUN_0045dbe0`)" in the client's S→C dispatcher; net-packets.md:61 groups the
same ids under "Bitstreams". Its field list is documented at net-packets.md:405
("Life, mana, stamina and the own player's position"): 8 id, 15 life, 15 mana,
15 stamina, 7 hpregen (stat 74), 7 manarecovery (stat 26), 16 x, 16 y, 8 dx,
8 dy — with the server builder `FUN_0053c230` (ported; GAME/SCmd.cpp).
s2c_names.hpp:21 names the id "life, mana, position".

Two callers reach it, both in the client packet path. The dispatcher
`FUN_0045f7b0`, called by `net_drain` (names.tsv 0044c6e0), switches on the
packet id less 0xd through a byte map at `0x45f958` into a jump table at
`0x45f944`; id 0x18 lands on the entry at `0x45f8a7`, which runs this unpacker
into a stack buffer and falls through to the shared tail that calls the id's
table handler. That handler is `FUN_0045d9b0` — the table at `0x7114d0` holds
handler `0x45d9b0`, size 15, for id 0x18 at entry `0x7115f0` — and it unpacks
the packet again into its own frame before applying it to the local player's
unit (below).

## Disassembly (0x45d900..0x45d9a5)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 0045d900..03 | `PUSH EBP` / `MOV EBP,ESP` / `SUB ESP,0x14` | frame plus 20 bytes of scratch: a BitReader state whose fields bitreader_init fills |
| 0045d906..0d | `PUSH 0xf` / `PUSH EAX` / `LEA ECX,[EBP-0x14]` / `PUSH ECX` / `CALL 0x410e40` | bitreader_init(state, source bytes in EAX, 15): the state spans a 120-bit stream (bit-buffer.md "The state") |
| 0045d912..1d | `PUSH 0x8` / `LEA EDX,[EBP-0x14]` / `PUSH EDX` / `CALL 0x411020` / `MOV byte ptr [ESI],AL` | the id: 8 bits through the bits_read thunk, stored as the destination's first byte |
| 0045d91f..30 | `PUSH 0xf` … `CALL 0x411020` (life), next setup, then `MOV word ptr [ESI+0x1],AX` | life: 15 bits at +1 as a little-endian word. Each group that follows reads one field and stores the previous call's result once its setup pushes have run — the pushes spare the return-value register, so the store still holds that call's answer |
| 0045d934..3f | mana: `CALL 0x411020` with 0xf, then `MOV word ptr [ESI+0x3],AX` | 15 bits at +3 |
| 0045d943..48 | stamina: `CALL 0x411020` with 0xf, then `MOV word ptr [ESI+0x5],AX` | 15 bits at +5 |
| 0045d94c..6b | two groups of `PUSH 0x7` reads (hpregen, manarecovery), storing `MOV byte ptr [ESI+0x7],AL` and `MOV byte ptr [ESI+0x8],AL` | the two 7-bit regen fields at +7 and +8 |
| 0045d96e..73 | x: `CALL 0x411020` with 0x10, then `MOV word ptr [ESI+0x9],AX` | 16 bits at +9 as a word |
| 0045d977..88 | y: `PUSH 0x10` … `CALL 0x411020`, then `MOV word ptr [ESI+0xb],AX` | 16 bits at +0xb |
| 0045d98c..9f | dx and dy: two `PUSH 0x8` reads storing `MOV byte ptr [ESI+0xd],AL` then `MOV byte ptr [ESI+0xe],AL` | the two signed 8-bit corrections at +0xd and +0xe |
| 0045d9a2..a5 | `MOV ESP,EBP` / `POP EBP` / `RET` | plain RET; EAX keeps the last field's value and both callers ignore it |

## Reading

The ten reads take 115 bits of the 120-bit stream, so this packet leaves the
reader's past-the-end clamp (bit-buffer.md "Reading" step 1) unexercised: the
five trailing bits go unused and no overflow flag can set. Each field lands raw at
its offset — u8 id, u16 LE life/mana/stamina, u8 hpregen/manarecovery, u16 LE
x/y, u8 dx/dy — with no scaling of its own.

The consumer `FUN_0045d9b0` shows what the fields mean: after looking up the
client player's unit (`FUN_00463de0`) it hands stats 6 (life), 8 (mana) and
10 (stamina) the words at +1/+3/+5 shifted left by 8, exactly as
net-packets.md:409 states ("Life / mana / stamina go into stats 6 / 8 / 10 as
value << 8"), gives stat 0x4a the hpregen byte and stat 0x1a the manarecovery
byte, then sign-extends dx/dy for the position correction, and revives a dead
player (`FUN_00480e70` mode 5 when unit +0x10 is 0x11 — net-packets.md:411).
Neither consumer reads the id byte at +0 back; it stays part of the 15-byte
layout the server builds with `FUN_0053c230` from GAME/SCmd.cpp, and ids 0x95
and 0x96 run through their own unpackers of the same shape minus fields
(net-packets.md:405-407).

## Oracle

No hooks: the model replays bit-buffer.md's reader (the past-the-end clamp,
chunks of at most one byte taken LSB-first and accumulated by the bits read so
far — below 32 bits here, where the shift fold does not engage) plus the store map
above, then runs the real function over poison-surrounded source and
destination regions and compares each tracked word. Three fixed cases (a zero-byte
source, a 0xFF-byte source, one with ten distinct field values) carry a module
self-check that each planted defect diverges on them; random cases re-roll
whole-byte sources, edge-heavy draws and packed random fields. Eight defects —
`x_y_swap`, `life_mana_swap`, `hp_mp_regen_swap`, `words_big_endian`,
`dst_offset_by_one`, `id_width_sixteen`, `stamina_width_fourteen` and
`reader_reset_per_field` — are caught at the default count and at `--count 1`
(2026-12-18).

```
cd tools/emu && .venv/bin/python life_mana_position_unpack.py --exe /path/to/game.exe --mutation-check
```