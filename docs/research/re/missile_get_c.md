# FUN_0064a210 — `missile_get_c`

One stack argument, `RET 4`, a dword back. Measured 2026-12-14 over
`0x64a210..0x64a231`: the function sign-extends the word at `data + 0xc` of a missile
request, behind the three gates `FUN_0064a190` (`missile_get_14`) also applies. It is
the getter of the word `FUN_0064a1e0` (`missile_set_c` in names.tsv) writes. gaps.tsv
counts 162 references and 72 ported callers, so the reading below stays on the function
itself; collision.md:2449 pairs it with `FUN_0064a280` as the missile's own level and
skill, and collision.md:3052 leaves that meaning open.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x64a210..0x64a218 | `PUSH EBP` / `MOV EBP,ESP` / `MOV EAX,[EBP+0x8]` / `TEST EAX,EAX` / `JZ 0x0064a22e` | the request pointer; a null one answers 0 |
| 0x64a21a..0x64a21d | `CMP dword ptr [EAX],0x3` / `JNZ 0x0064a22e` | the request's first dword must be 3 |
| 0x64a21f..0x64a224 | `MOV EAX,[EAX+0x14]` / `TEST EAX,EAX` / `JZ 0x0064a22e` | its data pointer at `+0x14`; missing answers 0 |
| 0x64a226..0x64a22b | `MOVSX EAX,word ptr [EAX+0xc]` / `POP EBP` / `RET 0x4` | the level word, sign-extended into the dword |
| 0x64a22e..0x64a231 | `XOR EAX,EAX` / `POP EBP` / `RET 0x4` | the failing answer |

The sign matters to the callers: a level of 0x8000 comes back as 0xFFFF8000 and 0xFFFF
as 0xFFFFFFFF, and the oracle keeps both cases. Two neighbours read the same data
block: `FUN_0064a280` sign-extends the word at `+0xa` (the skill) and `FUN_0064a1e0`
stores a word at `+0xc`.

```sh
cd tools/emu
.venv/bin/python missile_get_c.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0064a210` | `missile_get_c` | One stack word, `RET 4`: the request pointer, its first dword compared with 3, its data pointer at `+0x14` and then the word at `data + 0xc` sign-extended come back, and a null pointer, another type or a missing data block answer 0. The getter of the word `missile_set_c` stores; `FUN_0064a280` reads the neighbouring skill word at `+0xa`. No counterpart found in the tree |