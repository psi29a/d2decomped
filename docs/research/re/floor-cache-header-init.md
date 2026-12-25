# Floor-cache header init `FUN_0050f320`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x50f320..0x50f4c3` with Ghidra headless (Disasm, 2026-12-21).
The debug allocator call inside carries `.\Src\glFloorCache.cpp` at `0x6dd5d0`
and line `0x29`, which is the file this belongs to. `XrefsTo 0x50f320` the same
day found two call sites, both in `FUN_00509670` — `video_texture_shares` in
names.tsv, whose row (and video-drivers.md's Glide-open entry) already name this
function as "the floor cache ... (0x8000-byte slots, half the rest, at most
3 MB)". video-drivers.md's cache-family table documents the three init siblings
(`FUN_0050e890` texture, `FUN_0050ed90` subtile, this one floor) as "the same
text", including "the 2 MB rule"; this oracle pins the floor one alone. The gate
word `DAT_0087efb8` has a single writer, `FUN_00509bc0` at `0x509d1b`, which
stores whether an initialisation answer differed from zero — not expanded here.

```sh
cd tools/emu
.venv/bin/python floor_cache_header_init.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050f320` | `floor_cache_header_init` | Cdecl-style (end and slot size on the stack, start in EDX, header in ECX), RET 8: count = (end − start) / size goes into the header, a debug allocation of one 0x14-byte node per slot builds the free list, then with `DAT_0087efb8` zero the 2 MB rule unlinks the first crossing slot and drops a crossing last one; returns start + count × size | not compared: video-drivers.md's family table records the behaviour this oracle confirms |

## The disassembly

```text
0050f320 PUSH EBP / MOV EAX,[EBP+8] (end) / SUB EAX,EDX (start) / DIV ECX(size)
0050f339 [hdr]=size / [hdr+4]=count / EDI=size*NODE(0x14) / PUSH line 0x29, flag 0
0050f33d MOV EDX,6dd5d0 (.\Src\glFloorCache.cpp) / CALL 40b380   ; the slot array
0050f356 TEST EAX,EAX / [hdr+0x1c]=buf                            ; null answer:
0050f35d PUSH 0x2a / CALL 408090 / PUSH EAX / PUSH 6cc837 / CALL 408a60 / exit(-1)
0050f379 PUSH size / PUSH 0 / PUSH buf / CALL 681ef0              ; zero the array
0050f393 loop i<count: node[i]=i, [+4]=start+i*size; [+0xc]=&node[i+1] when i<count-1;
         [+0x10]=&node[i-1] when i>0                              ; the free list chain
0050f3e1 [hdr+8..+0x10]=0 / [hdr+0x14]=buf / [hdr+0x18]=&node[count-1]
0050f3f0 CMP [87efb8],0 / JNZ end                                 ; the 2 MB gate
0050f410 scan i=1..count-2: v=node[i][+4]; if v<0x200000 and size+v>0x200000:
         node[i-1].next=&node[i+1], node[i+1].prev=&node[i-1], the two links of
         node[i] cleared, [hdr+8]+=1, then the tail test runs     ; unlink, once
0050f438 v=node[count-1][+4]; same crossing test on it: its +0x10 and the word
         at buf+20*count-0x1c (the previous node's next) cleared, [hdr+0x18]=
         buf+(count*5-10)*4, count-=1                             ; drop the tail
0050f481 EAX=count*size+[EBP-4](start) / RET 8                    ; the new end
```

## What it does

The header describes a stretch of card memory as a free list: `count =
(end − start) / size` slots of `size` bytes each, one 0x14-byte node per slot —
video-drivers.md's cache-family section gives the slot shape (index at +0, card
address at +4, owner at +8, next and previous at +0xc / +0x10). The nodes come
from one debug allocation attributed to glFloorCache.cpp line 0x29; a zero
answer reports through the assert trio (`FUN_00408090` with `0x2a`, then
`FUN_00408a60` and exit −1) exactly as video-drivers.md records for the three
siblings. Each node links to its neighbours, so the whole run is one free list:
the header's +0x14 / +0x18 hold its first and last node, +8 counts the used
slots and starts at 0.

Then the 2 MB rule, gated on `DAT_0087efb8` being zero. A slot whose window
[address, address+size) straddles card address 0x200000 is removed from the
free list — its neighbours are spliced around it and its own links cleared, so
the slot stays allocated but unreachable — and only the first such slot in the
scan (indexes 1 .. count−2; index 0 stays linked) is unlinked this way.
Afterwards the last slot gets the same test: a crossing last slot leaves the
range entirely — its prev link and the previous node's next word are cleared,
the header's free-list end moves back one node and the count drops by one. The
function answers start + count × size, the end of what remains, which is what
`video_texture_shares` stores into `0x7c90d4` (video-drivers.md's open entry).

Because consecutive slots sit exactly `size` apart, a crossing window contains
at most one slot per run in normal address order — the oracle's random cases
still mix ranges on both sides of the boundary, and its fixed cases cover the
empty range, the single-slot drop, the interior-only unlink, a truncated last
slot and two values sitting exactly on the boundary. The mutation check catches
14 planted bugs: 0x7b0f320-style gate handling, scan bounds, both comparison
directions at the boundary, each link write, the used counter, the drop's
shrinking formulas and the returned end.

The oracle is `tools/emu/floor_cache_header_init.py`; it compares the header
words, the whole node region (including the words in front of the allocation)
the event log of allocator, assert, report and exit, and the return value.