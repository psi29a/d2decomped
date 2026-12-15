# The position correction `FUN_004804e0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x4804e0..0x48075e` with Ghidra headless, 2026-12-15. net-packets.md's "Position correction" section
lists the tolerance table this document fills in; the packet side of that table is the C→S movement
report, and the command side is `client_unit_command`.

The signature is `FUN_004804e0(unit, x, y, a, b, c)`: the unit in ECX, the reported x in EDX, and
four stack dwords — `y` at `[ebp+8]`, then `a` at `[ebp+0xc]`, `b` at `[ebp+0x10]` and `c` at
`[ebp+0x14]` — with a `RET 0x10` at `0x480728`, `0x480744` and `0x48075c`. The x and the y are read
as words (`MOV DI,DX` at entry, `MOVZX EBX,word ptr [EBP + 0x8]` at `0x480610`); the other three are
dwords. Nothing is written back through the stack, and the callee-cleanup on the calls inside shows
each of them ends in its own `RET n`.

Nineteen call sites reach it. Two are named functions: `client_player_tick` at `0x46360e` and
`client_unit_command` at `0x461426`, `0x46147e`, `0x461532`, `0x4615a2` and `0x46166f`. The rest are
thirteen short wrappers between `0x45cd40` and `0x45dc50`, plus `FUN_00460830`, `FUN_00480ef0` and
`FUN_004aff60`.

## The three early outs

`0x4804ec..0x48050a` tests the reported point and the unit and returns early when any of three
things holds: the zero-x and zero-y paths leave the caller's EAX untouched, while a nonzero answer
from `FUN_00464820` remains in EAX.

```text
004804e9  MOV DI,DX                       ; the reported x
004804ec  XOR EBX,EBX
004804ee  CMP DI,BX
004804f1  MOV ESI,ECX                     ; the unit
004804f3  JZ 0x00480756                   ; x == 0
004804f9  CMP word ptr [EBP + 0x8],BX
004804fd  JZ 0x00480756                   ; y == 0
00480503  CALL 0x00464820                 ; collision.md:609
00480508  TEST EAX,EAX
0048050a  JNZ 0x00480510 -> 0x00480756    ; a nonzero answer stops here
```

The unit itself is untouched on these arms, which matters because the report is stored below. A zero
x or a zero y is a "no point" report, and `FUN_00464820` is the town / selectable split collision.md
reads at line 609: a nonzero answer means the unit is not one the client corrects.

## The report lands on the unit

`0x480510..0x48053f` writes the pair and collects what the rest of the function needs.

```text
00480510  MOV AX,word ptr [EBP + 0x8]     ; the reported y
00480515  MOV word ptr [ESI + 0x8c],DI    ; the x
0048051c  MOV word ptr [ESI + 0x8e],AX    ; the y, one dword between them
00480523  CALL 0x00620bb0                 ; the unit's room, with the unit pushed
00480530  CALL 0x0045adf0                 ; where the unit thinks its x is
0048053a  CALL 0x0045ae20                 ; and its y
```

The x at `+0x8c` and the y at `+0x8e` share one dword, so a word write to either leaves the other's
half alone. `FUN_00620bb0` is the room lookup collision.md cites at line 1009; it takes the unit on
the stack as well as in ECX. `FUN_0045adf0` and `FUN_0045ae20` are the client's own x and y, and the
two are the reference the gaps are measured against.

## The tolerance

`0x480542..0x4805ee` picks a tolerance in subtiles from `a` first and from who the unit is second.

| `a` | tolerance | where |
|---|---|---|
| 1 | 10 | `0x4805ee` |
| 2 | 0 | `0x4805e9`, the report corrects on any gap |
| the client's own player | 3, 7 or 5, plus `(ping + 0x32) >> 7` | `0x48059b`, `0x480584`, `0x48056d` |
| a monster with `unit+0x10` in 3..11 | 5 or 7 | `0x4805d7`, `0x4805e0` |
| anything else | 15 | `0x4805b5` |

`client_playerno` (`FUN_00463dd0`, collision.md:1111) names the client's own player, and the base for
that unit comes from `unit+0x10`: 1 gives 3 (walking), 3 gives 7 (running), and the rest give 5. Each
of the three then adds `(ping + 0x32) >> 7` with the ping from `FUN_0044ce60` (net-packets.md's ping
getter); the shift is a logical `SHR`, so a wrapped ping adds a large term.

