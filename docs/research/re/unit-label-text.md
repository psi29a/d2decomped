# Unit label text `FUN_00464a60`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x464a60..0x464c30` with Ghidra headless (Disasm, 2026-12-21);
the gaps table puts the unit in `UNIT/CUnit.cpp`. `XrefsTo 0x464a60` the same day
found 11 call sites in 9 functions: `unit_label_set` (`FUN_00452be0`) and
`portrait_name_draw` (`FUN_00493b00`) both named in names.tsv, plus `FUN_004527d0`,
`FUN_00454ad0` (twice), `FUN_00454f30` (twice), `FUN_0045a860`, `FUN_0048a7d0`,
`FUN_004b4830` and `FUN_004b4db0`. automap.md:241..246 uses this function for the
interacting NPC's name on the map; cursor-units.md's `unit_label_set` entry and
the portrait path show the same text feeding the hover label and the merc
portrait. This oracle pins the behaviour of the function itself; each helper it
calls is a verified one (names.tsv): `FUN_00463810` type_one_read_44,
`FUN_00526800` wide_length, `FUN_00451f80` monstats_row, `FUN_00524a30` the text
resolver, `FUN_00620bb0` unit_room, `FUN_00464a10` unit_find_tile_link,
`FUN_00619790` near_rooms, `FUN_00464a30` room_warp_name, `FUN_00621b00`
object_txt_167_bit0 and `FUN_006335f0` the Items row lookup.

```sh
cd tools/emu
.venv/bin/python unit_label_text.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00464a60` | `unit_label_text` | Fastcall ECX a client unit, plain RET: null reports line 0x99d and exits −1; kinds {0,3,5} and anything above 5 return 0; kind 1 keeps `FUN_00463810`'s answer when wide_length of it is nonzero else the MonStats row ([unit+4]) name at +6 through `FUN_00524a30`; kind 2 resolves a room warp name (flag +0x1b8 with mode 2, tile-link probes over the room and its near rooms), else flag byte +0x13a selects the fixed mode text {0: 0xc99, 4/5: 0xc9c, 6: 0xc9d}, default 0xc9b, else the Objects.txt text id 0x2a39 + byte B+4 through `FUN_00621b00`, else string 0xcbe when flag +0x171 and bit 0x80 of B+4 are set, otherwise the record's own name pointer (record +0x40); kind 4 resolves the Items row word +0xf4 | cited by automap.md and cursor-units.md for its uses; this oracle pins the behaviour itself |

## The disassembly

```text
00464a60 PUSH EBP / MOV EBP,ESP / SUB ESP,8 / PUSH ESI / MOV ESI,ECX
00464a6b PUSH EDI / TEST ESI,ESI
00464a6e null: PUSH 0x99d / CALL 408090 / PUSH EAX / PUSH 6cc837 / CALL 408a60 /
         ADD ESP,0xc / PUSH -1 / CALL 681e09                    ; the error path
00464a8d MOV EAX,[ESI] / CMP EAX,5 / JA default
00464a98 JMP [EAX*4 + 464c20]                                   ; {0:default, 1:4bcc, 2:4a9f,
                                                                 ;  3:default, 4:4c05, 5:default}
00464bcc kind 1: CALL 463810 / EDI=answer / CALL 526800(wide_length)
         nonzero: return the answer; else ECX=[ESI+4] / CALL 451f80 (monstats_row) /
         MOV CX,[EAX+6] / CALL 524a30                            ; ECX keeps its high half
00464c05 kind 4: ESI=[ESI+4] / PUSH ESI / CALL 6335f0 (Items row) /
         MOV CX,[EAX+0xf4] / CALL 524a30                         ; ECX keeps its high half
00464bfd default: XOR EAX,EAX / RET                              ; no text
00464a9f kind 2: EAX=[ESI+0x14] (data B) / ECX=[B] (record Q) /
         CMP byte[Q+0x1b8],0 / JZ tail; CMP [ESI+0x10],2 / JNZ tail
00464ab4 PUSH ESI / CALL 620bb0 (unit_room; ECX holds [B] at the call) / EBX=room
00464abc MOV EAX,[EBX+0x74] / CALL 464a10 (tile link)
         hit: EDX=link / CALL 464a30(room, link) / return
00464ad8 miss: LEA/PUSH &[ebp-4], LEA/PUSH &[ebp-8], PUSH room / CALL 619790 (near_rooms)
         loop i<count over [ebp-8]: skip entries equal to the room; else
         EAX=[entry+0x74] / CALL 464a10; hit: CALL 464a30(entry, link) / return
00464b0d tail: ECX=B / EDX=[B]=Q / CMP byte[Q+0x13a],0 / JZ txt167
         mode word [ESI+0x10]: 4,5 -> CALL 524a30(0xc9c); 0 -> 0xc99; 6 -> 0xc9d;
         else 0xc9b                                              ; fixed texts
00464b7a txt167: PUSH ESI / CALL 621b00 (Objects.txt +0x167 bit 0)
         nonzero: MOVZX CX,byte[B+4] / ADD CX,0x2a39 / CALL 524a30 ; ECX keeps its high half
00464b9d final: Q=[B]; byte[Q+0x171]==0 -> return Q+0x40; else bit 0x80 of [B+4]
         -> CALL 524a30(0xcbe); else return Q+0x40
```

