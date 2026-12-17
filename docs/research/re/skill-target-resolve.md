# SOURCE: skill target resolve — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `005da490` (168 bytes) — source column SKILLS,
`SKILLS/?` line 292, cited at monster-ai.md:779 and skills.md:653.
skills.md:653 lists it among the Leap Attack's Do 78 events ("take off
(0x100: FUN_005da120 / 005da490), land, strike (0x200: FUN_005da660:
toht, knockback …)") and monster-ai.md:779 the same flag line. The queue
item that brought it here is BK735. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x5da490 0x5da538 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005da490` | `skill_target_resolve` | 168 bytes, `RET 8`, two stack words (`[ebp+8]` and `[ebp+0xc]`), the skill record in EBX, the callee-saved word the callers load. A null record answers 0 at once, without the ESI/EDI pushes. Otherwise the body tries three candidate sources in order, stopping at the first that answers: the unit cast at (`FUN_00553540`, skills.md:1884), kept when the reach test (`FUN_00622c40` with word two, the unit and 0; skills.md:488 "out of reach returns 0") answers nonzero; the record's stored target when its +0x20 word is other than 6 — `FUN_00552f60` looks it up by its id (skills.md:772), 6 being the no-target sentinel (skills.md:663 "stores the target type/id, or 6/0 when there is none"); failing both, the pick: the radius from `FUN_0056e510` (word two; skills.md:598 "the weapon's range + 4") and `FUN_0056bd10` (word one, word two, then 0, 0, the radius, `0x20003`, -1, 0; skills.md:470 "one found by FUN_0056bd10, flags 0x20003"). A found unit is stored — `skill_set_20` takes `[unit]` into +0x20, `skill_set_24` takes `[unit+0xc]` into +0x24 — and is the answer; with none found, +0x20 is set to 6 and the answer is 0. `XrefsTo 0x5da490` on 2026-12-17 lists two call sites, `0x5da6ab` in `FUN_005da660` and `0x5da81a` in `FUN_005da7e0`. `tools/emu/skill_target_resolve.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_005da490` (`skill_target_resolve`)

168 bytes, `0x5da490..0x5da537`, `55 8b ec 85 db 75 06 33 c0 5d c2 08 00
8b 45 08 56 57 8b 7d 0c 57 50 e8 94 90 f7 ff 8b f0 85 f6 74 0f 6a 00 56 57
e8 85 87 04 00 85 c0 75 4e 33 f6 53 e8 39 a0 06 00 53 8b f8 e8 61 a0 06 00
83 ff 06 74 0d 8b 4d 08 50 8b d7 e8 81 8a f7 ff 8b …` (read from the PE
image at the file offset of `0x5da490`, 2026-12-17):

```
005da490  PUSH EBP
005da491  MOV EBP,ESP
005da493  TEST EBX,EBX                    ; EBX is the skill record, the caller's callee-saved word
005da495  JNZ 0x005da49d
005da497  XOR EAX,EAX                    ; null record: the answer is 0
005da499  POP EBP
005da49a  RET 0x8                        ; the callee pops its two words; this path pushes no ESI/EDI
005da49d  MOV EAX,dword ptr [EBP + 0x8]  ; EAX = stack word one
005da4a0  PUSH ESI
005da4a1  PUSH EDI
005da4a2  MOV EDI,dword ptr [EBP + 0xc]  ; EDI = stack word two
005da4a5  PUSH EDI
005da4a6  PUSH EAX                       ; words: one, two
005da4a7  CALL 0x00553540                ; the unit cast at (skills.md:1884)
005da4ac  MOV ESI,EAX
005da4ae  TEST ESI,ESI
005da4b0  JZ 0x005da4c1                  ; none: skip the reach test
005da4b2  PUSH 0x0
005da4b4  PUSH ESI
005da4b5  PUSH EDI                       ; words: two, the unit, 0
005da4b6  CALL 0x00622c40                ; the reach test (skills.md:488: out of reach returns 0)
005da4bb  TEST EAX,EAX
005da4bd  JNZ 0x005da50d                 ; in reach: the unit is kept
005da4bf  XOR ESI,ESI                    ; out of reach: no candidate
005da4c1  PUSH EBX
005da4c2  CALL 0x00644500                ; skill_get_20 (names.tsv): +0x20, the target type/id
005da4c7  PUSH EBX
005da4c8  MOV EDI,EAX                    ; EDI = +0x20
005da4ca  CALL 0x00644530                ; skill_get_24 (names.tsv): +0x24
005da4cf  CMP EDI,0x6                    ; 6: the no-target sentinel (skills.md:663)
005da4d2  JZ 0x005da4e1                  ; nothing stored: skip the id lookup
005da4d4  MOV ECX,dword ptr [EBP + 0x8]  ; ECX = stack word one
005da4d7  PUSH EAX                       ; the +0x24 word
005da4d8  MOV EDX,EDI                    ; EDX = the id
005da4da  CALL 0x00552f60                ; the lookup by id (skills.md:772)
005da4df  MOV ESI,EAX
005da4e1  TEST ESI,ESI
005da4e3  JNZ 0x005da50d                 ; found: the unit is kept
005da4e5  MOV ESI,dword ptr [EBP + 0xc]  ; ESI = stack word two
005da4e8  MOV ECX,ESI
005da4ea  CALL 0x0056e510                ; the radius (skills.md:598: the weapon's range + 4)
005da4ef  MOV ECX,dword ptr [EBP + 0x8]  ; ECX = stack word one
005da4f2  PUSH 0x0
005da4f4  PUSH -0x1
005da4f6  PUSH 0x20003                   ; the melee pick flags (skills.md:470/609)
005da4fb  PUSH EAX                       ; the radius
005da4fc  PUSH 0x0
005da4fe  PUSH 0x0
005da500  MOV EDX,ESI                    ; EDX = stack word two
005da502  CALL 0x0056bd10                ; the pick (skills.md:609)
005da507  MOV ESI,EAX
005da509  TEST ESI,ESI
005da50b  JZ 0x005da528                  ; nothing found: the fallback
005da50d  MOV EAX,dword ptr [ESI]        ; the found unit's +0 word
005da50f  PUSH EAX
005da510  PUSH EBX
005da511  CALL 0x006445e0                ; skill_set_20: +0x20 = [unit]
005da516  MOV EAX,dword ptr [ESI + 0xc]  ; the found unit's +0xc word
005da519  PUSH EAX
005da51a  PUSH EBX
005da51b  CALL 0x00644620                ; skill_set_24: +0x24 = [unit+0xc]
005da520  POP EDI
005da521  MOV EAX,ESI                    ; the answer: the found unit
005da523  POP ESI
005da524  POP EBP
005da525  RET 0x8
005da528  PUSH 0x6                       ; the fallback: the sentinel 6
005da52a  PUSH EBX
005da52b  CALL 0x006445e0                ; skill_set_20: +0x20 = 6
005da530  POP EDI
005da531  MOV EAX,ESI                    ; ESI is 0 here (the pick answered 0)
005da533  POP ESI
005da534  POP EBP
005da535  RET 0x8
```

The stack balances on both tails: each setter's two pushes are popped by the
callee (`RET 8`), the ESI/EDI pushes come back on the pops, and the `RET 8`
removes this function's two words, so ESP lands on the entry value.

## Helpers

- The unit cast at (`FUN_00553540`, no names.tsv row): takes the two words
  as stack arguments. skills.md:1884 and 2115 read it as "the unit cast at",
  skills.md:660 as the Charge's path target ("Its target is
  `FUN_00553540`'s path target"); names.tsv's `skill_target_flag` (`0056c2d0`)
  uses it as "FUN_00553540(ECX, EDX) none gives 0".
- The reach test (`FUN_00622c40`, no names.tsv row): skills.md:488 reads it
  as `FUN_00622c40(caster, target, 0)`, "out of reach returns 0";
  skills.md:601 details it as `FUN_00641530` within the range + 1 and a clear
  line, mask `0x804`, classes `0x102`/`0x105` within the range + 8. Here the
  words are word two, the unit and 0.
- The id lookup (`FUN_00552f60`, no names.tsv row): names.tsv's
  `unit_walk_to_checked` (`00548f80`) reads it as "FUN_00552f60(game, type,
  id) finds the unit (miss -> 1)" and `client_player_unit` (`00537860`)
  revalidates through it. The call here carries ECX = stack word one, EDX =
  the +0x20 word and the +0x24 word on the stack; skills.md:772 has it
  finding (or no longer finding) a target by its id.
- The radius (`FUN_0056e510`, no names.tsv row): skills.md:598: "The melee
  skills pass 0x20003 and FUN_0056e510's radius: the weapon's range + 4".
  Here ECX is stack word two.
- The pick (`FUN_0056bd10`, no names.tsv row): skills.md:609: "picks one
  (callback 0x56bcd0), handed the last target's unit id: the unit with the
  next higher id, else the lowest id (round the ring)"; skills.md:470 has
  Zeal's target as "one found by FUN_0056bd10, flags 0x20003". The six stack
  words here: 0, 0, the radius, `0x20003`, -1, 0.
- The four accessors, which the oracle runs as game.exe's own code:
  `skill_get_20stdcall` (`FUN_00644500`), `skill_get_24stdcall`
  (`FUN_00644530`), `skill_set_20stdcall` (`FUN_006445e0`) and
  `skill_set_24stdcall` (`FUN_00644620`) — the names.tsv rows read +0x20
  and +0x24 with the null-record asserts at lines `0xa64`/`0xa6d`/
  `0xa88`/`0xa91`. The setters store ECX, which is why ECX at the `RET`
  carries the last stored word.

## Globals

The function touches no globals of its own: the words come from the stack and
EBX, and the five helpers carry the state (the unit list, the record tables)
behind their addresses.

## Registers at the `RET`

EAX is the found unit on the three success paths (the cast-at unit, the
id-found unit, the pick unit) and 0 on the null record and the fallback. ECX
is the incoming ECX on the null record; on the other paths it is the last
store's value — `[unit+0xc]` on the success paths (`skill_set_24` loads ECX
at `0x644649`) and 6 on the fallback (`skill_set_20` loads ECX with the
pushed 6 at `0x644609`). EDX is what the calls leave: the incoming EDX when
the cast-at unit is kept (the body writes no EDX on that path), the +0x20
word from `0x5da4d8` after the id lookup, and stack word two from `0x5da500`
on the pick path and the fallback; the oracle's recorder stubs change only
EAX/ESP, so these residuals are what the runs show, while the five helpers'
own bodies may move EDX further. EBX comes back as the record (0 with the
null record); ESI and EDI as they went in (the pushes at `0x5da4a0`/`0x5da4a1`
are popped on both tails, and the null-record path pushes neither); EBP is
untouched; ESP lands on the entry value.

## The callers

`XrefsTo 0x5da490` on 2026-12-17 lists two sites: `005da6ab -> 005da490` in
`FUN_005da660` and `005da81a -> 005da490` in `FUN_005da7e0`. skills.md:653
ties both to the Leap Attack: Do 78 (`FUN_005da7e0`) runs per event by flags
— "take off (0x100: FUN_005da120 / 005da490), land, strike (0x200:
FUN_005da660: toht, knockback, …)" — and monster-ai.md:779 lists the same
lines.

In `FUN_005da7e0` (window `0x5da7e0..0x5da830`, read 2026-12-17): EDI is
EDX at entry, ESI is ECX; `FUN_006439f0` (ECX = EDI) fills EBX, and
`FUN_006446a0` on that record is tested with `0x100` at `0x5da800` — the
take-off flag. On the flag, `FUN_005da120` (EAX = EDI; the stack the record
and ESI) answers the take-off path (skills.md:653 pairs the two); a nonzero
answer reaches the call at `0x5da81a` with stack word one ESI (ECX at entry),
word two EDI (EDX at entry) and EBX the `FUN_006439f0` result.

In `FUN_005da660` (window `0x5da660..0x5da6c0`, read 2026-12-17): EAX at
entry becomes ESI, and EDX (`[ebp+0xc]`) is a skill id — checked below the
count at `[0x744304]+0xba0`, indexing the record array at `[0x744304]+0xb98`
with the `0x23c` stride, a slot resolving to 0 exiting. `FUN_006439f0` (ECX
= ESI) then fills EBX, a zero answer exiting; otherwise the call at
`0x5da6ab` carries stack word one = its own `[ebp+8]`, word two = ESI (the
entry EAX) and EBX the `FUN_006439f0` result, and a null answer exits early
at `0x5da6b4`.

## Reproducing

```
cd tools/emu && .venv/bin/python skill_target_resolve.py --exe /path/to/game.exe --mutation-check
```

40 cases and 37 planted defects, 9 of the cases fixed: the null record, the
cast-at unit kept through the reach test, the unit found by its id, the unit
from the pick with +0x20 the sentinel, the fallback after the reach failure
and both misses, a cast-at answer read as null, the pick after an id miss,
the fallback without an id call, and the reach failure into the pick path.
The oracle hooks the five helpers as recorders — each logs its address, the
ECX/EDX at the call and the stack words above the return address — and runs
game.exe's own code for the body and the four accessors, with the record and
the three candidate units in scratch heap (the sentinel words at +0 and +0xc
are the words the success stores read). Runs on 2026-12-17: the default
count answers `ok: 40 cases` with 37 mutants caught, and `--count 1` answers
`ok: 9 cases` with the 37 mutants caught.