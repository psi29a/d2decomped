# FUN_004dbd30 — `unit_shadow_layer_count`

lighting.md:584 lists this under "Nothing to port" (a replaced.tsv row):
"how many of a unit's layers have a cel, for the shadow draw to go on; the
lowest bottom it also works out is not used by either caller in the dump".
The function takes the unit in ECX and the layer list in EDX plus four stack
words (`RET 0x10`); both callers pass a zeroed max out-pointer as stack word
2. XrefsTo 2026-12-27: FUN_00471bd0 at 0x471e08 and FUN_00471620 at 0x471953,
each pushing the unit register, the zeroed word and two pass-through words.

## The disassembly (0x4dbd30..0x4dbe18)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4dbd30..0x4dbd48 | save ESI/EDI, `[EBP-0xc] = EDX`, `EDI = ECX`, counters zeroed / `[EDX] <= 0`: jump to the epilogue | the layer count is the byte at [EDX]; an empty list answers 0 without touching anything else. The incoming ECX is only ever saved and restored |
| 0x4dbd50..0x4dbd5a | `MOVZX EBX, byte ptr [ESI + base]` / `CMP EBX,0x10` / at or above: the fatal path | base is stack word 1; a layer byte of 0x10 or more is fatal on line 0x59d (PUSH 0x59d / FUN_00408090 / FUN_00408a60 with the string at 0x6cc837 / exit(-1)) |
| 0x4dbd60..0x4dbd92 | memset a 0x48-byte struct; `[S+0] = stack word 4`, byte `S+5` = the layer byte, `S+0x34 = 0`, `[S+0x40] = stack word 3`; push a pointer at S+0x48; `CALL FUN_004db7b0` with EDX the unit and EAX `-1` | cof_build_params (names.tsv 004db7b0, engine_cof_params.py) fills the record the cel loader works from; its one stack word is the item-class out pointer at S+0x48 (`RET 4`) |
| 0x4dbd97..0x4dbdb1 | zero answer: skip / else `CALL FUN_006001f0(S, 0, 1)`; zero answer or a zero word at `S+0x3c`: skip | the cel parse (three stack words, cited_core.py) leaves its result word at S+0x3c |
| 0x4dbdb3..0x4dbdd7 | `CALL FUN_00601950` on that word (`RET 4`, the cel's offset_y, cels.md:15), minus `FUN_0045afd0()` (plain RET), plus `FUN_006206b0(edi)` (`RET 4`, the unit's screen y); the signed sum beats the word at stack word 2 and is stored there; count += 1 | the height race every lit cel runs; only a strictly greater sum is kept |
| 0x4dbdda..0x4dbdf7 | advance, `POP EBX/EDI/ESI`, `MOV ESP,EBP`, `RET 0x10` | the count comes back in EAX on every path that returns |

## What the oracle covers

`tools/emu/unit_shadow_layer_count.py` (`# gaps-runs: 004dbd30`) runs the
stock code with its five helpers and the fatal triple hooked as scripted black
boxes; each hook logs its registers or stack words and answers a planned
value, and the parse hook writes a planned word into S+0x3c so the offset_y
read is observable. A pure Python model recomputes the event log, EAX (the
count), the final max word, the ESI/EDI/EBX sentinels and ESP; the fatal cases
expect the assert line word and no return. Fixed cases cover the empty list,
each skip stage, a negative sum against a positive max word, several layers
mixing skips with hits, the 0x0f/0x10 boundary and a fatal mid-walk. Ten
model-only mutants — a fatal layer skipped, the cof mode expected as 0, the
two pass-through words swapped, a parse-failing layer counted, a zero cell
word ignored, a wrong offset_y argument, a wrong screen-y argument, an
unsigned max compare, a hit that updates the max without counting and the cel
parse's two flags swapped — each
diverge on a fixed case, so every one is caught at `--mutation-check`'s
default count and at `--count 1` (seeds 777 and 4242).