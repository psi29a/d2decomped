# FUN_00556240 — `item_rarity_dispatch`

The drop-level dispatcher of the item family around 0x556240: five stack words
(a game word, the two-word seed block and three pass-through dwords) and the
level in EDI; incoming ECX is not read, and carries the game word only into the
three helpers. The function ends `RET 0x14`. The three call sites `XrefsTo 0x556240` measured on 2026-12-19 are
two in FUN_00559a30 (the quest-reward item helper ported at
components/game/world/quests/act5.cpp:290, calls at 00559b21 and 00559bb0) and
one in item_drop_at (`d2d_item_drop_at` on the Ghidra label, 00559130, call at
005591ac); both callers clamp a monster level first — subtract one above 1, cap
at 64 — which is why the in-game levels stay inside the gate this function
draws. The helpers it dispatches to are cited elsewhere: rules.hpp line 235
names FUN_00555e70 and FUN_00555fb0 as the stand-base readers, and
items-lifecycle.md cites FUN_005560f0; this page does not trace past their
entries, so the reading below stays mechanical.

## The disassembly (0x556240..0x55635a)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x556240..0x556267 | frame; a flag byte at `0x8846f0` tested against 1: clear sets it and calls item_code_to_class(`"gld "`, the immediate `0x20646c67`), storing the answer at `0x8846ec` | one cached class for the process: gold, resolved through the string interner on the first call only |
| 0x55626e..0x55629b | a cached −1 reports line 380 and a cached 0 falls into line 383 through `TEST EAX,EAX`; both push the line, take assert_caller_address's answer (the return address into this function), report it with FUN_00408a60 beside the constant `0x6cc837` and enter the tail `PUSH -1` / `CALL 0x681e09`; a zero tail answer re-enters the line-383 site | the assert idiom event-handler-register.md reads at its block A: report through d2d_assert_caller_address, then the no-return tail — here answered with scripted values so the control flow after it becomes observable |
| 0x55629d..0x5562a7 | `CMP EDI,0x41` / `JLE`: level 65 still walks; above it reports line 384 into the same tail | the gate is signed and inclusive at 65, one higher than the callers' own clamp of 64 suggests |
| 0x5562a9..0x5562d9 | `ESI = 65 - level`; a decode of `level & 1` through AND/JNS/DEC/OR/INC lands on exactly that bit; `ECX = (level>>1) + 10 + (level & 1)`, `EBX = (level>>1) + ESI + 5`, the sum stored at `[EBP-4]`; then seed_roll_base(0x472280) is called with the seed block, base 0 and bound 100 | three level-shaped numbers: the first band's end esi, the second g, and t = g + ECX; the roll comes from the game's own LCG-style step (state words multiplied by `0x6ac690c5` plus the high word, remainder mod 100), which runs for real in the oracle |
| 0x5562e1..0x55630e | `roll < esi`: return `[0x8846ec]`, re-read from the global. Otherwise `CMP EAX,EBX` — the g comparison, with the saved EBX of the entry long overwritten by the LEA above — and below g calls FUN_00555e70 with ECX=arg1, EDX=the seed word's pointer argument, stack level + the two pass-through words | a low roll pays out the cached class; the next band calls the first helper, cleaning three stack words itself |
| 0x556311..0x55632e | `roll < t` (the stored sum) calls FUN_00555fb0 with the same shape | the middle band calls the second helper |
| 0x556331..0x55635a | `roll < 100` calls FUN_005560f0, which also takes the fifth stack word; at or above 100 reports line 442 into the tail (the bound makes this site unreachable in practice); each helper's answer is the function's answer | the last band and its over-cap report; each path returns the callee's EAX except the first band's re-read of the class global |

Three facts pin the model. First, the g comparison reads EBX *after* the entry
code overwrote it with `(level>>1)+(65-level)+5` — reading the constant 1 there
instead would move a whole band. Second, the parity term in t is `level & 1`:
the signed decode through DEC/OR/INC lands on exactly that bit for negative
levels too, which the oracle's negative-level case holds apart from the
arithmetic-shift behaviour of the halves. Third, the report sites share one
tail and re-enter the TEST after it, so a zero answer loops line 383 while a
nonzero one dispatches — including past a failed level gate, which is why the
level-66 case with an exhausted script stops on the script and not on a return.

## The oracle

`tools/emu/item_rarity_dispatch.py` replays the function under Unicorn against a
planted 32-byte state block (two words plus a sentinel tail), a fresh flag byte
and class global per case, and hooks: item_code_to_class answers a scripted
class; assert_caller_address hands back its caller's address for real shape;
FUN_00408a60 and FUN_00681e09 record their arguments and answer from scripts,
with nstack 0 because the real callees leave their words to the caller's
`ADD ESP`; the three helpers record ECX, EDX and their stack words and answer
distinct markers. seed_roll_base runs for real (the `real=` argument of the
harness), so each run compares its final state words against the model's mirror
of the multiply-add-carry step. Thirteen fixed cases cover the warm and fresh
cache paths, the −1 and 0 caches with looping tail answers, the level-65
boundary, the level-66 report cycle that stops only on script exhaustion, the
four bands at their exact edges for one odd level, a first-band edge one roll
below esi, and a negative level; `--count` adds random draws of the same pools.
Twelve planted model defects are each caught by that run at the default count
and at `--count 1`.

The idiom's line constants (380/383/384/442) follow the source-line convention
handler-tables-install.md reads elsewhere; which file they belong to was not
established here. The helper internals stay out of scope: stand-base readers per
rules.hpp line 235, and this page's claims cover the dispatch, the caching and
the report paths only.