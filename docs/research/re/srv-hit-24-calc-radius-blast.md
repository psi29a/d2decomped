# FUN_005a9bf0 — `srv_hit_24_calc_radius_blast`

A pSrvHitFunc entry: table slot 24 of the 4-byte pointer table at 0x73c840 (the value 0x5a9bf0
occurs exactly once in the image, at 0x73c8a0; skills.md pins slots 1/12/16 to FUN_005a9a70 /
FUN_005aa730 / FUN_005aae10, so the numbering is the slot index). The body takes ECX (kept at
[ebp-0xc], passed on unmodified), EDX — the record whose +0 is a type word and whose +4 indexes
Missiles.txt — plus one stack word, and always answers 1 through RET 0x4.

Early bails with 1: a null record; a row index that is negative or at least the Missiles count
([tables]+0xb6c); a null owner answer from `FUN_00552fd0` (fastcall on EDX, bare RET); and a
getter skill answer outside the Skills range ([tables]+0xba0). Past those gates the body reads the
Missiles row's +0x4c word: when it is positive it stands in for the radius, otherwise the record's
skill (`FUN_0064a280`) and level (`FUN_0064a210`, both one stack word over the record) drive
`skill_calc_at(owner, calc1 word, skill, level)` on the Skills record word +0x138, and a result
below 1 is clamped to it.

The x/y window of T312/T359 then runs once (static path fields +0xc/+0x10 for types 2/4/5, else
`d2d_path_get_x/y` or 0 with no path). A 0x70-byte output record on the frame is zero-filled
through `FUN_00681ef0`, handed to the hit builder `FUN_005a89a0` (ECX kept word, EDX owner, stack
record/word/out), receives the row's +0xa8 dword and +0xac word OR'd into its words 0 and 1, and
goes to the area walk `FUN_0056bad0` — whose RET 0x14 pops five stack words — as (x, y, radius,
&record, 0) with EDX on the record and ECX on the kept word.

## The disassembly (0x5a9bf0..0x5a9d6e, RET 0x4)

| Address  | Instruction                                            | Role                                                        |
|----------|--------------------------------------------------------|-------------------------------------------------------------|
| 0x5a9c13 | `mov edx,[0x744304]; imul eax,id*0x1a4; add`          | the Missiles row of [+4]; the count at +0xb6c gates it      |
| 0x5a9c40 | `call FUN_00552fd0` with EDX on the record            | the owner lookup; null answers bail                        |
| 0x5a9c51 | `mov ebx,[row+0x4c]; test/jg`                         | a positive word stands in for the radius and skips the calc |
| 0x5a9c59 | `call FUN_0064a280`; 0x5a9c61 `call FUN_0064a210`     | skill then level over the record, both stack words         |
| 0x5a9ca1 | `call FUN_00646ca0`                                   | skill_calc_at(owner, calc1 word at record +0x138, …); ret 0x10 |
| 0x5a9cad | `mov ebx,1`                                           | the clamp: results below 1 become 1                        |
| 0x5a9ccb | `call d2d_path_get_x`; 0x5a9cfd get_y                 | the one-shot window; static types read +0xc/+0x10          |
| 0x5a9d18 | `call FUN_00681ef0` with pushes {&rec, 0, 0x70}       | zero-fill of the output record; caller adds 0xc            |
| 0x5a9d31 | `call FUN_005a89a0`                                   | hit builder: ECX kept word, EDX owner, three stack words   |
| 0x5a9d3f | `or [ebp-0x80],[row+0xa8]`; 0x5a9d4c the word merge    | row flags OR'd into the record's words 0 and 1             |
| 0x5a9d5e | `call FUN_0056bad0`                                   | area walk: five stack words (x, y, radius, rec, 0) + EDX   |

## The oracle

`tools/emu/srv_hit_24_calc_radius_blast.py` builds a fake record (+0 type, +4 row index, +0x2c
path), path (+0xc/+0x10 fields) and owner struct plus one fake data-table struct that feeds both
lookups (bases and counts written at the offsets the body reads). Nine callees are hooked: the
owner lookup (nstack 0 — bare RET, scripted answer), `FUN_0064a280`/`FUN_0064a210` (nstack 1, the
record checked on each), `skill_calc_at` (nstack 4 per bolt_pick.py; the four stack words are
compared against the case), the fill thunk (nstack 0 — its stub zero-fills in Python so the OR'd
words stay observable), the builder (nstack 3, stack args checked) and `FUN_0056bad0` (nstack 5 —
the x/y slots it pops top-down are recorded with both OR'd words read back from the record). It
compares the event sequence and the constant return over 15 cases: a static-type calc-path case
first, then types (2, 5, 0, 1, 3, 6) × path presence (helper types also run with no path), plus a
row-word skip, an out-of-range skill answer, the signed index bail and a null record. The mutants
`static-window-off`, `calc-clamp-off`, `blast-axis-swapped`, `or-flags-swapped` and
`center-regs-swapped` are each caught at the default count and at `--count 1`: case 0's negative
calc answer, distinct axes and asymmetric row words distinguish the five.

Cross-references: the window matches T312/T359 (`docs/research/re/unit-pair-spot-stamp.md`), the
area walk is traced in area_damage_walk.py (positional order cx, cy, radius, record, aurafilter;
aurafilter 0 defaults to 0x8583 inside it), and skill/level getters match missiles.md.