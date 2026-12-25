# The perspective query on the driver record, `FUN_0050dd30`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x50dd30 0x50dd60` and `XrefsTo 0x50dd30` on 2026-12-22. The
oracle is `tools/emu/glide_perspective_query.py`; it runs game.exe's own code
with a fake driver record at DAT_0x7c9148:

```sh
cd tools/emu && .venv/bin/python glide_perspective_query.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050dd30` | `glide_perspective_query` | Seventeen bytes: reads the record pointer from DAT_0x7c9148, tests its `+4` word and answers that record's `+0` word when the flag is set, else zero; plain `RET` with no registers touched but EAX, then `cc` padding up to 0x50dd50 | no counterpart found in d2d (not compared) |

## The seventeen bytes

```
MOV EAX,[0x7c9148]           ; a1 48 91 7c 00
CMP dword ptr [EAX + 0x4],0x0 ; 83 78 04 00
JZ 0x50dd3e                  ; 74 03
MOV EAX,dword ptr [EAX]      ; 8b 00
RET                          ; c3
XOR EAX,EAX                  ; 31 c0
RET                          ; c3
```

The record at DAT_0x7c9148 is the one Glide's start takes in ECX:
video-drivers.md:177 ("Start: ECX to `0x7c9148`") and :369 ("the record at
`DAT_0x7c9148` (the start's ECX)"), and read_link_7c9148 (FUN_0050bf40,
names.tsv — "Read field +20 through 0x7c9148") walks the same pointer. The
query dereferences it unconditionally — a null record would fault in the CMP —
then answers its `+0` word when `+4` is nonzero, else zero. No stack arguments,
no registers touched but EAX.

## The callers

`XrefsTo 0x50dd30` on 2026-12-22 lists nine call sites: `0x50a3fe` in
glide_sprite_texture_setup (FUN_0050a2d0, names.tsv) and `0x50ad2f` in
glide_unit_cel_draw (FUN_0050acc0, names.tsv), then `0x50aa6d` in FUN_0050a9a0,
`0x50a80b` in FUN_0050a7b0, `0x50b27c` in FUN_0050b230, `0x50b576` in
FUN_0050b500, `0x50cd93` in FUN_0050cd40, `0x50d45a` in FUN_0050d410 and
`0x50d4f1` in FUN_0050d4c0 — the seven latter have no names.tsv rows, so they
stay described by address.

glide-sprite-texture-setup.md:49 already names this function "the perspective
query" and describes it as reading "the link pointer at `0x7c9148` and
answer[ing] its `+0` when the link's `+4` is set, else 0"; there a nonzero
answer makes the sprite setup's s/t extents span 0..1 instead of ranges built
from the clamped widths and heights, with EAX carrying the answer (the same
document's row for FUN_0050a2d0: "EAX is the query's answer").

## The oracle

The rig points DAT_0x7c9148 at a fake eight-byte record it allocates first on
the emu heap, seeds the record's `+0` with the case's value and its `+4` with
the case's flag, and checks EAX, the six other incoming registers, a scratch
buffer nothing may touch, DAT_0x7c9148 and the record's two words afterwards —
the function writes no memory — the caller's return word at the entry `ESP`,
and ESP and EIP on the way out. Five fixed cases cover both paths: the flag set
with a value that differs from it, the flag clear with a value set, the flag set
in its high byte only, a zero value with the flag set, and two high-bit words at
once; random cases add colliding values.

`--mutation-check` plants 17 defects in the model: `flag_test_inverted`,
`condition_reads_plus0`, `flag_low_byte_only`, `answer_always_value`,
`answer_always_zero`, `answer_is_flag_word`, `ecx_not_kept`, `ebx_is_zero`,
`edx_is_zero`, `esi_not_kept`, `edi_is_zero`, `ebp_is_zero_final`,
`entry_word_missing`, `esp_off_by_four_after`, `heap_written`, `global_zeroed`
and `link_value_zeroed`; the run catches each of them at the default count and
at `--count 1` (both runs on 2026-12-22).