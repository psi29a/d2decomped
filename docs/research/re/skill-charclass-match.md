# The skill charclass match: FUN_0056c700

`FUN_0056c700` (name `skill_charclass_match`) is fastcall — ECX a unit, EDX a
skill id — with a bare `ret` and a 0/1 answer in EAX. It answers 1 when the
unit's class equals the skill's charclass, and 0 on any guard failure: null
unit, a unit whose type word at +0 is nonzero, a negative id, an id at or
above the Skills count, or a zero row pointer.

## Disassembly (0x56c700..0x56c73d, measured 2026-12-17)

```asm
0056c700  TEST ECX,ECX
0056c702  JZ 0x0056c73b                  ; null unit: 0
0056c704  CMP dword ptr [ECX],0x0
0056c707  JNZ 0x0056c73b                 ; the type word must be 0
0056c709  TEST EDX,EDX
0056c70b  JL 0x0056c73b                  ; signed: a negative id is 0
0056c70d  MOV EAX,[0x00744304]           ; the sgptDataTable pointer
0056c712  CMP EDX,dword ptr [EAX + 0xba0]
0056c718  JGE 0x0056c73b                 ; id >= the Skills count: 0
0056c71a  IMUL EDX,EDX,0x23c
0056c720  ADD EDX,dword ptr [EAX + 0xb98] ; the row
0056c726  TEST EDX,EDX
0056c728  JZ 0x0056c73b                  ; a zero row: 0
0056c72a  MOVSX EAX,byte ptr [EDX + 0xc] ; the row's signed charclass
0056c72e  MOV ECX,dword ptr [ECX + 0x4]  ; the unit's class
0056c731  XOR EDX,EDX
0056c733  CMP EAX,ECX
0056c735  SETZ DL
0056c738  MOV EAX,EDX
0056c73a  RET
0056c73b  XOR EAX,EAX
0056c73d  RET
```

## The words it reads

The row shape — `0x23c` per row at `[0x744304]+0xb98`, count at `+0xba0` —
is the one skills.md "Skills.txt row readers" documents, shared with
`skill_row` (FUN_0045c4b0) and `skill_par1` (FUN_004c9460). The row's signed
charclass byte at +0xc is the byte `skill_charclass` (FUN_00645080) stores
through its out pointer. The unit's type word at +0 and class dword at +0x4
are the pair the allocator FUN_00620290 sets up (units.md "Unit allocation":
"unit +0 is set to type") and collision.md names ("the unit's own class,
unit +0x4"). The type gate sends a type-1 unit to the 0 answer.

## Caller

One call site (XrefsTo, measured 2026-12-17): `skill_point_check`
(FUN_00549490, PlrMsg.cpp) at 0x5494a5, which passes its unit (EDI) and the
skill id (ESI, already range-checked against the same count) and answers 3
at once when this returns 0; frontier-ring.md and skills.md list it as the
first of the server's three skill-point gates, before `FUN_006447d0` and
`FUN_00644920`.

## Oracle

`tools/emu/skill_charclass_match.py` presets the data-block pointer at
0x744304 to a scratch block aiming at a six-row scratch area, with the count
per case, and presets a scratch unit (type, class) or null. Each case calls
the entry and compares EAX against the model — the guard chain, then the
sign-extended byte against the class dword — plus the kept EBX/ESI/EDI
sentinels, EIP and the stack pointer. The fixed cases cover a match, a
mismatch, a nonzero type word, a class the charclass misses, a negative
charclass (0xff against -1), an id at the count, a null unit and a zero row
base. The mutation check plants seven model faults (`type_guard_dropped`,
`class_from_plus0`, `charclass_unsigned`, `count_off_by_one`,
`byte_offset_wrong`, `scale_wrong`, `inverted_result`); each is caught at the
default count and at `--count 1`.