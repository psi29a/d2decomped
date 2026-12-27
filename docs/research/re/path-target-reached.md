# Whether a path has reached its target (`FUN_00650540`) — game.exe 1.14d

`FUN_00650540` (`0x650540..0x650589`, 76 bytes, one stack word, `RET 4`)
is called once, from `FUN_00649210` at `0x64926f`:

```
00650540  PUSH EBP
00650541  MOV EBP, ESP
00650543  MOV ECX, dword ptr [EBP + 0x8] ; the unit
00650546  PUSH ESI
00650547  MOV ESI, dword ptr [ECX + 0x2c] ; its path
0065054a  TEST ESI, ESI
0065054c  JNZ 0x00650558
0065054e  MOV EAX, 0x1
00650553  POP ESI / POP EBP / RET 4      ; a null path: reached
00650558  MOV EAX, dword ptr [ESI + 0x58] ; the target
0065055b  TEST EAX, EAX
0065055d  JZ 0x00650571                   ; a null target skips the test
0065055f  PUSH ECX
00650560  PUSH EAX
00650561  CALL 0x00641530                 ; the distance
00650566  MOVZX ECX, byte ptr [ESI + 0x93] ; the stop distance
0065056d  CMP EAX, ECX
0065056f  JLE 0x0065054e                  ; at or below it: reached
00650571  MOV DX, word ptr [ESI + 0x2]    ; current x
00650575  CMP DX, word ptr [ESI + 0x10]   ; end x
00650579  JNZ 0x00650585                  ; differ: not reached
0065057b  MOV AX, word ptr [ESI + 0x6]    ; current y
0065057f  CMP AX, word ptr [ESI + 0x12]   ; end y
00650583  JZ 0x0065054e                   ; both match: reached
00650585  XOR EAX, EAX
00650587  POP ESI / POP EBP / RET 4      ; not reached
```

The distance comparison is signed (`CMP` / `JLE`) against the
zero-extended stop byte; the end-coordinate comparison is on the two
word pairs, and a negative distance therefore passes the stop test.
path.md reads the function as the gate `FUN_00649210` uses before
re-pathing a monster whose target is not reached.

## Oracle

`tools/emu/path_target_reached.py` runs `FUN_00650540` as game.exe
wrote it; only the distance callee `FUN_00641530` (two stack words)
is hooked, returning a scripted distance and logging its arguments.
Fixed cases cover a null path, a null target, the stop byte from both
sides, and the end words matching and differing; random cases
re-roll the path fields and the distance. `--mutation-check` plants
six defects in the model (`stop_distance_exclusive`,
`end_coords_ignored`, `target_gate_dropped`,
`null_path_returns_zero`, `distance_args_swapped` and
`stop_byte_wrong`). Verified 2026-12-26: 200 cases at the default
count, and `--mutation-check` at the default count and at `--count 1`
on seeds 777 and 4242, each mutant caught. No MPQs are read.

`path_dynamic.py` only hooked `FUN_00650540`; this oracle runs it for
real.
