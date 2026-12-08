# Low-byte conversion helper `FUN_00411700`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x411700..0x41170b` (5 instructions) with the Ghidra `Disasm` script,
2026-12-08. `XrefsTo 0x411700` found no caller (measured 2026-12-08), so the exe has no
static path into it; the name below is the one the tracing agent chose.

```sh
cd tools/emu
.venv/bin/python zero_extend_low_byte.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00411700` | `zero_extend_low_byte` | One stack argument, removed by the callee (`ret 4`): returns EAX = the low byte of that argument zero-extended to 32 bits (MOVZX); the three upper bytes are ignored. XrefsTo: 0 (measured 2026-12-08) | no counterpart |

## The disassembly

```text
00411700  PUSH EBP
00411701  MOV EBP,ESP
00411703  MOVZX EAX,byte ptr [EBP + 0x8]
00411707  POP EBP
00411708  RET 0x4
```

`[EBP+0x8]` is the argument itself on the stack (after `PUSH EBP; MOV EBP,ESP`), not a
pointer: the callee reads it directly. The function writes no memory and touches no global.