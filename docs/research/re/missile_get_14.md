# FUN_0064a190 — `missile_get_14`

One stack argument, `RET 4`, a dword back. Measured 2026-12-14 over
`0x64a190..0x64a1b0`: the function is a gated read of the flags dword at `data + 0x14`
of a missile request, and it is the getter of the field `FUN_0064a1c0` (`missile_set_14`
in names.tsv) writes. XrefsTo finds three call sites.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x64a190..0x64a198 | `PUSH EBP` / `MOV EBP,ESP` / `MOV EAX,[EBP+0x8]` / `TEST EAX,EAX` / `JZ 0x0064a1ad` | the request pointer; a null one answers 0 |
| 0x64a19a..0x64a19d | `CMP dword ptr [EAX],0x3` / `JNZ 0x0064a1ad` | the request's first dword must be 3 |
| 0x64a19f..0x64a1a4 | `MOV EAX,[EAX+0x14]` / `TEST EAX,EAX` / `JZ 0x0064a1ad` | its data pointer at `+0x14`; missing answers 0 |
| 0x64a1a6..0x64a1aa | `MOV EAX,[EAX+0x14]` / `POP EBP` / `RET 0x4` | the flags dword at `data + 0x14` |
| 0x64a1ad..0x64a1b0 | `XOR EAX,EAX` / `POP EBP` / `RET 0x4` | the failing answer |

The setter `FUN_0064a1c0` (`RET 8`) repeats the two gates and stores its second
argument at the same place; `FUN_0064a1e0` stores a word at `data + 0xc` and
`FUN_0064a210` reads that word sign-extended, so the data block carries a word at
`+0xc` and the flags at `+0x14`.

## The callers

| Caller | Instruction | What it does with the result |
|---|---|---|
| `FUN_0059fa30` | `0x59fe96` `PUSH EBX` / `CALL`, then `OR EAX,0x2` / `PUSH EAX` | raises bit 1 of the value it passes on, under a `TEST dword ptr [ESI],0x10000` |
| `FUN_005ad730` | `0x5ad88a` `PUSH EDI` / `CALL` / `TEST AL,0x1` / `JZ` / `OR dword ptr [ESI],0x20` | bit 0 raises the damage record's 0x20 |
| `FUN_005ad730` | `0x5ad897` `PUSH EDI` / `CALL` / `TEST AL,0x2` / `JZ` / `OR dword ptr [ESI],0x80` | bit 1 raises the damage record's 0x80, the fan suppression fan_owner_events.py checks |

The two calls in `FUN_005ad730` test the low byte of the dword; the function itself
returns 32 bits, which the oracle keeps visible with a case whose only bit sits at
0x10000.

```sh
cd tools/emu
.venv/bin/python missile_get_14.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0064a190` | `missile_get_14` | One stack word, `RET 4`: the request pointer, its first dword compared with 3, its data pointer at `+0x14` and the flags dword at `data + 0x14` come back, and a null pointer, another type or a missing data block answer 0. The getter of the field `missile_set_14` writes. Callers `FUN_0059fa30` and `FUN_005ad730` (twice, bits 0 and 1 into the damage record's 0x20 and 0x80). No counterpart found in the tree |