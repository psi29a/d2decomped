# States: one state of the set at data tables +0x144 (`FUN_0063a6b0`) — game.exe 1.14d

`FUN_0063a6b0` (`0x63a6b0..0x63a6e6`, 57 bytes, stdcall, one stack
argument, `RET 4`) is called once, from `FUN_0056e970` at `0x56eb25`,
which tests the answer against zero:

```
0063a6b0  MOV ECX, dword ptr [EBP + 0x8]      ; the state index
0063a6b6  TEST ECX, ECX
0063a6b8  JL 0x0063a6e3                        ; negative: 0
0063a6ba  MOV EAX, [0x00744304]                ; the data tables
0063a6bf  CMP ECX, dword ptr [EAX + 0xc4]      ; the state count
0063a6c5  JGE 0x0063a6e3                       ; at or above it: 0
0063a6c7  MOV EAX, dword ptr [EAX + 0x144]     ; the bit set
0063a6cd  MOV EDX, ECX
0063a6cf  SAR EDX, 0x5                         ; state >> 5
0063a6d2  MOV EAX, dword ptr [EAX + EDX*4]     ; the word
0063a6d5  AND ECX, 0x1f
0063a6d8  AND EAX, dword ptr [ECX*4 + 0x6ce268] ; masked by 1 << (state & 31)
0063a6df  RET 0x4
```

The count and the set live behind the pointer at `0x744304`. The mask
table at `0x6ce268` holds `1 << i` for `i` in 0..31 (read from game.exe),
so the answer is the masked bit itself — `1 << (state & 31)` or 0 — never
normalised to 1. This is the single-state form of the set
`FUN_0063a690` / `FUN_0063a130` walk, and the `+0x144` twin of
`FUN_0063a460` (`state_bit_test`, at `+0xfc`). Which States.txt column
fills `+0x144` was not traced (drops.md).

## Oracle

`tools/emu/state_mask_144_test.py` runs the function as game.exe wrote
it; it touches no callee, so nothing is hooked. The data-tables pointer
at `0x744304`, its count and set pointer, and the set words come from the
case, and the mask table is checked once against `1 << i`. Fixed cases
cover the negative and upper bounds, a zero count, a negative count, and
a bit set in the first, middle and last word. `--mutation-check` plants
five defects in the model (`negative_clamped`, `upper_bound_inclusive`,
`word_unmasked`, `word_index_wrong`, `mask_bit_flipped`). Verified
2026-12-25: 200 cases at the default count, and `--mutation-check` at
the default count and at `--count 1` on seeds 777 and 4242, each mutant
caught. No MPQs are read.

Every other oracle only hooked `FUN_0063a6b0` returning 0; this one runs
it for real.
