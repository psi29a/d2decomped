# SOURCE: the client's failed-walk neutral — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `00460830` (141 bytes, two callers, one of them
ported per the gaps row) — collision.md "The client's command switch" ends its
failed commands at `FUN_00460830(unit, neutral mode, 1)` and collision.md
"Stamina" sends the stamina-run failure there, but it had no oracle of its
own. The queue item that brought it here is BK728. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x460830 0x4608c0 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00460830` | `client_walk_fail_neutral` | 141 bytes, five callees, one stack word, `RET 0x4`: the unit arrives in ESI and the mode in EDX; the body first calls the mode setter `FUN_00480e70` (UNITMODE_SetAnimMode), then a clear stack word ends it with the setter's answer and a unit that is not the local player (`client_player_bno` `FUN_00463de0` against `0x7a6a70`) ends it with the player pointer. For the player's own unit the signed word at `[unit]` picks the coordinate source — types 2, 4 and 5 read the dwords at `+0xc` / `+0x10` of `[unit+0x2c]` with no null check, the other types take `path_get_x` / `path_get_y` (`0x6488c0` / `0x648900`, the zero-extended words at path `+2` / `+6`) when `[unit+0x2c]` is set and 0 otherwise — and a zero x or y ends it with y in EAX; otherwise `client_position_correction` `FUN_004804e0` (unit in ECX, x in EDX, y and three zeros on the stack, `RET 0x10`) answers. `XrefsTo 0x460830` on 2026-12-17 lists two calls, `0x463382` in `client_run_stamina_stop` (`FUN_00463260`) and `0x4613ee` in `client_unit_command` (`FUN_00461250`). `tools/emu/client_walk_fail_neutral.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_00460830` (`client_walk_fail_neutral`)

141 bytes, `0x460830..0x4608bc`, `55 8b ec 8b ce e8 36 06 02 00 83 7d 08 00
74 79 e8 9b 35 00 00 3b f0 75 70 8b 06 83 f8 02 57 74 …` (`DumpBytes
0x460830 0x4608bd 0x20 /tmp/bk728-b.txt`):

```
00460830  PUSH EBP
00460831  MOV EBP,ESP
00460833  MOV ECX,ESI                       ; the unit, in ECX for the setter
00460835  CALL 0x00480e70                   ; UNITMODE_SetAnimMode(unit, mode in EDX), plain RET
0046083a  CMP dword ptr [EBP + 0x8],0x0     ; the stack word
0046083e  JZ 0x004608b9                     ; a clear word ends with the setter's EAX
00460840  CALL 0x00463de0                   ; client_player_bno: EAX = [0x7a6a70]
00460845  CMP ESI,EAX
00460847  JNZ 0x004608b9                    ; a foreign unit ends with the player pointer in EAX
00460849  MOV EAX,dword ptr [ESI]           ; the unit type
0046084b  CMP EAX,0x2
0046084e  PUSH EDI                          ; the caller's EDI, saved past the dispatch
0046084f  JZ 0x00460870                     ; type 2: the block's dwords
00460851  CMP EAX,0x3
00460854  JLE 0x0046085b                    ; type <= 3 and not 2: the getters
00460856  CMP EAX,0x5
00460859  JLE 0x00460870                    ; types 4 and 5: the block's dwords
0046085b  MOV EAX,dword ptr [ESI + 0x2c]    ; x: the path pointer
0046085e  TEST EAX,EAX
00460860  JZ 0x0046086c
00460862  PUSH EAX
00460863  CALL 0x006488c0                   ; path_get_x: the word at path +2
00460868  MOV EDI,EAX                       ; x
0046086a  JMP 0x00460876
0046086c  XOR EDI,EDI                       ; a null block gives x 0
0046086e  JMP 0x00460876
00460870  MOV EAX,dword ptr [ESI + 0x2c]    ; x: the block's dword at +0xc, no null check
00460873  MOV EDI,dword ptr [EAX + 0xc]
00460876  MOV EAX,dword ptr [ESI]           ; the same signed test again, for y
00460878  CMP EAX,0x2
0046087b  JZ 0x0046089a
0046087d  CMP EAX,0x3
00460880  JLE 0x00460887
00460882  CMP EAX,0x5
00460885  JLE 0x0046089a
00460887  MOV EAX,dword ptr [ESI + 0x2c]    ; y: the path pointer
0046088a  TEST EAX,EAX
0046088c  JZ 0x00460896
0046088e  PUSH EAX
0046088f  CALL 0x00648900                   ; path_get_y: the word at path +6
00460894  JMP 0x004608a0
00460896  XOR EAX,EAX                       ; a null block gives y 0
00460898  JMP 0x004608a0
0046089a  MOV ECX,dword ptr [ESI + 0x2c]    ; y: the block's dword at +0x10
0046089d  MOV EAX,dword ptr [ECX + 0x10]
004608a0  TEST EDI,EDI                      ; x 0 ...
004608a2  JZ 0x004608b8
004608a4  TEST EAX,EAX                      ; ... or y 0 ends with EAX = y
004608a6  JZ 0x004608b8
004608a8  PUSH 0x0
004608aa  PUSH 0x0
004608ac  PUSH 0x0
004608ae  PUSH EAX                          ; y
004608af  MOV EDX,EDI                       ; x
004608b1  MOV ECX,ESI                       ; the unit
004608b3  CALL 0x004804e0                   ; client_position_correction, RET 0x10
004608b8  POP EDI
004608b9  POP EBP
004608ba  RET 0x4
```

## The two early exits

The mode setter runs first and unconditionally: `FUN_00480e70`
(UNITMODE_SetAnimMode, collision.md "The client's command switch") with the
unit in ECX and the mode in EDX, a plain `RET`. The stack word at `[EBP+8]`
is then tested: clear, and the epilogue answers with the setter's EAX. Set,
`client_player_bno` (`FUN_00463de0`, `EAX = [0x7a6a70]`, the local player's
unit pointer) runs and a unit that differs from it ends the call with that
pointer in EAX. Both exits skip the `PUSH EDI`, so the stack stays balanced
with the `RET 0x4`.

## The coordinate source by type

The signed word at `[unit]` is tested twice, once for x into EDI and once for
y into EAX. Type 2, or a type above 3 and up to 5, reads the dwords at `+0xc`
and `+0x10` of `[unit+0x2c]` directly, with no null check on that pointer —
the callers only reach this with a unit that has its block. The other types,
negative included, take `path_get_x` / `path_get_y` — the zero-extended words
at path `+2` / `+6` (collision.md "Building a path") — when `[unit+0x2c]` is
set, and 0 for each when it is clear.

## The gate and the correction

A zero x or a zero y ends the call with EAX holding y (a zero x still has y
in EAX from the dispatch; a zero y is 0). On a direct-type gate ECX still
holds the `[unit+0x2c]` pointer, which the y dispatch left there; on a
getter-type gate it holds the unit. Otherwise the body pushes y and three
zeros, sets EDX to x and ECX to the unit, and calls
`client_position_correction` (`FUN_004804e0`, position-correction.md), which
removes the four words with its own `RET 0x10` and answers. At the `RET`, EAX
is that answer, ESI is the unit and EBX/EDI/EBP are the entry values, but ECX
and EDX depend on the exit arm: on the own-player arm, CL is set to 0x5f and
EDX is loaded with the unit's live x from `FUN_0045adf0` before `FUN_004785d0`
runs, so ECX keeps the unit's high bytes with low byte 0x5f and EDX holds the
live x, not the reported x; on the other arm ECX remains the unit and EDX the
reported x.

## The callers

`XrefsTo 0x460830` on 2026-12-17 (`/tmp/bk728-x.txt`) lists two calls. In
`client_run_stamina_stop` (`FUN_00463260`) the `0x46337e` failure path — taken
when `FUN_004804a0` answers 0 — runs `PUSH 0x1 / MOV EDX,EDI / CALL
0x460830` with the unit already in ESI. In `client_unit_command`
(`FUN_00461250`) the `0x4613e8` failure path — taken when `FUN_00480780`
answers 0 — runs `PUSH 0x1 / MOV EDX,EBX / MOV ESI,EDI / CALL 0x460830` and
then returns 0, the two failure paths collision.md "The client's command
switch" describes as ending at `FUN_00460830(unit, neutral mode, 1)`.

## Reproducing

```
cd tools/emu && .venv/bin/python client_walk_fail_neutral.py --exe /path/to/game.exe --mutation-check
```

40 cases and 27 planted defects, 14 of the cases fixed: a getter-type run
into the correction, direct types 2, 4 and 5, the type-3 and type-6
boundaries, a
signed-negative type, the clear stack word, a foreign unit, both
zero-coordinate gates, a null block on a getter type, a subtile word with its
high bit set and a direct-type gate. The oracle hooks the mode setter and the
position correction as recorders and runs `client_player_bno` and the two
path getters as game.exe's own code. Runs on 2026-12-17: the default count
answers `ok: 40 cases` with 27 mutants caught, and `--count 1` answers
`ok: 14 cases` with the 27 mutants caught.