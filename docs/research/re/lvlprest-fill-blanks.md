# FUN_0061dbe0 — `lvlprest_fill_blanks`

Traced 2026-12-17 with tools/emu/lvlprest_fill_blanks.py. 50 bytes, one caller.

## Disassembly (0x61dbe0..0x61dc0f)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 0061dbe0 | `PUSH EBP` / `MOV EBP,ESP` | frame |
| 0061dbe3 | `MOV EAX,[EBP+8]` | the LvlPrest id, one stack word |
| 0061dbe8 | `JLE 0x0061dc0c` | signed id <= 0 leaves AL 0 |
| 0061dbf0 | `CMP EAX,[ECX+0xc5c]` / `JGE` | id >= the count at [0x744304]+0xc5c also leaves AL 0 |
| 0061dbfe | `IMUL EAX,EAX,0x220` | the row offset: LvlPrest rows are 0x220 bytes |
| 0061dc04 | `MOV AL,[ECX+EAX+7]` | the FillBlanks byte; upper EAX bits survive |
| 0061dc0c | `XOR AL,AL` then `RET 4` | the out-of-range arm |

## Reading

One stack word (stdcall, `RET 4`): a LvlPrest id. Signed id <= 0 or >= the row
count at `[0x744304]+0xc5c` returns AL = 0 with EAX's upper 24 bits holding
the original id (the out-of-range branch reaches `XOR AL,AL` before any `IMUL`);
inside the range it answers with the byte at
`[[0x744304]+0xc58] + id*0x220 + 7` through `MOV AL`, leaving the upper bits of
the scaled row offset intact, as drlg.md gives the family rule. This is the FillBlanks field of the row drlg.md documents for the three
LvlPrest accessors: its siblings read Animate (+5, FUN_0061dba0, oracled by
tools/emu/lvlprest_animate.py) and KillEdge (+6, FUN_0061dc20). The only
caller is 0x4655ec inside FUN_004654c0, which consumes AL only.

## Oracle

    cd tools/emu && .venv/bin/python lvlprest_fill_blanks.py --exe /path/to/game.exe --mutation-check

Synthetic struct with count 3 and patterned rows of 0x220 bytes plus one extra
row, mirroring lvlprest_animate.py. Fixed cases walk id 1, the last valid id,
id == count, -1 and 0; five mutants (upper bound off by one, signed check
dropped, stride 0x228, reading KillEdge at +6 instead of FillBlanks at +7, and
zero passing the range check) each caught at the default count and at --count 1
(run 2026-12-17, logs /tmp/t496_mc_default.txt and /tmp/t496_mc1.txt).

d2d: not ported. No disagreement found.