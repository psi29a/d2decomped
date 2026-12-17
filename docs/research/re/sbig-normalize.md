# FUN_00422140 — `sbig_normalize`

The normaliser at the head of the SBig arithmetic: XrefsTo on 2026-12-17 finds
thirteen call sites, each with ECX a number and no stack word. Named among them:
`sbig_is_zero_fast` (names.tsv row for `FUN_00422780`, which normalises before
testing zero), `sbig_cmp_digit_dword` (`FUN_00422570`; source-frontier.md:64
records its EAX being dropped after the call at 0x422575), `sbig_shl_core`
(`FUN_00422d00`, renormalising after a shift — sbig-shift-left-core.md), the
multiply `FUN_00423dc0` three times and `d2d_sbig_pow_mod`. The number keeps its
entry count at +0, used count at +4, dword buffer at +8, grow step at +0xc and
first digit index at +0x10 (source-sbig.md); the used count minus that index is
the live span.

## The disassembly (0x422140..0x4221a2)

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x422140  | `PUSH EDI; MOV EDI,ECX`              | the caller's EDI is saved and restored; the number comes from ECX, the call pushes no stack word |
| 0x422143  | `EAX=[EDI+4]; SUB EAX,[EDI+0x10]; JZ 0x4221a1` | at a zero span the walk is skipped; the answer in EAX is that zero |
| 0x42214b  | `PUSH EBX; PUSH ESI`                 | the frame of the walk (skipped on the zero-span path)   |
| 0x422152  | `CALL 0x420fe0`                      | `sbig_last_entry`: the address of digits[count-1], 0 when the used count is 0 (names.tsv) |
| 0x422157  | `CMP [EAX],0; JNZ 0x42219f`          | a probe that reads non-zero ends the walk with its address still in EAX |
| 0x42216a  | index = `[+4] - 1`, then two unsigned guards | the resize block below it — step from +0xc or `sbig_grow_step` (0x4210a0) with the index pushed, rounded up to a multiple of the step by the DIV at 0x42217f, then `sbig_resize` (0x4216e0) — runs only from a round whose used count is 0, where the index wraps |
| 0x422195  | `[+4] := index; SUB/JNZ on index - [+0x10]` | each zero probe drops one entry and walks down toward the base |
| 0x42219f  | `POP ESI/EBX/EDI; RET`               | both frames balance; the zero-span path pops only the EDI it pushed |

The answer left in EAX is the probe's address when a non-zero entry stops the
walk, the pre-decrement used count when the index reaches the base, and 0 when
nothing was live; source-frontier.md:64 records `sbig_cmp_digit_dword` dropping
it. A number entering with +4 below +0x10 walks the used count down to 0, after
which `sbig_last_entry` answers NULL and the probe at 0x422157 reads through it
at absolute address 0 — states the game evidently does not build, and that the
oracle below stays away from.

## The oracle

`tools/emu/sbig_normalize.py` scripts a number block and a pattern-filled digit
buffer into game memory and runs the function as-is — `sbig_last_entry` is a pure
reader of the struct, so no hook is needed and the resize block stays unreachable.
The model walks the used range one entry per round exactly as the disassembly
does, including which EAX each exit kind leaves. Six fixed cases cover an empty
no-op, a base equal to the used count, a strip stopping at a non-zero digit, a
strip down to an empty range with its integer EAX, a base above 0 and a non-zero
top that exits on the first probe; random padding brings the total to 60. The
comparison is the used count against the model, the whole number block with only
+4 patched, the digit buffer untouched with its guard behind it, the sentinel
tail, ESI/EDI/EBX preserved, EAX per exit kind and the ESP after the plain RET.
Six planted defects — a probe one entry past the end, a stop above the base, a
skipped first probe, the wrong EAX kind on a base stop, a store that keeps the
used count and an ignored zero-span test — each diverge on a fixed case and are
caught at the default count and at `--count 1`. Checks game.exe only; d2d has no
counterpart yet.