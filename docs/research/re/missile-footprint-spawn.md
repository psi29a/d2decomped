# SOURCE: missile footprint spawn — game.exe 1.14d

Row `004d2520` (228 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): module `UNIT`, file column
`UNIT/Missile.cpp`, two callers, 12 callees, one ported caller. The cites are
missiles.md:1663 (the row itself), missiles.md:1656 (the re-check list),
missiles.md:1664 (the `FUN_004d2610` row) and missiles.md:1728 (the
`missile_period_spawn` row, which names this function); the queue item that
brought it here is BK749, which lists UNIT/Missile.cpp. The oracle is
`tools/emu/missile_footprint_spawn.py`. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4d2520 0x4d2604 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004d2520` | `missile_footprint_spawn` | 228 bytes, EAX the seed object, EDI y, one stack word x, `RET 4`. The five pushes at `0x4d2527..0x4d2532` straddle two callees: `FUN_00620bb0` (`unit_roomtype`) takes the unit alone and `RET 4`s, then `FUN_0064d9b0` takes the room answer, x, y, the case 3 and the mask 1 and `RET 0x14`s — five words, the case at `[EBP+0x14]`; case 3 is the rect footprint `FUN_0064d4a0`, which builds {x - 1, y - 1, x + 1, y + 1} inclusive (missiles.md:792, :795). `TEST AX,AX` at `0x4d253e` gates on the low 16 bits: a hit answers early with the collision word. The spawn path zeroes a `0x5c` scratch (`FUN_00681ef0`, cdecl, the caller cleans `0xc`), stores the flags `0x2001` and the owner (`FUN_004639d0`, ECX the unit, plain `RET`), steps the seed pair at `+0x20`/`+0x24` (low × `0x6ac690c5` + high, then the magic `0xaaaaaaab` remainder % 3) and picks the missile id `0x27b` + rem. The skill (`FUN_0064a280`) and the level (`FUN_0064a210`, `missile_get_c`) come from the seed object and the start x / y from the arguments, into the block `collision.md:3990` lays out. `FUN_004cd540` (the maker, ECX the block) answers the missile; a null one answers 0, otherwise the init runs: position (0, 0, 250), velocity (0, 0, -10, shift 1), the words `+0xe` / `+0x10` set to 25 and `+0x4c` set to `0x80`, and the last setter's answer is the return. `XrefsTo 0x4d2520` on 2026-12-18 lists two call sites, `FUN_004d2610` at 0x4d274b and `FUN_004d7930` at 0x4d7d56. `tools/emu/missile_footprint_spawn.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md). The name
follows the family: `missile_period_spawn` (`FUN_004d7930`, names.tsv:1351)
is the frame callback that calls it, and the footprint is the rect
{x - 1, y - 1, x + 1, y + 1} missiles.md:795 gives for the Size-3 case of
`FUN_0064d9b0`.

## `FUN_004d2520` (`missile_footprint_spawn`)

228 bytes per the gaps row, `0x4d2520..0x4d2603`. Head bytes
`55 8b ec 83 ec 5c 56 6a 01 6a 03 8b f0 8b 45 08 57 50 56 e8 78 e6 14 00
50 e8 72 b4 17 00 66 85` (read from the PE image at the file offset of
`0x4d2520`, 2026-12-18):

```
004d2527  PUSH 0x1 / PUSH 0x3 / MOV ESI,EAX / MOV EAX,[EBP+0x8]
          PUSH EDI / PUSH EAX / PUSH ESI
004d2533  CALL 0x620bb0                   ; unit_roomtype(unit): RET 4
004d2538  PUSH EAX                       ; the room answer
004d2539  CALL 0x64d9b0                   ; room, x, y, 3, 1: RET 0x14
004d253e  TEST AX,AX / JNZ 0x4d25fd      ; the low half nonzero: the hit answers
004d2547  PUSH EBX / PUSH 0x5c / PUSH 0 / PUSH &[EBP-0x5c] / CALL 0x681ef0
004d2555  ADD ESP,0xc                    ; the 0x5c scratch, cdecl
004d255a  MOV [EBP-0x5c],0x2001          ; the flags word
004d2561  CALL 0x4639d0                  ; ECX the unit: the owner -> +0x4
004d2569..004d257e ; the seed pair: low * 0x6ac690c5 + high, high back with the carry
004d2581..004d2592 ; the magic 0xaaaaaaab, the remainder % 3, the id 0x27b + rem
004d259c  CALL 0x64a280                  ; the skill -> block + 0x2c
004d25a5  CALL 0x64a210                  ; the level -> block + 0x30
004d25b9  CALL 0x4cd540                  ; the maker, ECX the block
004d25c0  TEST ESI,ESI / JZ 0x4d25fd     ; a null missile: 0
004d25cf  CALL 0x4da1d0                  ; position (0, 0, 250)
004d25dd  CALL 0x4da200                  ; velocity (0, 0, -10, shift 1)
004d25e5  CALL 0x64a2b0                  ; +0xe, 25
004d25ed  CALL 0x64a330                  ; +0x10, 25
004d25f8  CALL 0x64a690                  ; +0x4c, 0x80; its answer is the return
004d25fd  POP ESI / MOV ESP,EBP / POP EBP / RET 0x4
```