## What it does

The argument is a client unit. A null one reports the internal error at line
`0x99d` through the assert trio (`FUN_00408090`, `FUN_00408a60` over the empty
string at `0x6cc837`, then `FUN_00681e09` with −1) and the run ends there. The
unit's first word switches over six entries; kinds 0, 3 and 5 and anything above
5 take the default arm, which returns no text.

Kind 1 calls `FUN_00463810` (type one reads its link's +44 when the link exists)
and keeps that answer when wide_length of it is nonzero — that is when the value
points at a non-empty wide string. Otherwise it looks the MonStats row named by
`[unit+4]` up with `FUN_00451f80` and resolves the row's word at +6; the `MOV CX`
leaves ECX's high half from the id, so the resolver receives the id with those
bits kept, which the oracle records too.

Kind 2 first reads the data block B at `[unit+0x14]` and the record Q it points
to. When Q's flag byte at +0x1b8 is set and the mode word equals 2, the warp
path runs: `FUN_00620bb0` answers the unit's room (the unit goes on the stack;
at the call ECX still holds [B]), the room's +0x74 feeds a tile-link probe
(`FUN_00464a10`, which finds the first type-5 unit of the +0xe8 chain), and a hit
resolves through `FUN_00464a30` (room_warp_name) — ECX the room, EDX the link.
On a miss the near rooms come from `FUN_00619790` (three stack words; it writes
the list pointer and count back through them), each entry equal to the unit's own
room is skipped without probing, and the first hit resolves the same way against
that entry. Exhausted or flag-less, the tail runs: with Q's +0x13a set, a fixed
text goes out by mode word — 0 gives `0xc99`, 4 or 5 give `0xc9c`, 6 gives
`0xc9d`, anything else `0xc9b`. With it clear, `FUN_00621b00` (Objects.txt +0x167
bit 0) gates a text id of `0x2a39` plus the byte at B+4 through the resolver.
Past that, a record whose +0x171 is clear answers its own name pointer at Q+0x40;
with it set, bit 0x80 of B+4 routes to string `0xcbe` and without that bit the
name pointer returns anyway.

Kind 4 pushes `[unit+4]`, resolves the Items row through `FUN_006335f0` and
takes the row's word at +0xf4 as a text id; ECX's high half again survives from
the unit pointer into the resolver. The function is used for the label texts the
cursor, portrait and automap draw — hover names, the merc portrait's caption and
the interacting NPC's map name among them.

## The oracle

`tools/emu/unit_label_text.py` runs the real code with each helper hooked, so
the event order pins which probe ran when and with which registers: each call
records its name plus ECX/EDX (or the stack argument), and the scripted answers
come out of per-case queues. Twenty-one fixed cases cover the error path, the
default kinds 0, 5 and 7, both kind-1 branches including the high-half id quirk, the
record-name tail with both flag combinations of +0x171 against bits 0x80 and
0x40, the Objects.txt text id, the tail switch's five fixed-text cases (modes 0, 3,
4, 5, 6), the warp path's first
hit, a near-scan miss that falls to the tail, a self-room skip followed by a far
hit, the flag without mode 2, and the Items row id. Randomised cases use kinds 1, 2 and 4, then mix the
flags, modes, bytes and answer queues. Fourteen planted model bugs — an inverted
wide test, the wrong MonStats id source, the warp gate ignoring the mode word,
the self entry probed instead of skipped, a dropped last scan entry, swapped
warp-name registers, an inverted +0x13a test, mode 0 mapped to `0xc9b`, the
Objects.txt answer ignored, its base off by one, bit 0x40 tested instead of
0x80, an inverted +0x171 test, a shifted final name pointer and the Items row
read at +0xf0 — are each caught at the default count and at `--count 1`.