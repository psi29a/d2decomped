# SOURCE: warp pick drop — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `00467000` (158 bytes, one caller) —
cursor-units.md:313 records "A warp dropped" (`FUN_00467000(unit, player y,
cursor x, y)`, EDX the player's screen x), collision.md:531 names
`FUN_00467000` as another user of the 500 ms the deadline `FUN_0044dad0`
sets ahead, frontier-ring.md:83 lists `get_7a0650` (`FUN_0044bf30`) with
this function as its caller, and cursor-units.md:353 notes d2d does not
model the stay-put. The queue item that brought it here is BK732. Re-check
with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x467000 0x4670a0 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00467000` | `warp_pick_drop` | 158 bytes, stdcall `RET 0x10`, five inputs: EAX the candidate unit, EDX the player's screen x, EDI the address of a flag word (a hidden fifth argument — the caller loads `0x7a6aa0` into it at `0x467c29`) and four stack words: the player's unit, the player's screen y, the cursor's x and the cursor's y. Gates in order: the unit non-null and of type 5; the select-box hit test `FUN_00463ee0` twice, once for the player's screen point (EDX x, stack y) and once for the cursor's (EDX the cursor x, stack the cursor y); the moving test `FUN_00622d00` over the player's unit; `get_7a0650` (`FUN_0044bf30`) set — a 0 answer at any gate returns 0. Then the click clock `DAT_007a048c` (`FUN_0044daa0`) is compared with the warp deadline `DAT_007a04c8` (`FUN_0044dac0`): under it, the deadline is stored 500 ms (`0x1f4`) ahead (`FUN_0044dad0`) and 1 is returned — the warp is dropped; at or over it, a set flag word returns 0 with nothing written, and a clear one runs the same deadline store, sets the flag word to 1 and returns 0 — the warp is kept once per room change. `XrefsTo 0x467000` on 2026-12-17 lists one call site, `0x467c30` in `FUN_00467ac0`. `tools/emu/warp_pick_drop.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_00467000` (`warp_pick_drop`)

158 bytes, `0x467000..0x46709d`, `55 8b ec 56 8b f0 85 f6 0f 84 89 00 00 00
83 3e 05 0f 85 80 00 00 00 8b 45 0c 50 8b ce e8 be ce ff ff 85 c0 74 71
8b 4d 14 8b 55 10 51 8b ce e8 ac ce ff ff …` (`DumpBytes 0x467000 0x4670a0
0x10 /tmp/bk732-b.txt`):

```
00467000  PUSH EBP
00467001  MOV EBP,ESP
00467003  PUSH ESI                       ; ESI passes through (popped on both exits)
00467004  MOV ESI,EAX                    ; ESI = the candidate unit
00467006  TEST ESI,ESI
00467008  JZ 0x00467097                  ; a null unit answers 0
0046700e  CMP dword ptr [ESI],0x5        ; the candidate must be a tile (type 5)
00467011  JNZ 0x00467097                 ; any other type answers 0, the unit itself is not dereferenced past this word
00467017  MOV EAX,dword ptr [EBP + 0xc]  ; the player's screen y
0046701a  PUSH EAX
0046701b  MOV ECX,ESI                    ; ECX = the unit
0046701d  CALL 0x00463ee0                ; hit test #1: EDX (the player's screen x, inherited) and the stack y against the unit's select box
00467022  TEST EAX,EAX
00467024  JZ 0x00467097                  ; the player's point outside the box: keep
00467026  MOV ECX,dword ptr [EBP + 0x14] ; the cursor's y
00467029  MOV EDX,dword ptr [EBP + 0x10] ; the cursor's x
0046702c  PUSH ECX
0046702d  MOV ECX,ESI
0046702f  CALL 0x00463ee0                ; hit test #2: the cursor's point against the same box
00467034  TEST EAX,EAX
00467036  JZ 0x00467097                  ; the cursor outside the box: keep
00467038  MOV EDX,dword ptr [EBP + 0x8]  ; the player's unit
0046703b  PUSH EDX
0046703c  CALL 0x00622d00                ; the moving test over the player (collision.md: mode 2, 3 or 6)
00467041  TEST EAX,EAX
00467043  JZ 0x00467097                  ; the player standing: keep
00467045  CALL 0x0044bf30                ; get_7a0650 (frontier-ring.md), called once the moving test passes
0046704a  TEST EAX,EAX
0046704c  JZ 0x00467097                  ; the flag clear: keep
0046704e  CALL 0x0044daa0                ; EAX = DAT_007a048c, the click clock
00467053  MOV ESI,EAX
00467055  CALL 0x0044dac0                ; EAX = DAT_007a04c8, the warp deadline
0046705a  CMP ESI,EAX
0046705c  JNC 0x0046707a                 ; clock >= deadline: the stay-put branch
0046705e  CALL 0x0044daa0                ; the clock, read again
00467063  MOV ECX,EAX
00467065  ADD ECX,0x1f4                  ; 500 ms ahead
0046706b  CALL 0x0044dad0                ; DAT_007a04c8 = ECX (collision.md: the warp click's 500 ms)
00467070  MOV EAX,0x1                    ; dropped
00467075  POP ESI
00467076  POP EBP
00467077  RET 0x10
0046707a  CMP dword ptr [EDI],0x0        ; the once-per-room-change flag behind EDI
0046707d  JNZ 0x00467097                 ; already used since the room change: keep, nothing written
0046707f  CALL 0x0044daa0                ; the clock, read again
00467084  MOV ECX,EAX
00467086  ADD ECX,0x1f4
0046708c  CALL 0x0044dad0                ; the same deadline store as the drop branch
00467091  MOV dword ptr [EDI],0x1        ; the flag set: the next click in this room drops
00467097  XOR EAX,EAX                    ; kept
00467099  POP ESI
0046709a  POP EBP
0046709b  RET 0x10                       ; pops the four stack words and the return address
```

The unit is dereferenced only for the type word at `[ESI]`; the two hit
tests read it through the helpers. `RET 0x10` leaves ESP at the entry ESP
plus the four bytes of the return address.

## The helpers

- `FUN_00463ee0` (the select-box hit test, `ret 4`): ECX the unit, EDX the
  point's x, the stack word the point's y. The unit must be type 5 (a fatal
  assertion `0x58b` otherwise). The box row comes from `FUN_00619620` over
  `FUN_00620bb0(unit)` — the LvlWarp select box cursor-units.md:265 ties to
  the hover text; a null row answers 0. Two offsets are added to the row's
  origin (types 2, 3 and 5 read `[[unit+0x2c]+0xc]` and `+0x10`, the others
  go through `FUN_006488c0` / `FUN_00648900`), `FUN_00643260` converts them
  to the screen, and the point must lie within `[row+4, row+4+row+0xc]` by x
  and `[row+8, row+8+row+0x10]` by y; inside answers 1.
- `FUN_00622d00` (the moving test, `ret 4`): the stack word is the unit.
  collision.md:918 records what each type answers: a player in mode 2, 3 or
  6, a monster in 2 or 0xf, a vulture in 8 or 9; an object 0, a missile
  asserts. Here the pushed word is the player.
- The clock accessors: `FUN_0044daa0` returns `DAT_007a048c`,
  `FUN_0044dac0` returns `DAT_007a04c8` and `FUN_0044dad0` stores ECX into
  `DAT_007a04c8` — three plain global moves, disassembled at
  `0x44daa0..0x44dad6` on 2026-12-17. `names.tsv` has no rows for them.

## Registers at the `RET`

EAX is 1 on the drop path and 0 on the rest. ECX is the incoming ECX on the
two early answers (null unit, wrong type) and the unit from `0x46701b` on
the paths after, except the two that run the deadline store, which leave
`clock + 0x1f4`. EDX is the incoming EDX until `0x467029`, the cursor's x
until `0x467038` and the player's unit from there on. EBX and EDI pass
through, ESI is saved and restored, EBP is restored; EDI still holds the
flag word's address, and the flag word itself is written only on the two
keep-with-store paths' counterpart — the drop path writes the deadline
global, not the flag.

## The caller

`XrefsTo 0x467000` on 2026-12-17 lists one call site, `00467c30 ->
00467000 [UNCONDITIONAL_CALL]` in `FUN_00467ac0`, the cursor pick walk
cursor-units.md:294 describes. The setup at `0x467c19..0x467c30`: EBX — the
player, from `client_playerno` (`FUN_00463dd0`, called at `0x467b2c`) — is
pushed first, then `[ebp-0x28]` (the player's screen y, `FUN_0045ae20` at
`0x467b72`), `[ebp-0x14]` and `[ebp-0x10]` (the cursor's x and y, written by
`FUN_00467130` at `0x467ae2`), with EDX loaded from `[ebp-0x2c]` (the
player's screen x, `FUN_0045adf0` at `0x467b68`) and `MOV EDI,0x7a6aa0` at
`0x467c29`. The same caller sets `DAT_007a6aa0` to 1 at `0x467b56` when the
player's room (`FUN_00620bb0`) differs from `DAT_007a6aa4` — the room change
that re-arms the flag — and gates its entry on `DAT_007a6a98` being 0
(zeroed by `clear_7a6a98`, `FUN_00466ff0`). A 1 answer at `0x467c35` jumps
to `0x467d4d`, skipping the candidate; the walk itself is cursor-units.md's.

## Reproducing

```
cd tools/emu && .venv/bin/python warp_pick_drop.py --exe /path/to/game.exe --mutation-check
```

40 cases and 30 planted defects, 9 of the cases fixed: the null unit, a
non-tile type, the drop path (clock under deadline, flag clear), each of the
four gate helpers answering 0 in turn (hit test #1, hit test #2, the moving
test, `get_7a0650`), the keep path with the clock at or over the deadline
and the flag clear, and the keep path with the flag set. The oracle hooks
the six helpers as recorders — each logs its address, the ECX and EDX at the
call and the stack words above the return address — and runs game.exe's own
code for the body, with the unit type and the flag word in scratch heap.
Runs on 2026-12-17: the default count answers `ok: 40 cases` with 30 mutants
caught, and `--count 1` answers `ok: 9 cases` with the 30 mutants caught.