The other branch sets 15 first at `0x4805b5` and then narrows it. When `unit+0` is 1 and
`unit+0x10 - 3` is at most 8 unsigned, a byte table at `0x480768` holds
`(0, 0, 0, 1, 1, 1, 1, 1, 1)` and indexes a two-entry jump table at `0x480760`: modes 3, 4 and 5 give
5, and modes 6 through 11 give 7. A monster outside 3..11 keeps the 15.

## The two gaps

`0x4805f5..0x480628` measures the reported point against the reference. Each gap is a signed
difference with the sign bit cleared by a `JNS` / `NEG` pair; for x `1` and reference `0x80000001`
the difference is `0x80000000` (INT_MIN), still negative after `NEG`, whose magnitude is taken as
itself.

```text
004805fa  SUB EAX,[EBP - 0xc]             ; x - reference x
00480600  JNS 0x00480604
00480602  NEG EAX
00480604  CMP EAX,[EBP - 0x4]
00480607  JLE 0x00480610
00480609  MOV dword ptr [EBP - 0x10],0x1  ; the x gap is outside: flag it
0048061f  CMP EAX,[EBP - 0x4]             ; the y gap, same shape
00480622  JG 0x0048062a
00480624  CMP dword ptr [EBP - 0x10],0x0
00480628  JZ 0x00480678                   ; both gaps inside: the near block
```

A gap strictly above the tolerance flags the report as far (`[ebp-0x10]`) but does not decide it: the
y gap sends control to `0x48062a`, and the x gap only does so through that flag. With the flag clear
and both gaps inside, the near block at `0x480678` runs.

## The second candidate point

`0x48062a..0x480671` gives the packet a chance to name a nearer point. It runs only when `a` is 0 and
`b` is positive.

```text
0048062a  CMP dword ptr [EBP + 0xc],0x0   ; a
0048062e  JNZ 0x004806da
00480634  CMP dword ptr [EBP + 0x10],0x0  ; b
00480638  JLE 0x004806da
00480645  CALL 0x006492a0                 ; the reported point's square
0048064c  CMP EDI,0x64
0048064f  JGE 0x004806d7                  ; 100 or more: far enough
00480665  CALL 0x006492a0                 ; the (b, c) point's square
0048066a  CMP EAX,EDI
0048066c  JGE 0x004806d7                  ; not nearer: keep the report
00480671  MOV dword ptr [EBP - 0x10],0x0  ; (b, c) wins, the flag clears
```

`FUN_006492a0` is `(x2-x1)^2 + (y2-y1)^2` in 32 bits, the two `IMUL`s wrapping. Both comparisons are
signed, so a square that wrapped past `0x80000000` reads as a small or negative distance and takes the
near block. `0x4806d7` only restores EDI to the reported x before falling into the tail; both `JGE`
instructions branch to that tail at `0x4806d7`, past the near block's flag gate at `0x480678..0x4806d5`,
so that gate cannot drop these reports.

## The near block

`0x480678..0x4806d5` asks whether the reported point is where the unit already is, on screen.

```text
00480679  CALL 0x00620650                 ; the unit's screen x
00480682  CALL 0x006206b0                 ; and y
00480692  MOV dword ptr [EBP + 0xc],EDI   ; the reported x, for the basis
00480695  MOV dword ptr [EBP + 0x8],EBX   ; the reported y
00480698  CALL 0x00643260                 ; subtile pair -> isometric pair
0048069d  CMP EDI,[EBP - 0xc]             ; the reference x, in the register
004806a0  JZ 0x004806cb
004806a2  CMP EBX,[EBP - 0x14]            ; the reference y
004806a5  JZ 0x004806cb
004806b0  CALL 0x004dbf20                 ; the unit's own screen point
004806b7  JNZ 0x004806cb
004806c2  CALL 0x004dbf20                 ; the reported point, same order
004806c9  JZ 0x004806da                   ; nothing there: correct
004806cb  CMP dword ptr [EBP - 0x10],0x0
004806cf  JZ 0x00480756                   ; the report is dropped
```

