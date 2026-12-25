# The view pair copy-out, `FUN_004760c0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x4760c0 0x4760e0`, `Disasm 0x476000 0x4760c0`,
`Disasm 0x476b10 0x476c30`, `Disasm 0x4b1cb0 0x4b1d10` and `XrefsTo 0x4760c0` on
2026-12-22. The oracle is `tools/emu/view_offset_pair_get.py`; it runs game.exe's
own code, which for this row needs no hook:

```sh
cd tools/emu && .venv/bin/python view_offset_pair_get.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004760c0` | `view_offset_pair_get` | ECX a record, EDX an output pointer, one stack word the second output (`ret 4`): stores `[ECX+0x24]` through EDX and `[ECX+0x28]` through the stack word; EAX ends up holding the first field | no counterpart found in d2d (not compared) |

## The nineteen bytes

```
PUSH EBP                       ; 55
MOV EBP,ESP                    ; 8b ec
MOV EAX,dword ptr [ECX + 0x24] ; 8b 41 24
MOV dword ptr [EDX],EAX        ; 89 02   the first output, through EDX
MOV ECX,dword ptr [ECX + 0x28]; 8b 49 28
MOV EDX,dword ptr [EBP + 0x8]  ; 8b 55 08   the stack word becomes the output pointer
MOV dword ptr [EDX],ECX        ; 89 0a   the second field, through it
POP EBP                        ; 5d
RET 0x4                        ; c2 04 00
```

The record is only read: nothing writes back into it. `RET 4` takes the one stack
word, so a caller passes both output pointers this way round — EDX for the first
field and the stack word for the second. EAX keeps the value it loaded for the
store and nothing overwrites it afterwards, so the answer of the function is that
first field as much as an observable; `view_state_gate_fetch` (`FUN_00476ac0`,
view-state-gate-fetch.md) answers through EAX in the same shape.

The record layout comes from the surrounding rows: `view_create` (`FUN_00476b10`,
frontier-ring.md:230) allocates it with its rect at +4 and three dwords at
+0x2c..+0x34 taken from `DAT_007b953c`, `0x7b9540` and `0x7b9544`, so the pair here
is outside that initialisation, and `view_rect_get` (`FUN_00476070`, names.tsv)
copies four dwords from +4..+0x13 out through two output pointers and two stack
words. The sibling dispatch `view_pair_sum_dispatch` (`FUN_004760e0`,
frontier-ring.md:229) adds an offset to `[ECX+0x24]` and to `[ECX+0x28]`, which is
how the pair gets used; which code fills the two fields was not traced for this row.

## Callers

| Site | Caller | Context |
|---|---|---|
| 0x4b1cf6 | `FUN_004b1c80` | npc-menu.md:346, the NPC's feet on screen; ECX is `[0x7a0640]`, the stored view pointer of game-boot-init.md, and both outputs are stack locals whose differences feed the coordinate maths that follows |
| 0x4a0eaa | `speech_text_update` (names.tsv) | Inside the speech/timed-text update of its control |
| 0x453382 | `FUN_00453330` | cursor-units.md:793 lists it among the callers left unread |

## The oracle

`tools/emu/view_offset_pair_get.py` fills a 0x40-byte record with a pattern and
writes the case's two values at +0x24 and +0x28, points two output slots (each with
slack after it) at pattern blocks whose first word is not the value being stored,
and calls the function with that one stack word. The observables are the record
afterwards (it stays untouched), both eight-byte outputs, EAX, EDX on the way out,
the return word and ESP. Four fixed cases use distinct fields at both slots plus a
zero field and a signed pair; random cases draw values including zero and values
that look like the sentinels. Thirteen mutations are caught at the default count and
at `--count 1`: the two fields swapped, both offsets moved by four in each
direction, both stores going through EDX, one of the two stores missing, EAX coming
back as the second field or cleared or keeping its input, the record's first slot
zeroed by the function, the return word missing, ESP left with the stack word and
ESP four bytes further on.