# FUN_005984c0 — `quest_npc_line_mode_send`

Stored by the constructor FUN_005985d0 at offset 0 of a 0x3c-byte sub-object it
creates at record +0xa0 (`XrefsTo 0x5984c0`: the single store
`005985e7 -> 005984c0 [DATA] in FUN_005985d0`). The constructor's field layout
(+0xcc handler, +0xdc data table at 0x738d60 whose entries are record ids from the
same 0xB0..0xDD space) mirrors the act-5 quest-record constructors.

## Shape (0x5984c0..0x598563)

Owner-ish pointer in ECX, descriptor pointer P in EDX, plain `ret`. From P it reads
the id as `[[P+8]+4]` (-1 when the link is null), the mode value V as `[[P+0xc]+4]`
(-1 likewise), an intro-test source at `[P+0]` and a sender target at `[P+0x14]`.

| Address  | Instruction                                | Role                                          |
|----------|--------------------------------------------|-----------------------------------------------|
| 0x5984f3 | `lea eax,[ebx+0xffffff51]; cmp eax,0x23`   | id must land in 0xAF..0xD2                    |
| 0x598503 | `movzx edx,byte [eax+0x598580]`            | index byte per id                             |
| 0x59850a | `jmp [edx*4+0x598564]`                     | 7-entry jump table                            |
| 0x59852f | `mov edx,[esi]; call FUN_005723c0`         | intro bit test; ECX is now `[P+0xc]`          |
| 0x598544 | `jnz` on `cmp [ebp-4],edi`                 | kind selection by V vs mode                   |

The byte table at 0x598580 (DumpBytes, 2026-12-09) maps eight ids: 0xAF:7, 0xB1:1,
0xB2:3, 0xC6:7, 0xC7:2, 0xC8:4, 0xCA:7, 0xD2:0; table entry 6 exits without any call
and any id outside the range or with a null chain exits before the table. Note that
0x5984dd overwrites ECX with `[P+0xc]` before the intro test — only the sender gets
the saved incoming ECX back at 0x598541.

## The oracle

`tools/emu/quest_npc_line_mode_send.py` hooks FUN_005723c0 and FUN_00543790 with a
synthetic intro answer and checks which calls happen plus their argument tuples:
the intro test sees ([P+0xc], [P+0], id), the sender sees (owner, [P+0x14], kind, id)
pushed kind-first. Mutants `no_range_check`, `intro_result_ignored` and
`kind_inverted` are each caught at the default count and at `--count 1`. Harness
lesson: `emu.call(limit=...)` counts instructions — this long path needs a generous
limit (50,000), not T252's leaf-sized 40.
## The constructor (FUN_005985d0)

A thiscall on the record in ECX with a plain `ret` and no frame of its own;
`XrefsTo 0x5985d0` on 2026-12-13 lists no reference, call or data. It clears the
0x3c bytes at +0xa0 through `memset` (0x681ef0, the caller pops), stores
`quest_npc_line_mode_send` at the sub-object's offset 0, and fills the record's
slots below. EAX leaves as the clear callee leaves it.

| Offset | Value      | Slot                                                        |
|--------|------------|-------------------------------------------------------------|
| +0xa0  | `0x5984c0` | the sub-object's first word                                  |
| +0xcc  | `0x5983e0` | the handler                                                   |
| +0xdc  | `0x738d60` | nine record-id pairs (c7/cb, c6/be, b0/dd, c8/e6, d2/f1, b2/107, af/d7, ca/112, b1/11d), then zeros |
| +0xa   | 1          | a flag byte                                                    |
| +0xb   | 0          | a flag byte                                                    |
| +0xc   | 0          | a flag byte                                                    |
| +0x18  | 0          | a dword                                                        |
| +0xe0  | `0x2a`     | the kind                                                       |
| +0xe8  | `0x5985b0` | `ret 0xc`: stores 0 at its second stack argument, answers 0    |
| +0xec  | `0x5985c0` | `ret 0xc`: answers 0                                           |

`tools/emu/quest_npc_record_construct.py` pre-fills the record with a known image,
runs the constructor and compares the clear's three arguments, the answer and the
whole 0x100-byte image, so a write the disassembly does not show reads as a
difference in a byte the constructor leaves alone. Fifteen mutants are caught at the
default count and at `--count 1`. Harness lesson: hooking `memset` with a stack count
of 3 unwinds the caller's own `ADD ESP,0xc` and the `ret` then reads past the return
address; the caller pops here, so the hook takes 0.
