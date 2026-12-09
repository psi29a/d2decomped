# Cursor stepped by a record's signed delta, rescaled past 120 `FUN_0044c400`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x44c400..0x44c468` with `objdump -d`, 2026-12-09. `XrefsTo 0x44c400` listed zero call sites
(measured 2026-12-09), so nothing in the image calls it directly; a caller would have to be
table-driven. Both callees are unnamed in names.tsv: `FUN_004693b0` starts with `test ecx,ecx` and
acts only on a non-negative word, and `FUN_00420290` is the "mark the record handled and hand it on"
step described by [chat-commands.md](chat-commands.md) and
[syscmd_handled_gate](names.tsv) at `0x44c570`. The name below is the one this trace chose.

```sh
cd tools/emu
.venv/bin/python cursor_step_by_record_delta.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044c400` | `cursor_step_by_record_delta` | One stack argument (ret 0x4), a record pointer. Gated on `DAT_007a061c`: with it zero the whole body is skipped. Otherwise it adds the record's signed word at `+0xa` to the cursor at `DAT_007a06f8`, and when \|cursor\| reaches 0x78 it hands a rescaled value to `FUN_004693b0` in ECX and resets the cursor to 0. Either way it sets `+0x18` = 1, clears `+0x1c` and calls `FUN_00420290`. XrefsTo: 0 sites (measured 2026-12-09) | no counterpart found in the tree |

## The disassembly

```text
0044c400 CMP DWORD PTR [0x7a061c],0x0   ; gate read first
0044c40a JE  0044c465                  ; closed -> the epilogue, past both record writes and both calls
0044c40c MOV ECX,[0x7a06f8]            ; the cursor
0044c412 PUSH ESI / MOV ESI,[EBP+8]    ; the record
0044c416 MOVSX EAX,WORD PTR [ESI+0xa]  ; the signed delta word
0044c41a ADD ECX,EAX                   ; new cursor c
0044c41c MOV EAX,ECX / CDQ / XOR EAX,EDX / SUB EAX,EDX   ; |c| by sign extension
0044c423 CMP EAX,0x78                  ; the scaling limit
0044c426 MOV [0x7a06f8],ECX            ; below the limit: keep c as the new cursor
0044c42c JL  0044c450
0044c42e MOV EAX,0x88888889 / IMUL ECX ; reciprocal block -> the rescaled word in ECX
0044c441 CALL FUN_004693b0             ; unnamed; takes the rescaled value in ECX
0044c446 MOV DWORD PTR [0x7a06f8],0x0  ; the scaled arm resets the cursor
0044c450 PUSH ESI                      ; tail: reached from both arms
0044c451 MOV DWORD PTR [ESI+0x18],0x1
0044c458 MOV DWORD PTR [ESI+0x1c],0x0
0044c45f CALL FUN_00420290             ; the record, as handled
0044c464 POP ESI / POP EBP / RET 0x4
```

## What it does

A cursor accumulator driven by deltas carried on records. Three things are worth pinning down:

- **The gate covers everything.** `DAT_007a061c` is read before the cursor and the jump leaves for
  `0x44c465`, past both record writes and past the notify call. With it zero, the record keeps its
  prior contents. Other docs already treat this dword as the session-up flag that gates per-frame
  work ([collision.md](collision.md), net-join.md).
- **Both arms reach the tail.** `jl 0x44c450` jumps straight there when the cursor stays small, and
  the scaled arm falls through into it, so the two record writes and `FUN_00420290` run in either
  case. What differs is only whether `DAT_007a06f8` keeps the new cursor or becomes 0.
- **The rescale is sign-preserving floor division by 120.** The block is a reciprocal multiply —
  `imul` with the magic constant, an add of the value, `sar` by 6 and a correction from the sign bit
  — so it is not a plain `div`. What matters for the model is its observable behaviour, which was
  measured rather than derived.

`DAT_007a06f8` has no name in names.tsv and no doc row before this one; its neighbours in the same
dword block are described in [collision.md](collision.md). What it holds after the call is settled:
the new cursor when the scaling arm did not run, 0 when it did.

## The rescaling rule, measured

The oracle asserts `sign(c) * floor(|c| / 120)` for the value handed to `FUN_004693b0`, and hands it nothing when `|c| < 120`. That came off the binary with two probe runs on 2026-12-09, both driving the
cursor directly (`delta` word 0, gate open) and reading ECX at a hook placed on `FUN_004693b0`:

| Probe | Points covered | Result against the rule |
|---|---|---|
| cursors `-300..-1` and `0..299` | 600 | 0 mismatches |
| each multiple of ±120 with both neighbours, plus ±1e6, ±2^30, `±0x7FFFFFFF`, `±0x40000000` | 240 | 0 mismatches |

Representative readings: cursor 120 → 1, −120 → −1, 240 → 2, 1e6 → 8333, −1e6 → −8333, 2^30 →
8947848; cursors 119 and −119 produce no call. Because the sequence is a reciprocal multiply rather
than a division, an exact identity for inputs outside that range would need its own proof; the oracle
states the measured equivalence and any divergence at extreme cursors shows up as a failing case.

A bit-exact emulation of `imul`/`sar`/`shr`/`add` was attempted and dropped: it disagreed with the
binary on negative and large cursors (it predicted 2 where the binary gives 1), so the model keeps the
measured closed form instead of a claimed derivation.

## Oracle

`tools/emu/cursor_step_by_record_delta.py` runs `FUN_0044c400` under Unicorn with both callees
replaced by recording stand-ins that write nothing, so the observations stay on wiring: the rescaled
value in ECX, the record offset passed to `FUN_00420290`, `DAT_007a06f8` afterwards, and both record
fields. The record is filled with a sentinel first, which is what makes a skipped write visible; the
gate and cursor globals are written per case so each run stands on its own.

Fixed cases hold the closed gate, 119 and 120 on both sides of the limit, a scaled start that comes
back below the limit, `+0x7FFF` and `−0x8000` deltas (the signed word's extremes) and cursors at
±1e6; random cases draw the gate, cursor and delta across the whole range. Four mutants are planted —
an inverted gate, the scaling arm taken unconditionally, a sign-flipped rescale, and the flag write
dropped — and each is caught on its own fixed case at `--count 1` as well as on the default run.

One harness detail worth knowing: ECX carries a negative rescaled value as its two's-complement
dword, so the trace reads it signed. Recording it raw turned `−240 → −1` into `0xFFFFFFFF` and made
the first run fail against the model for the wrong reason.