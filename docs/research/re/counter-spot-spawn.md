# FUN_005fd0f0 — `counter_spot_spawn`

A fastcall on (ECX p_in, EDX unit) with no caller found in the binary. It reads the
unit's current x/y, advances a counter pair held at unit +0x20/+0x24, lets the low bit
of the new counter pick one of two constant parameter pairs, runs a free-spot search
around the coordinates, attempts a spawn when that search answers, and marks the
spawned answer with the flag family documented in ai-control.md (the 0x4020000 state
bits; `spawner_lay_think`, FUN_005fb410, uses the same flags).

## The disassembly (0x5fd0f0..0x5fd1fc, RET plain)

| Address  | Instruction                                            | Role                                                        |
|----------|--------------------------------------------------------|-------------------------------------------------------------|
| 0x5fd0fa | type window on `*unit`                                 | types 2, 4, 5 take the static path fields                   |
| 0x5fd116 | `call d2d_path_get_x`; 0x5fd124 reads path +0xc       | x from the helper (null path gives 0), else the static field |
| 0x5fd143 | `call d2d_path_get_y`; 0x5fd151 reads path +0x10      | y likewise; no path gives 0 in both                        |
| 0x5fd162 | `mul` by 0x6ac690c5, `add`, `adc`                     | [u+0x20] := low word of the product plus [u+0x24], [u+0x24] := high word plus carry |
| 0x5fd17d | `and eax,1`; 0x5fd1bc indexes two tables with it      | parity picks (0x2dc, 1) or (0x2db, 7) from the local block   |
| 0x5fd1ad | `call unit_roomtype` with five pushes                 | its ret 4 pops only unit; the four leftovers feed the next call |
| 0x5fd1b3 | `call FUN_0064e7b0`                                   | the free-spot search (room, &x, 2, 0x100, 0), per collision.md and deviations.md |
| 0x5fd1d6 | `call FUN_005b2f20`                                   | fastcall p_in plus the answer in EDX, stack x, y, first, second, -1, 0 — the spawn attempt of ai-control.md |
| 0x5fd1df | `or dword ptr [eax+0xc4],0x4000000`                   | marks the spawned answer                                    |
| 0x5fd1f1 | `call FUN_00639db0`                                   | unit_set_state_checked(answer, 0xb8, 1); its answer is the return value |

The static branch reads path +0xc with no null check, so a type-2/4/5 unit whose +0x2c
pointer is null faults; the case list keeps a valid path for those types. The five pushed
words before `unit_roomtype` are consumed across both calls — only unit is popped at its
ret 4, and the search call takes (&x, 2, 0x100, 0) above it — the same lazy-clean-up shape
T312's second room call site shows.

## The oracle

`tools/emu/counter_spot_spawn.py` builds fake unit/path structs plus a spawn answer with
a known +0xc4 dword and hooks the six callees: `d2d_path_get_x/y` (nstack 1, scripted —
the real bodies raise on a null path), `unit_roomtype` (nstack 1), `FUN_0064e7b0`
(nstack 5), `FUN_005b2f20` (nstack 6) and `unit_set_state_checked` (nstack 3). The stack
counts match the family conventions already pinned in `tools/emu/ai_spawner_lay.py`. It
compares the event sequence, the counter pair after the call, the marked dword and the
returned value over 66 cases: seven types × path presence × three counter pairs (one of
them carries through 32 bits) × a live or null search answer. The mutants
`counter-stores-dropped`, `type-window-off`, `xy-swap`, `flag-or-skipped` and
`state-args-swapped` are each caught at the default count and at `--count 1`: case 0 is
a static-type case with a carry-generating pair and a live spawn answer.