`FUN_00643260` writes both halves from the pair it read: the first slot becomes `(x - y) * 16` and the
second `(x + y) * 8`, and EAX comes back as the x it read. The two gates at `0x48069d` compare the
registers EDI and EBX, which still hold the reported pair, against the reference; the written stack
slots are what the second `FUN_004dbf20` consumes. A reported point that matches the reference on
either axis is treated as the unit's current place and skipped.

`FUN_004dbf20` is called twice with the same argument order, the screen point in EDX and the second
half on the stack: first the unit's own screen position from `FUN_00620650` / `FUN_006206b0`, then the
converted reported point. A nonzero first answer skips the second. When the second answers zero the
function goes on to correct; a nonzero answer falls to the gate at `0x4806cb`.

That gate reads the flag. Both routes into the block leave it clear — the direct route got here
because both gaps were inside, and the square route cleared it at `0x480671` — so the traced control
flow drops the report at `0x4806cf` and the jump at `0x4806d5` to the tail is the far arm the flag
would need.

## The tail

`0x4806da..0x480751` resolves the point to a cell and then moves the unit or tells the server.

| Step | Call | Notes |
|---|---|---|
| the room's cell | `FUN_00463740(room, x, y)` | the room from `FUN_00620bb0`, collision.md:2029 |
| the act's cell | `FUN_00619da0(DAT_007a0634, x, y)` | only when the room's cell is 0 |
| nothing found | return EAX 0 | the report is dropped |
| the own player | `FUN_004785d0` | C→S 0x5f, collision.md:721 |
| `unit+0` is not 0 | `FUN_00650c60` | re-path from where the unit is |
| `unit+0` is 0 | `FUN_00463180` | snap, net-packets.md |

The own-player arm asks `client_playerno` again at `0x480701`, pushes the y from `FUN_0045ae20`, takes
the x from `FUN_0045adf0` into EDX and sets `CL` to `0x5f` before calling `FUN_004785d0`. `MOV CL,
0x5f` touches the low byte of ECX only, and `FUN_0045adf0` leaves ECX as the unit for a signed type of
2 or above 3 and as the unit's path pointer otherwise, so the high three bytes of the code word come
from whichever of those it left. The client's own player is the unit that is told where it should be;
net-packets.md reads the same shape as the resync the server answers.

The re-path arm pushes five dwords — the unit's path pointer at `unit+0x2c`, the unit, the cell, the x
and the y — into `FUN_00650c60`, which is the movement packet builder net-packets.md cites for the
re-path. The snap arm pushes the x and the y onto the `PUSH EBX` from `0x48072e` and calls
`FUN_00463180` with the unit in ECX and the cell in EDX.

## The oracle

`tools/emu/position_correction.py` runs game.exe's own code against a unit block in the emulated heap
and hooks the fourteen calls whose bodies the trace does not cover. `FUN_006492a0` and `FUN_00643260`
run for real, so a case that misreads the square distance or the isometric basis fails on the calls
that follow.

The model recomputes the tolerance, the two gaps, both square distances, the screen basis and the
tail, and predicts the event list, the dword at `unit+0x8c`, the unit's type / mode / path fields,
EAX and the ESP a `RET 0x10` leaves. EAX is the last answer the function saw: the caller's on the zero-x and zero-y early returns,
`FUN_00464820`'s nonzero answer on the town-check return, `FUN_00643260`'s read of the reported x
inside the near block, and the cell or the last call's answer in the tail.

Cases cover both zero guards, the town answer, each tolerance row including the moving table's two
arms and its out-of-range fall-through, the gaps on either side of the tolerance, the square-distance
threshold of 100 in both directions and a wrapped square, the same-point gate, both `FUN_004dbf20`
answers, a room cell and an act cell, and each of the three tails. `--mutation-check` plants one
defect at a time in the model and `CLAIMS` lists them.

Re-check:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp \
  -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts \
  -postScript Disasm 0x4804e0 0x480760 /tmp/bk-d.txt
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp \
  -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts \
  -postScript XrefsTo 0x4804e0 /tmp/bk-x.txt
cd tools/emu && .venv/bin/python position_correction.py \
  --exe /path/to/game.exe --mutation-check
```

`d2d` writes the packet's point into the unit without a tolerance, which the oracle does not compare.