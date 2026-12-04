# Small dword store and copy helpers at `0x415140`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x415140..0x41515d` with the Ghidra `Disasm` script,
2026-12-04. Two adjacent leaf helpers in the unnamed range between
`reg_set_string` (`0x415070`, `unnamed-frontier.md`) and `FUN_004164a0`
(`source-frontier.md`) move a 16-byte record: one takes four stack words, the
other takes a source pointer. Both are leaves — no `CALL`, no import, no FPU —
and both keep the incoming `ECX` (the destination) in `EAX` across the body, so
the value in `EAX` at the `ret` is the destination pointer.

```sh
cd tools/emu && .venv/bin/python store_four_dwords.py --exe /path/to/game.exe --mutation-check
```

d2d has no counterpart of the rows below (they are dword moves).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00415140` | `store_four_dwords` | `ECX` destination, four stack words (`[EBP+8]`, `[EBP+0xc]`, `[EBP+0x10]`, `[EBP+0x14]`), `ret 0x10`: `[ECX] = word 1`, `[ECX+4] = word 2`, `[ECX+8] = word 3`, `[ECX+0xc] = word 4`. The register dance loads word 2 first (`MOV EDX,[EBP+0xc]` before `MOV ECX,[EBP+8]`), so the instruction order is not the store order. `EAX` holds the incoming `ECX` throughout and `ECX` at the `ret` is word 3, the last value it took; the function returns no computed value. No branch and no null test on `ECX`, and the stack words are only read. XrefsTo: 0 (2026-12-04) | no counterpart |

## The disassembly of `FUN_00415140`

13 instructions, `0x415140..0x41515d`.

```text
00415140  PUSH EBP
00415141  MOV EBP,ESP
00415143  MOV EDX,dword ptr [EBP + 0xc]
00415146  MOV EAX,ECX
00415148  MOV ECX,dword ptr [EBP + 0x8]
0041514b  MOV dword ptr [EAX],ECX
0041514d  MOV ECX,dword ptr [EBP + 0x10]
00415150  MOV dword ptr [EAX + 0x4],EDX
00415153  MOV EDX,dword ptr [EBP + 0x14]
00415156  MOV dword ptr [EAX + 0x8],ECX
00415159  MOV dword ptr [EAX + 0xc],EDX
0041515c  POP EBP
0041515d  RET 0x10
```

`store_four_dwords.py` runs game.exe's own code and checks the four destination
dwords, three sentinels (the 16 bytes at `[ECX+0x10]`, the next 16 bytes of the
same block, and a second heap block), the four stack words, `EAX` and `ECX` at
the `ret`, `EIP` at `emu.RET_MAGIC` and the `ESP` the `ret 0x10` leaves.
