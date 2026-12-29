# SMemFindNextHeap `FUN_004124b0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x4124b0..0x41264f` with Ghidra headless (Disasm, 2026-12-21).
`XrefsTo 0x4124b0` the same day found four call sites: two in `FUN_00413100`
(`0x41319e`, `0x413226`; the stubs.md orphan table lists it as an unnamed
orphan's callee) and two in `archive_mem_dump` (`0x45bf6f`, `0x45c04a`) — the
enumeration loop archive-mem-dump.md already describes, which hands back the id
of the previous round and stops on a zero result. The sibling at `0x412650`
reports itself as `"SMemFree()"`, the entry chat-ignorelist.md's "FUN_004117a0:
Storm memory error report" section cites for this family. The name below is the
one the tracing agent chose, from the report string of this very function at
`0x6ced18`.

```sh
cd tools/emu
.venv/bin/python smem_find_next_heap.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004124b0` | `smem_find_next_heap` | Stdcall (id, out slot, template), RET 0xc: one round of a heap-record enumeration — finds the first record after `id` in the shared-memory buckets and fills the caller's 0x130-byte template with it plus the summed stats of that id | not ported |

## The disassembly

```text
004124b0 PUSH EBP / CMP [7788d0],0 / CALL 411cd0 / CMP [7788d0],0   ; the init gate
004124cc PUSH -0x1 / PUSH 6ced18 / MOV ESI,8510007d / CALL 4117a0   ; report, return 0
004124e6 MOV EAX,[EBP+0xc] (out ptr) / NEG/SBB                      ; out must be non-null
004124f1 MOV ESI,[param_3] / CMP ESI,0x128                          ; template word and
0041250d PUSH 0x57 / CALL 41c340                                    ; guard: assert, return 0
0041251e ADD ESI,-0x4 / LEA EAX,[param_3+4] / CALL 41d300           ; zero the template body
0041252c MOV EAX,[param_1] / MOVZX EDI,AL                           ; class = id & 0xff
00412547 LEA ECX,[EDI*3*8 + 776cc0] / CALL [6cc218]                 ; enter the bucket's CS
0041255e MOV ESI,[EDI*4 + 7768b8]                                   ; bucket list head
00412570 CMP [ESI+0x10],0 / JZ next                                 ; dead node: skip, no update
00412579 CMP [EBP-0x4],param_1 (last) / CMP [ESI+4],param_1         ; hit when last==id and node!=id
00412583 MOV EAX,[ESI+4] / MOV [EBP-0x4],EAX                        ; track the walked id
00412593 CALL [6cc214] / ADD [EBP+0x10],0x18 / loop to 0x100         ; leave, next class (no wrap)
004125ac MOV [param_2],0 / XOR EAX,EAX / RET 0xc                   ; exhausted: *out = 0, return 0
004125c0 MOV [param_2],[node+4] / MOV [template+4],[node+4]         ; the hit fills *out and template
004125de MOV [template+0x10c],[node+0x5c] / [template+0x11c]=7fffffff
004125ee CALL 4135d0 (template+8, node+0x60, 0x104)                 ; the name copy (strlcpy)
004125f3 loop: CMP [node+4],*param_2 / JNZ out-of-group             ; same-id nodes only
00412603 ADD [template+0x114],[node+0x2c]+[node+0x34]               ; regions, +e included
0041260f ADD [template+0x118],[node+0x30]+[node+0x34]               ; max, +e included
00412618 ADD [template+0x120],[node+0x14] / 00412621 add +0x18 into +0x124
00412638 CALL [6cc214] / LEA EAX,[ESI+1] (esi=0 at list end) / RET 0xc  ; leave, return 1
```

The four exits each end `C2 0C 00` (`RET 0xc`), cleaning the three stack arguments;
the caller pushes them and does not adjust ESP afterwards.

## What it does

The heap keeps its records in 256 buckets; the head of bucket `c` is
`DAT_007768b8[c]` and each node links through dword 0 (the same shape chat-
ignorelist.md documents for the allocation path, whose bucket CS at
`0x776cc0 + c*0x18` this function re-enters through the `[0x6cc218]` /
`[0x6cc214]` stubs). Callers walk it as an iterator: pass an id, get back the
next record's id, and stop when a round answers 0 — the loop archive-mem-dump.md
traces. The loop starts that walk with `id = 0`; the local `last` counter is
also initialized to 0 for each call, so an `id = 0` call can already return the
first live record whose id is nonzero (the fixed case `hint=0, nodes [block]`
pins this).

A zero `[0x7788d0]` runs `FUN_00411cd0` first; still zero, the report of
chat-ignorelist.md fires (`ESI = 0x8510007d`, the format string at `0x6ced18`,
detail word -1) and the round answers 0. The guard demands a non-null out slot
and the template's size word `0x128`; either missing, `FUN_0041c340` stores
`0x57` and the round answers 0. Passing it, `FUN_0041d300` zeroes the template
from `+4` for `size-4` bytes — the whole body up to `+0x128`, so the sums below
start from clean dwords.

The scan starts at bucket `id & 0xff` and walks buckets upward with no wrap; a
dead record (`+0x10` clear) is stepped over without touching the walked id. A
live record whose id differs from the argument after a preceding record carrying
the argument's id hits; because `last` starts at 0, the first live record whose
id is nonzero also hits on an `id = 0` call, with no earlier matching id needed.
The hit's id goes to `*out` and into `template+4`, `[node+0x5c]` into
`template+0x10c`, the name at `node+0x60` through the bounded copy
`FUN_004135d0` (at most 259 characters, then the NUL) into `template+8`, and
`template+0x11c` becomes `0x7fffffff`. The oracle's long-name case pins that
copy bound.

Then the hit node and each following record of the same bucket whose id still
equals the hit's accumulate — this inner loop has no liveness check, so a dead
node contributes too — into four sums: `+0x114` gains `+0x2c + +0x34`, `+0x118`
gains `+0x30 + +0x34`, `+0x120` gains `+0x14`, `+0x124` gains `+0x18`. The
bucket's CS is left and the round answers 1. Nothing hit: `*out` reads 0 and the
round answers 0.

The oracle `tools/emu/smem_find_next_heap.py` drives this under Unicorn with
hooked init, report, assert and both CS stubs; its mutation check catches 17
planted bugs, including each walk rule this section states.