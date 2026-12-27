# Hand-slot skill pick (`FUN_004c6de0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-23
(`python3 tools/gaps.py`): `004c6de0` (208 bytes, `SKILLS/SKILLS/Skills.cpp`, line 282 cited at
`docs/research/re/skills.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c6de0` | `hand_skill_pick` | 208 bytes (`0x004c6de0..0x004c6eaf`), the unit in EBX and one stack word, `RET 4`. When the pointed word reads nonzero it answers with that pointer having run nothing; otherwise both of the unit's hand slots are read, each answer dropped when it is not usable or resolves to `0x26`, both have to be ItemTypes row `0x2d`, and then a skill record's `+0x24` decides whether id 5 is picked. Verified by `tools/emu/hand_skill_pick.py --mutation-check` | not ported |

## The two hands (`0x004c6de0..0x004c6e54`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004c6de3..0x004c6de9` | `mov eax,[ebp+8]; cmp dword[eax],0; jnz +0xc1` | a nonzero word answers with that pointer and runs nothing |
| `0x004c6def..0x004c6e0a` | `push esi; mov esi,[ebx+0x60]; push edi; push 4; push esi; call FUN_0063bde0; mov edi,eax; test edi,edi; jz +0x17` | the unit's inventory, slot 4; a null answer skips this hand's tests and reads slot 5 |
| `0x004c6e02..0x004c6e17` | `call FUN_0062a4e0 / call FUN_0062b400; cmp eax,0x26` | an answer that fails `FUN_0062a4e0` **or** whose `FUN_0062b400` answers `0x26` is dropped (`xor edi,edi`); one of another class is kept |
| `0x004c6e19..0x004c6e3c` | the same three calls with slot 5 into ESI | the second hand, its tests only when its answer is not null |
| `0x004c6e3e..0x004c6e54` | `push 0x2d; push edi / push esi; call FUN_00629bb0` twice | both answers have to pass the ItemTypes test with row `0x2d`, right first, or the function leaves with EAX 0 |

## The record pick (`0x004c6e56..0x004c6eaf`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004c6e56..0x004c6e6b` | `push -1; xor edx,edx; mov ecx,ebx; call FUN_006439b0; push esi; call FUN_00644530; test eax,eax; jnz +0x2e` | the record for skill id 0 and its `+0x24`; a nonzero value takes the first branch |
| `0x004c6e9b..0x004c6eab` | `push 0; push esi; call FUN_00644620; push esi; push ebx; call FUN_00620210` | that record's field is cleared and it becomes the unit's current skill |
| `0x004c6e6d..0x004c6e98` | `mov ecx,[ebp+8]; mov dword[ecx],5; push 5; push esi; call FUN_00644620; push -1; mov edx,5; mov ecx,ebx; call FUN_006439b0; mov esi,eax; push esi; push ebx; call FUN_00620210` | the pointed word becomes 5, the id-0 record takes 5 too, and the **id-5** record becomes current |

The constants `0x26`, the ItemTypes row `0x2d` and the skill ids 0 and 5 were not traced past
this function; `FUN_00644620` sets a record's `+0x24` and `FUN_00644530` reads it back
(skills.md:3280), which is the only reading the branch rests on.

## Callers

Two sites, both tail calls at the head of a client command: `FUN_004c6eb0` (command 0x16) at
`0x004c6eca` and `FUN_004c6f40` (command 0x15) at `0x004c6f5f`, each after
`FUN_006235a0` answers nonzero for its first parameter. The commands reach them from
`FUN_00461250`, `FUN_00480930` and `FUN_004aff60` (collision.md:1338).

## Verification

```sh
cd tools/emu
.venv/bin/python hand_skill_pick.py --exe /path/to/game.exe --mutation-check
```

The oracle hooks the eight callees with the case's answers and compares that call log — name,
arguments, answer — against a sequence built from the same answers, then the word written back,
EAX (whatever the last call left), the caller's registers and the final stack.
Seven fixed cases plus random ones (40 at the default count); 15 mutations, each caught at the
default count and at `--count 1`.
