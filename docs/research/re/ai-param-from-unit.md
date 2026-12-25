# The AI path param getter, `FUN_005A6190`

One-line summary: the unit's path parameter word — `[[unit+0x14]+0x2c]` when the unit's tag
word is 1 (monster data) and its chain at `+0x14` is non-null, zero otherwise.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-23 with
`Disasm 0x5a6190 0x5a61e0` and `XrefsTo 0x5a6190` (two call sites). The oracle is
`tools/emu/ai_param_from_unit.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python ai_param_from_unit.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_005A6190` | `ai_param_from_unit` | Twenty-three bytes in ECX: null unit or a tag word (`[unit]`) other than 1 gives EAX=0; otherwise ECX becomes `[unit+0x14]` and, when that is non-null, EAX takes the word at `+0x2c`; plain `RET` | no counterpart (the AI lookup merc-ai.md and pet-ai.md name `GetAiParamFromUnit`) |

## Disassembly

```
005a6190  test ecx,ecx                ; the unit argument
005a6192  jz   0x5a61a4               ; null unit -> zero
005a6194  cmp  dword [ecx],1          ; its tag word must be 1 (monster data)
005a6197  jnz  0x5a61a4               ; anything else -> zero
005a6199  mov  ecx,[ecx + 0x14]       ; the unit's pPathParamOrName.pPathParam
005a619c  test ecx,ecx                ; null chain -> zero
005a619e  jz   0x5a61a4
005a61a0  mov  eax,[ecx + 0x2c]       ; the path param word itself
005a61a3  ret
005a61a4  xor  eax,eax
005a61a6  ret
```

Stock bytes: `85 c9 74 10 83 39 01 75 0b 8b 49 14 85 c9 74 04 8b 41 2c c3 33 c0 c3`
(read from the image on 2026-12-23). The shape matches `monster_superunique_index`
(`FUN_005a03a0`, names.tsv): a unit qualifies by `[unit] == 1` with its data chain read at
`+0x14`; only the word that comes off the chain differs (`+0x2c` versus the `+0x16`/`+0x26`
pair of the superunique getter).

## Call sites

XrefsTo (2026-12-23) lists two callers. The merc's follow move `FUN_005e3930` calls it at
`0x5e3ad5` for mode 1's "once" extra combat context; merc-ai.md documents that call feeding
`SetCombatAndMonStats` directly and describes the lookup as the unit's
`pUnitDataMonster->pPathParamOrName.pPathParam`, null unless the unit is a monster with path
data. The pet's follow `FUN_005e3ea0` calls it at `0x5e4201`; pet-ai.md records the same
getter for its mode 1 extra call. Both documents also note that `FUN_005de190` inlines this
lookup rather than calling it.

## The oracle

The oracle arms one fake unit per case on a bump allocation: a tag word at +0, the chain
pointer at +0x14 (null for the unarmed cases), a decoy pointer at +0x18 and decoy words
around the result slot at `+0xc` and `+0x14`, with the real result at `+0x2c`. Fixed cases
cover the success chain, a wrong tag with an armed chain, a null chain, a null unit and a tag
whose low byte is 1; random cases mix those fields. Sixteen planted model bugs are caught at
the default count and at `--count 1`: dropped or inverted tag gates, a byte-sized tag
compare, the two dropped null guards, three wrong offsets (a decoy pointer and two result
offsets point at decoys distinct from the real answer), a stale unit in ECX on success, EAX lost or cut to
its low byte, companion registers cleared, ESI clobbered with the answer and ESP one word
short or long. The model checks that the success path ends with ECX as the chain pointer
while the other exits leave it where the zeroing branch found it.