The five pushes straddle the two callees, and the stack balance proves the
split: `POP EBX` at `0x4d25c2` and `POP ESI` at `0x4d25fd` land only if each
callee pops its own words — `FUN_00620bb0` `RET 4` over the unit (the row at
names.tsv:3143, which documents the null-unit assert id 0x896 that this
function cannot reach), and `FUN_0064d9b0` `RET 0x14` over the room answer,
x, y, the case and the mask. In `FUN_0064d9b0` the case rides `[EBP+0x14]`
and case 3 dispatches to `FUN_0064d4a0` with the room, x, y and the mask;
missiles.md:792 names case 3 "a rect" and :795 gives the rect as
{x - 1, y - 1, x + 1, y + 1} inclusive. The gate at `0x4d253e` tests `AX`,
the low 16 bits of the answer: a hit — a nonzero half — answers with the
collision word, and a zero half runs on.

The block is the layout collision.md:3990-3996 gives for `FUN_004cd540`:
`+0` flags (`0x2001`), `+4` owner, `+8` missile, `+0x10` id, `+0x14` /
`+0x18` start x / y, `+0x2c` skill, `+0x30` level; collision.md:3998 pairs
the skill getter `FUN_0064a280` with the level getter `FUN_0064a210` for
exactly this block. The owner accessor is the plain-`RET` read collision.md:3119
documents. `FUN_0064a210` is `missile_get_c` (missile_get_c.md:33): the
request pointer, its data at `+0x14` and the word at `data + 0xc`
sign-extended come back; `FUN_0064a280` reads the neighbouring skill word at
`+0xa`. The seed walk is the pair missiles.md:1728 describes for
`missile_period_spawn`: low × `0x6ac690c5` + high, written back with the
carry, then the magic `0xaaaaaaab` (SHR 1, × 3, subtract) leaves the
remainder % 3, and `0x27b` + rem is the id missiles.md:1663 gives as the
range `0x27b`–`0x27d`.

The init after a non-null maker: `FUN_004da1d0` (`motion_set_pos`,
names.tsv:1364, "record +4..+0xc << 11", gfx.md:185) with (0, 0, 250) — the
callee shifts, the raw z word is 250; `FUN_004da200` (`motion_set_vel`,
names.tsv:1365, gfx.md:186 "shifted when arg 5") with (0, 0, -10) and the
shift 1; `FUN_0064a2b0` / `FUN_0064a330` set the words `+0xe` / `+0x10`
(monster-ai.md:598; `+0x10` is the frames left, missiles.md:739) to 25;
`FUN_0064a690` (`missile_set_4c`, names.tsv:3569, unnamed-frontier.md:454)
sets `+0x4c` to `0x80`. The function answers the last setter's answer; the
abort trio is hooked and this path does not run it.

## Callers

`XrefsTo 0x4d2520` on 2026-12-18 lists two call sites. `FUN_004d2610` at
0x4d274b is the unit-follow path of missiles.md:1664: it steps its own seed
pair at `+0x20`/`+0x24` (`0x4d26f0..0x4d26fd`), reads the unit's position
(`FUN_0045adf0` / `FUN_0045ae20`, the x / y reads cursor-units.md:499 lists)
and pushes position + (seed % 60) − 30 per axis — the `0x88888889` MUL and
SHR 5 at `0x4d2707..0x4d2742` are the /60, the ×60 subtraction and the
`LEA -0x1e` the −30 — with EDI the y and EAX the seed object; the answer is
discarded. `FUN_004d7930` (`missile_period_spawn`, names.tsv:1351) at
0x4d7d56 is the target branch missiles.md:1728 describes: the target unit's
path x (types 2/4/5 read the static path, the other types call `path_get_x`
`FUN_006488c0`, and a null path gives 0, collision.md:1160) is added into
EBX, EDI forms as the path y (`FUN_00648900`, collision.md:1167) plus
`[EBP-4]`, and the call pushes EBX with EAX the missile as the seed object;
the ordinary step `FUN_004d30c0` runs at 0x4d7d5d and the answer is
discarded.

## Reproducing

```
cd tools/emu && .venv/bin/python missile_footprint_spawn.py --exe /path/to/game.exe --mutation-check
```

40 cases and 25 planted defects, 12 of the cases fixed: the gated hit (the
low half nonzero, the answer coming back as planted), the high-bits-only
collision (the low half zero, the spawn running), the zero collision, the
null maker, the seed pair carrying into the high word, the three remainders
0/1/2 (the ids `0x27b`, `0x27c`, `0x27d`), a negative skill with a
mismatched level, equal skill and level, a distinct start pair with a
high-bits-only collision, and a distinct final answer. The oracle plants a
0x60-byte seed object at a fixed heap address, patterns the 0x5c-byte stack
block and the missile record, hooks the abort trio and the twelve callees —
each answering a planted value and popping its own args, the `RET 4` /
`RET 0x14` split and the cdecl zero fill proving the counts — and claims
the ordered call log, the EAX, and the seed words: stepped on the spawn
path, untouched on the gated one, the missile record left as planted.