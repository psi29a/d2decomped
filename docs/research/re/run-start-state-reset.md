# run_start_state_reset — FUN_00483310 (game.exe 1.14d)

`FUN_00483310` (37 bytes, 0x483310..0x483334) takes no argument and makes no ESP
adjustment:

```asm
00483310  MOV byte ptr [0x007bc9d4],0x0
00483317  CALL 0x0040eb10                 ; the video-mode stub
0048331c  TEST EAX,EAX
0048331e  SETZ AL                         ; +2 = (callee returned 0)
00483321  MOV [0x007bc9d6],AL
00483326  MOV byte ptr [0x007bc9d8],0x0   ; +4
0048332d  MOV byte ptr [0x007bc9d7],0x0   ; +3
00483334  RET
```

It clears the state block at `0x7bc9d4` and stores the callee's zero-flag result
at `+2`. The block's other members are named in names.tsv: `set_7bc9d4` writes +0
from the act-4 ending packet (`FUN_004a2cb0`), `get_7bc9d7` reads +3 (five callers,
three ported); quests-act4.md documents +4 as the flag that makes LoD play
ACT04END then D2X_INTRO on leaving. This reset is what runs at game start: its one
caller in game-calls.tsv is `FUN_0044f360`, the run function, which net-join.md
places after `GetVersionEx` and before `FUN_004680b0`.

The internal call target `FUN_0040eb10` is a five-byte body in this build,
`XOR EAX,EAX; RET`, so the zero flag is set and +2 lands as 1. video.md reads it
from its callers as the interlaced video-mode setter; it takes no arguments and
returns 0 here, so +2 lands as 1 whenever this function runs on this binary.

The return value is whatever EAX holds at the RET: TEST clears no bits and SETZ
touches only AL, so it is `(callee_value & 0xffffff00) | (callee_value == 0)`.

## Oracle

`tools/emu/run_start_state_reset.py` runs game.exe's own code. The function reads
no input, so each case intercepts the callee at its entry with a UC_HOOK_CODE on
0x40eb10 that loads EAX with the wanted value and jumps to the RET two bytes in —
a return-value override exercising the branch this binary does not reach on its
own: the four cases rotate through -1, 0, 1 and 255. Patching the callee's body in
emulator memory instead leaves stale translated code behind on the second run of
one emulator; the entry hook carries no such state.

The observable is the ordered write trace over `0x7bc9d4..0x7bca00` (a write hook,
so a stray or missing store shows up as its own entry) plus the returned EAX. Six
mutants are planted in the model: `block_base_off_by_one`, `d4_write_dropped`,
`result_byte_dropped`, `zero_test_inverted`, `trailing_writes_order_swapped` and
`call_result_ignored`. The first case value fires each of them, so a single-case
mutation run covers the set.

Trace date: 2026-12-13.