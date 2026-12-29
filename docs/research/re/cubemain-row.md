# A cubemain row by index (`FUN_0066a1b0`) — game.exe 1.14d

`FUN_0066a1b0` (`0x66a1b0..0x66a1f7`, 74 bytes, one stack word, `RET 4`)
is called once, from `FUN_005665f0` at `0x566644`:

```
0066a1b0  PUSH EBP
0066a1b1  MOV EBP, ESP
0066a1b3  MOV ECX, dword ptr [0x0096d628] ; the cubemain base
0066a1b9  TEST ECX, ECX
0066a1bb  JNZ 0x0066a1dc                  ; a null base: fatal line 0x34e
0066a1bd  PUSH 0x34e
0066a1c2  CALL 0x00408090
0066a1c7  PUSH EAX
0066a1c8  PUSH 0x6cc837
0066a1cd  CALL 0x00408a60
0066a1d2  ADD ESP, 0xc
0066a1d5  PUSH -0x1
0066a1d7  CALL 0x00681e09
0066a1dc  MOV EAX, dword ptr [EBP + 0x8]  ; the index
0066a1df  CMP EAX, dword ptr [0x0096d62c] ; the row count
0066a1e5  JL 0x0066a1ee                   ; signed: a negative index passes
0066a1e7  PUSH 0x34f
0066a1ec  JMP 0x0066a1c2                  ; at or above it: fatal line 0x34f
0066a1ee  IMUL EAX, EAX, 0x148
0066a1f4  ADD EAX, ECX
0066a1f6  POP EBP
0066a1f7  RET 4
```

The two fatal paths share the `FUN_00408090` / `FUN_00408a60` /
`FUN_00681e09(-1)` sequence; the shipped cubemain has 96 rows of
`0x148` bytes (cube.md). The only non-fatal answer is
`base + index * 0x148`, with the bound signed on both sides.

## Oracle

`tools/emu/cubemain_row.py` runs `FUN_0066a1b0` as game.exe wrote it,
hooking only the fatal path: `FUN_00408090` records the line it is
handed and `FUN_00408a60` raises, so the oracle sees the line
instead of the process exiting. Fixed cases cover a null base, a
zero count, a negative index, the last row and the first row past
the count; random cases re-roll the base, the count and the index.
`--mutation-check` plants five defects in the model
(`null_base_accepted`, `bound_inclusive`, `bound_unsigned`,
`stride_wrong` and `count_off_by_one`). Verified 2026-12-26: 200
cases at the default count, and `--mutation-check` at the default
count and at `--count 1` on seeds 777 and 4242, each mutant caught.
No MPQs are read.

`drops.py` calls `FUN_0066a1b0` for real inside the cube flow; this
oracle runs it on its own.
