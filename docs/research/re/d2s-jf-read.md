# FUN_0056ac10 — `d2s_jf_read`

The save's "jf" record reader in the PlrSave2.cpp load chain. ECX carries a
save context whose +0x70 word is the expansion gate — d2s-save-write.md:56
records the same gate admitting the "jf" writer `FUN_005699a0` and the "kf"
writer — and five stack words follow (`RET 0x14`): arg1 the unit the record
belongs to, arg2 a cell holding the cursor pointer, arg3 the buffer end, arg4
a record word forwarded onward and arg5 an optional error word. The name comes
from the tag it checks: hireling.md ("In the save") documents the layout "After
the corpse list, an expansion game (`+0x70`) writes 'jf'", and merc-ai.md:222
calls the block after the corpse list the save's "jf" list; the word this
function demands at the cursor is `0x666a` — "jf" little-endian, the same shape
as oldsave_stats' 0x6667 ("gf") and d2s_load_npc_flags' 0x7701. The sole
caller measured by XrefsTo 2026-12-27 is `0056b32d -> 0056ac10` inside
FUN_0056b180, the gold-on-load reader of d2s-header.md:50, which feeds it its
cursor cell and the unit `FUN_0056aa50` had just returned.

## The disassembly (0x56ac10..0x56acd7)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x56ac10..0x56ac27 | `PUSH EBP/EBX/EDI` / `MOV EBX,[EBP+0xc]` (arg2) / `MOV EDI,ECX` / `CMP dword ptr [EDI+0x70],0` → zero exits / `MOV ECX,[EBX]` | the gate: a closed +0x70 word answers 0 without touching the cursor cell; the holder's first word is the cursor pointer in every path |
| 0x56ac2a..0x56ac32 | `MOV EDX,[EBP+0x10]` (arg3, end) / `LEA EAX,[ECX+2]` / `CMP EAX,EDX` / `JA` exit | the cursor plus its two tag bytes must fit before the end; two bytes left exactly is admitted (the jump skips only the above case) |
| 0x56ac34..0x56ac50 | `CMP word ptr [ECX],0x666a` / mismatch: `[arg5] = 0x65`, answer 0x16 | the tag check: "jf" or error 22 with 101 (0x65) in the optional error cell |
| 0x56ac53..0x56ac5c | `MOV ESI,[EBP+8]` (arg1, unit) / the slot at `[EBP+0x10]` receives cursor + 2 / null unit jumps to the tail | the two tag bytes are skipped into the position slot; without a unit there is nothing to do but advance |
| 0x56ac5e..0x56ac96 | five pushes — `[EBP+0xc]`'s address, 0, arg4, end, the position slot's address — with `MOV EDX,ESI`, `MOV ECX,EDI`, the holder slot zeroed / `CALL FUN_0056a7e0` / failure: `[arg5] =` the word the reader stored in that slot, answer 0x16 | the continuation: `FUN_0056a7e0` (`RET 0x14`, the record reader the chain calls directly at 0x56b291) parses on from the skipped cursor and writes both the advanced position and an out value; a nonzero answer fails the whole read with that out value as the error word |
| 0x56ac99..0x56acac | `PUSH 0` / `PUSH 0` / `CALL FUN_0055df00` (ECX context, EDX unit; `RET 8`) / `PUSH 0` / `CALL FUN_0055f4f0` (the ItemMode stub, stubs.md) | the loader's per-unit follow-ups on the context |
| 0x56acb1..0x56accc | `MOV ECX,ESI` / `CALL FUN_005541b0` / nonzero skips to the tail; zero: `PUSH EAX` (the death result) / `PUSH ESI` / `CALL FUN_00625d10` / then `PUSH EAX`, `PUSH 6`, `PUSH ESI` / `CALL FUN_00627260` | the life restore: the death test (names.tsv's "not dead" evidence rows) on the unit; a living unit's maxhp (`unit_max_lifestat`, names.tsv — its `RET 4` consumes only the unit word, leaving the pushed death result below it) becomes stat 6's value in FUN_00627260, whose `RET 0x10` sweeps all four words including that leftover |
| 0x56accc..0x56acd7 | `MOV EDX,[EBP+0x10]` / `MOV [EBX],EDX` / answer 0 | the tail: the position slot goes back through arg2 and every reaching path answers 0 — the chain's error check (`TEST ESI,EAX` after the call at 0x56b332) only ever sees 0 or a fatal-shaped failure elsewhere |

There is no SEH frame or security cookie; the function itself never fires the
assert triple. A closed gate or fewer than two bytes left answers 0 and
changes neither the cursor nor the error cell; a wrong tag and the reader's
failure answer 0x16. The death test's own body reads
the unit's +0xc6 bit 0 and its type at +0/+0x10 (measured 2026-12-27), the
checks names.tsv's `unit_life_back` and `monster_mode_count` rows cite.

## What the oracle covers

`tools/emu/d2s_jf_read.py` (`# gaps-runs: 0056ac10`) plants the context, the
holder and error cells and a tagged buffer per case; all six helpers are hooked
as scripted black boxes. The record reader writes its planned position advance
and out value through the slots it receives, so those writes surface in the
holder and error cells afterwards and a wrong frame or hook depth cannot hide;
the death test answers a planned value and the stat pair logs the four words it
is called with, including the leftover death result. A pure Python model
recomputes the event log, the answer EAX, both cells' post-run words, EBX/EDI
restoration and ESP balance. Fixed cases cover all-good success with life
restored, the closed gate, a buffer too short, the exact-fit boundary, a wrong
tag with and without an error cell, a null unit, the reader failing with and
without an error cell and a dead-unit skip of the stat pair. Ten model-only
mutants — boundary off by one, tag compare neutered, wrong error word, skipped
bytes forgotten, null-unit write lost, failure storing the position, inverted
death gate, wrong stat id, swapped value words, dropped death word — each
diverge on a fixed case, so every one is caught at `--mutation-check`'s default
count and at `--count 1` (seeds 777 and 4242).