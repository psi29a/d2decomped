# FUN_005a3490 — `unit_stat_cardinal_placements`

A fastcall on ECX (kept across the body), EDX (unit) and two stack words the body does not read,
with no caller found in the binary. It zeroes a 92-byte request on its frame through the fill
thunk at `FUN_00681ef0` (bare RET; the caller adds 0xc), writes the header words {0x21, unit},
picks the unit's x/y with the type window of T312/T330/T354 (static path fields +0xc/+0x10 for
types 2/4/5, else `d2d_path_get_x/y` or 0 with no path; types above 5 fall to the helpers) and
reads stat id 12 once through `FUN_00625480` (`unit_stat_value`, names.tsv). The stat answer is
OR'd with -1 at 0x5a352b — so whichever way it answered, the two offset slots that use it end up
-1 (measured with a non-zero answer) — and lands raw in request word 12.

Four rounds then run: each picks one cardinal offset pair off the frame's init table at
[ebp-0x1c]/[ebp-0x28] ((0,-1), (+1,0), (0,+1), (-1,0) — the OR'd word fills the r0 y-slot and
the r3 x-slot), adds it to the unit coordinates stored in request words 5/6, and calls
`FUN_0059fa30` (the missile maker of missiles.md: fastcall ECX/EDX, params read from EDX) twice
per round — once with data word 22 = 0 and once with 1. The body drops the maker's answer; the
counter at [ebp-0x4] steps by four per round, exits at 16 and comes back as EAX through RET 0x8.

## The disassembly (0x5a3490..0x5a3607, RET 0x8)

| Address  | Instruction                                            | Role                                                        |
|----------|--------------------------------------------------------|-------------------------------------------------------------|
| 0x5a34b0 | `call FUN_00681ef0` with pushes {&request, 0, 0x5c}    | the fill thunk zeroes request words 0..21 before anything writes |
| 0x5a34bd/0x5a34c7 | `mov [ebp-0x88],0x21; mov [ebp-0x84],EDI`   | the header: flags word and the unit pointer                 |
| 0x5a34e1 | `call d2d_path_get_x`; 0x5a34ec reads path +0xc        | x from the helper or the static field; no path gives 0       |
| 0x5a350e | `call d2d_path_get_y`; 0x5a3519 reads path +0x10       | y likewise, same window                                      |
| 0x5a3526 | `call FUN_00625480` with pushes (unit, 0xc, 0)         | the stat read; ret imm 12; result to [ebp-0x58]             |
| 0x5a352b | `or ecx,-1`                                            | makes the r0 y-slot / r3 x-slot -1 for any stat answer      |
| 0x5a3546..0x5a355b | eight stores of {0, 1, ECX}               | the offset init table at [ebp-0x2c]/[ebp-0x1c]              |
| 0x5a3584/0x5a35ac | `call` get_x / get_y per round top                 | helper types recompute the pair each round                  |
| 0x5a35bd..0x5a35c7 | `mov eax,[ebp+esi-0x1c]; add ebx,eax`      | reads the slot pair for this round and adds x/y             |
| 0x5a35e2 | `call FUN_0059fa30`                                    | ECX = saved argument, EDX = &request; two per round          |
| 0x5a35ef..0x5a35fb | counter += 4, exits at 16                         | the only loop control; no break path exists                 |

The static branch reads path +0xc with no null check, so the case list keeps a valid path for
types 2/4/5. The round body runs once and the two maker calls differ only in data word 22 — the
slot pair is selected by [ebp-0x4] at the loop top, not per maker call.

## The oracle

`tools/emu/unit_stat_cardinal_placements.py` builds a fake unit (type word at +0, path pointer at
+0x2c) and path (+0xc/+0x10 fields) struct and hooks the five callees: the fill thunk with nstack 0
(its stub performs the zero-fill in Python so later writes stay observable), `d2d_path_get_x/y`
(nstack 1 — scripted since the real bodies raise on a null path), `unit_stat_value` (nstack 3,
scripted answer; the hook checks it receives (unit, 12, 0)) and `FUN_0059fa30` (nstack 0; records
the request words at +0x0/+0x4/+0x10..+0x30/+0x54/+0x58 read back relative to EDX, plus the ECX
argument). It compares the event sequence — fill, window helpers, stat, then per round the helpers
and both maker calls with their full request words — and the returned 16 over 21 cases: a static
case first, then types (2, 5, 0, 1, 3, 6) × path presence (helpers only for null-path types, two
scripted stat answers). The mutants `orval-from-stat`, `offset-rotation`, `row-word-dropped`,
`data-pair-swapped` and `window-as-helper` are each caught at the default count and at
`--count 1`: case 0's static-type bases and non-zero stat answer distinguish the five.

Cross-references: the type window matches T312/T330/T354; the maker params match missiles.md
("Making it — FUN_0059fa30"); `unit_stat_value` is described in names.tsv (its row for 0x625480).