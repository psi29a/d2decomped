# The battle.net connect pump — FUN_0043c180

`game.exe` 1.14d, `0x43c180..0x43c4ca` (read end to end on 2026-12-21; the three
exits are `RET 0x4`). SHA-256 of the exe:
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`. Oracle:
`tools/emu/bnet_connect_pump.py`.

```sh
cd tools/emu && .venv/bin/python bnet_connect_pump.py --exe /path/to/game.exe --mutation-check
```

Three call sites (`XrefsTo`, 2026-12-21): `FUN_00434a00`
(`frontend_char_enter`) at `0x434aa0` with ECX `[DAT_007795d4]`, EDX 0 and a
pushed 0 (frontend-char-enter.md:21 names this pump as the call that runs after
the connect box answers), plus `0x435125` inside `FUN_00435030` and `0x4361f6`
inside `FUN_004361b0`, neither named in names.tsv.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043c180` | `bnet_connect_pump` | fastcall + one stack word, `ret 0x4`: ECX a record block (its `+0x8d`/`+0xa5` words are pointers into the same block), EDX a state word, `[ebp+0x8]` a p3 word that three sites read and two overwrite through a pointer. Gates on the client slot at `DAT_0077abf0+0x68`, then `DAT_0077ac08`, then runs one of three blocks (advance, deep, clear) around the shared tail; see the sections below | no counterpart found in the tree |

## The interface table

The object at `DAT_0077abf0` is the battle.net client — a table of plain
functions (frontend-mainmenus.md:49). Each slot this pump uses is answered from
a scripted sequence that repeats its last word; which slots:

| Slot | Calls in this function | What the caller does with it |
|---|---|---|
| `+0x8` | once, on the clear block's path | two record pointers, no answer used |
| `+0x10` | once, after a successful inner attempt | answer unused; event only |
| `+0x28` | twice per run at most | writes an int out-param (`local`) |
| `+0x60` | once, in block A | two record pointers, no answer used |
| `+0x64` | once, in block A | overwrites p3 through its pointer |
| `+0x68` | the live gate, up to five times per run | zero or nonzero drives each branch |
| `+0x9c` | once, in block B | two record pointers and a constant `0x779550`, one word pushed |
| `+0xa0` | once, in block B | overwrites p3 through its pointer |
| `+0xb4` | once, on the inner path | the inner attempt's gate |

## Shape

```text
fastcall + one stack word, ret 0x4; EBP frame, SUB ESP,0x10
0043c183  r = client[+0x68]();  a zero answer -> FUN_00524a30(0x14e3) (the TBL
          string resolver), then frontend_back with its handle and TITLE
          0x4336c0 as EDX; return 0
0043c1ba  DAT_0077ac08 nonzero -> return 1 with no other call
0043c1c7  FUN_0042f6e0 (the connecting-screen setup, blocking-top20.md:29);
          local = client[+0x28](&local)
0043c1da  state != 0 and local == 0 -> block A; otherwise the deep block B,
          which needs p3 != 0 as well (its guard sends everything else to the
          merge at 0x43c390)
    block A: client[+0x60](&rec+0x8d, &rec+0xa5); FUN_004fa590(0x43b8e0)
             (the loop driver, bn-poll.md); DAT_0077ac04 -> free the popups
             (FUN_0042f880) and return 0; p3 = client[+0x64](&p3); with a
             nonzero p3 and a live +0x68, FUN_0043bf40 forwards a message-box
             code — 0x14 + (p3 - 2) for unsigned p3-2 <= 6, else 0x13 — and
             returns 0
    block B: client[+0x9c](&rec+0x8d, 0x779550, &rec+0xa5 pushed);
             FUN_004fa590(0x43b940); DAT_0077ac04 -> free the popups and
             return 0; p3 = client[+0xa0](&p3); a p3 of 1 skips on, any other
             with a live +0x68 forwards FUN_0043bf40(0xe) and returns 0
0043c390  the merge: a live +0x68 with local == 0 runs the clear block —
          client[+0x8](&rec+0x8d, &rec+0xa5); FUN_004fa590(0x43b890); the 24
          bytes at rec+0xa5 are zeroed; DAT_0077ac04 (which a loop step can set
          during the run — frontend-mainmenus.md:420 reads it as the cancel) or
          read_dword_779974 nonzero frees the popups and returns 0
0043c3f3  the shared tail: local = client[+0x28](&local) again; FUN_0042f880;
          a nonzero local runs bnet_message_box on &local and its answer is the
          function's return; otherwise DAT_0077ac08 = 1 and:
0043c425    a zero +0x68 answer -> bnet_message_box(&{0x12, 0}), return 0
0043c437    client[+0xb4]() nonzero -> the inner attempt: FUN_00436d50;
            FUN_004fa590(0x436e90); FUN_0042f880; read_dword_7799d8 (names.tsv)
            nonzero -> FUN_00449ad0, client[+0x10](), TITLE 0x4336c0, return 0;
            zero -> a re-checked +0x68: nonzero -> FUN_0042ff10(0) and return 1,
            zero -> the {0x12, 0} box above
            client[+0xb4]() zero with a live +0x68 -> FUN_0042ff10(0), return 1
```

The record words at `+0xa5` are not dword aligned: the clear block's six stores
start one byte into a pattern word, so the oracle snapshots those 24 bytes as
raw memory instead of dwords.

## The oracle

`tools/emu/bnet_connect_pump.py --exe game.exe [--count N] [--seed S]
[--mutation-check]`. The rig keeps a record block with a distinct pattern in
each word, a fake client object at `DAT_0077abf0` whose nine slots are stub
dispatches answering scripted sequences that repeat their last word, and both
flag dwords per case. `cancel_midway` makes the clear block's loop step set
`DAT_0077ac04` during the run — the one way that check sees a cancel, since the
block A and B gates test the same global before it could change. The string
resolver answers a fixed heap pointer; FUN_00433450, FUN_004fa590 (the pushed
label is recorded), FUN_0042f6e0, FUN_0042f880, FUN_0042ff10, FUN_00436d50,
FUN_00449ad0, the title `0x4336c0`, both global readers and both box entries are
hooked.

Each case calls the real function with the record in ECX, the state in EDX and
p3 on the stack, then compares the recorded call list (event names plus their
arguments — record pointers as offsets from the record base), the return value,
both flag dwords after the run and the 24 bytes at `rec+0xa5`, against a model
that replays the branches. ESP (entry + 8) and the return into the magic address
are checked too.

Fourteen fixed cases cover the arms: the entry text branch; the connecting-flag
return with no other call; the message switch of block A; a zero p3 write driving
the merge, the clear block and a failed inner attempt; the deep block's `0xe` box;
a ma0 write of 1 skipping it; a busy local falling to the tail box whose answer
becomes the return; a zero p3 guard sending straight to the merge; the m64 and
ma0 writes driving their switches; an idle tail `{0x12, 0}` box; a successful
inner attempt raising the title; the clear block cancelling midway through its
own loop step; and a nonzero `read_dword_779974` freeing the popups at the merge.
A seeded sweep fills the remaining cases up to `--count` (default 96).

Twelve mutants are claimed, one planted in the model per run:
`entry_text_dropped`, `connect_flag_ignored`, `state_gate_dropped`,
`m64_answer_ignored`, `switch_code_off_by_one`, `ma0_result_ignored`,
`zeroing_dropped`, `clear_flag_ignored`, `inner_title_dropped`,
`tail_box_code_wrong`, `connect_flag_not_set` and `tail_result_zeroed`.
`--mutation-check` prints the case that catches each one; the twelve are caught.