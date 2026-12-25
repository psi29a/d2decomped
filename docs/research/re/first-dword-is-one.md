# The one-word predicate, `FUN_005a4ee0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x5a4ee0 0x5a4f10`, `Disasm 0x57ec10 0x57ecd0` and `XrefsTo
0x5a4ee0` on 2026-12-22. The oracle is `tools/emu/first_dword_is_one.py`; it
runs game.exe's own code against a model:

```sh
cd tools/emu && .venv/bin/python first_dword_is_one.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005a4ee0` | `first_dword_is_one` | Fifteen bytes: the answer is 1 when ECX is non-null and points at a dword equal to 1 — EAX becomes that word through the load — and 0 otherwise; plain `RET`, one `cc` up to 0x5a4ef0 | no counterpart in d2d (not compared) |

## The fifteen bytes

```
TEST ECX,ECX                ; 85 c9
JZ 0x005a4eec               ; 74 08
MOV EAX,dword ptr [ECX]     ; 8b 01
CMP EAX,0x1                 ; 83 f8 01
JNZ 0x005a4eec              ; 75 01
RET                         ; c3
XOR EAX,EAX                 ; 33 c0   (at 0x5a4eec)
RET                         ; c3
```

## The caller

`XrefsTo 0x5a4ee0` on 2026-12-22 lists one site: `0x57ec5d` in FUN_0057ec10,
the To-hit roll (combat.md's "To hit — FUN_0057ec10 → FUN_0057d9b0"; its
names.tsv neighbours attack_roll_zero_extra and unit_hit_request describe the
roll). Disassembled at `0x57ec10..0x57ecd0` on 2026-12-22, that roll takes both
of its units' first words through a "must be 0 or 1" test (each load either 0
or compared against 1, failure leaving the function), calls FUN_00554200 on
the second unit, and then — when the second unit's word reads as 1 — sets ECX
to that unit and calls this predicate at `0x57ec5d`. The word can only be 1 on
that path, so the call answers 1 into the `TEST`/`JNZ` at `0x57ec62..0x57ec64`
that continues into the reach check at `0x57ec7e`; the zero answer would fall
through to the miss return at `0x57ec66`. The other words route around the
call: 0 goes to the `[EDI+0x10] == 3` test at `0x57ec71`, and anything else
would have failed the earlier type tests.

## The oracle

The rig seeds a heap object with the case's word (or leaves it zeroed for the
null case), calls the predicate with ECX at the object or null, and checks EAX
(1 only through the load of the word 1), the registers (only EAX is written, ECX
kept), the object's first four bytes, the caller's return word at the entry
`ESP`, a scratch buffer nothing may touch, and ESP/EIP on the way out.

`--mutation-check` plants 14 defects in the model: `one_path_returns_zero`,
`zero_path_returns_one`, `null_returns_one`, `final_eax_is_zero`,
`ecx_not_kept`, `ebx_is_zero`, `edx_is_zero`, `esi_is_zero`, `edi_is_zero`,
`ebp_is_zero_final`, `object_written`, `entry_word_missing`, `esp_off_by_four`
and `heap_written`; the run catches each of them at the default count and at
`--count 1` (both runs on 2026-12-22).