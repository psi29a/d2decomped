# The video-mode stub, `FUN_0040eb10`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x40eb10 0x40eb13` and `XrefsTo 0x40eb10` on 2026-12-22. The oracle is
`tools/emu/video_mode_stub.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python video_mode_stub.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040eb10` | `video_mode_stub` | No stack word and no registers read: `XOR EAX,EAX; RET` answers zero whatever arrived, and touches nothing else | video.md:15 reads it as the interlaced video-mode setter; this build has no counterpart (not compared) |

## The three bytes

```
XOR EAX,EAX                ; 33 c0   the answer, whatever arrived in the registers
RET                        ; c3      no stack word to clean
```

run-start-state-reset.md:25 already records this body. video.md:15 describes it as the
interlaced mode setter used for the 640x240 cutscenes, so a real build would answer
with a mode number; this binary answers zero instead, and its callers act on that:

| Site | Function | What it does with the answer |
|---|---|---|
| 0x431898 | `cinematic_play` (`FUN_00431870`, names.tsv) | Asks before starting the cutscene sequence; with video on and the answer zero it continues to `FUN_0042fd10` |
| 0x4334f1, 0x433655 | `FUN_004334e0`, `menu_intro_setup` (`FUN_00433640`, names.tsv) | The intro picks its string on the answer: zero copies "640x292" with mode 0, non-zero "640x146" with mode 2 |
| 0x43527f | `FUN_00435230` | The startup sequence of video.md asks the same question |
| 0x483317 | `run_start_state_reset` (`FUN_00483310`, names.tsv) | Stores the zero flag at +2 of the state block, so +2 lands as 1 on this binary |

## The oracle

`tools/emu/video_mode_stub.py` runs the stub with a value preset in each register —
EAX through `regs`, plus ECX, EDX and the three registers `machine.call` would
otherwise clear — over four scratch dwords under the frame and four over it. Fixed
cases use EAX 0x2a and 0xffffffff with small presets; random cases draw the rest from
`--seed`. Each case compares EAX, the surviving registers, both scratch regions, the
return word and ESP against the model. Seven mutations are caught at the default count
and at `--count 1`: the answer taken as -1, the answer taken to be whatever EAX held on
the way in, the presets dropped on the return, a store into the frame's room below, a
write over the caller's words above, the return word missing and ESP off by four after
the `RET`.
