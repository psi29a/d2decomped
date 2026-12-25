# The phase-5 slot push, `FUN_0044D080`

One-line summary: in phase 5 pushes the value 2 onto the shared slot table and answers with
the phase word re-read after that call; any other phase returns it untouched.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-23 with
`Disasm 0x44d080 0x44d0e0` and `XrefsTo 0x44d080`. The oracle is
`tools/emu/phase_five_push_two.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python phase_five_push_two.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_0044D080` | `phase_five_push_two` | Twenty-four bytes: reads `DAT_0070ef18`; only when it equals 5 does it call `slot_push_five` (`FUN_0044b440`) with ECX 2, then re-reads the phase; plain `RET` with that word in EAX either way | no counterpart (net-join.md's Game.cpp table row) |

## Disassembly

```
0044d080  mov  eax,[0x70ef18]         ; the phase word net-join.md tracks
0044d085  cmp  eax,5
0044d088  jnz  0x44d097               ; any other phase: return it untouched
0044d08a  lea  ecx,[eax - 3]          ; in phase 5 the value 2
0044d08d  call 0x44b440               ; slot_push_five (names.tsv) on that value
0044d092  mov  eax,[0x70ef18]         ; re-read the phase for the answer
0044d097  ret
```

Stock bytes: `a1 18 ef 70 00 83 f8 05 75 0d 8d 48 fd e8 ae e3 ff ff a1 18 ef 70 00 c3`
(read from the image on 2026-12-23). The re-read after the call is why the oracle hooks
slot_push_five with a distinct answer: the exit value is the phase, not the callee's.

## Documented readings and callers

net-join.md's Game.cpp table states it: "`FUN_0044d080` | no args: when `DAT_0070ef18` is 5,
`FUN_0044b440` with ECX 2. Returns `DAT_0070ef18`", and slot-push-five.md records the same
pair from its own reading of `FUN_0044b440`. XrefsTo (2026-12-23) lists a computed call at
`0x44b957` inside `FUN_0044b8a0` — the app-start driver that set_quit_program and
game_wndproc reference in names.tsv — plus a data reference from the word at `0x70ee60`.

## The oracle

The oracle seeds `DAT_0070ef18` per case and hooks slot_push_five (no stack word; ECX
carries the value), logging what it receives and answering with a chosen value. Fixed cases
cover the trigger phase, its neighbours 4 and 6 and phase 0; random cases follow. Thirteen
planted model bugs are caught at the default count and at `--count 1`: an inverted or dead
phase test, the pushed value off by one, the push skipped or doubled, the answer left as
the callee's return instead of the re-read phase (or XORed with the seed), EAX cut to its
low byte, ECX cleared on the skip path, companion registers cleared, ESI clobbered with the
pushed value and ESP one word short or long. The model also pins that ECX ends as the
pushed value 2 on the push path.