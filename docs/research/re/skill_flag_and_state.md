# FUN_004ca000 — `skill_flag_and_state`

The unit comes in ECX and EDX passes through untouched. Measured 2026-12-16
over `0x4ca000..0x4ca02b` (44 bytes): the body is the same skill-record
flag dance as `FUN_004c9420` (`skill_flag_and_sound`, skills.md) — a skill
lookup, then `skill_get_flags` / `skill_set_flags` on the bit-0 mark — but
instead of a sound-category check and a tail jump it ends by turning state
`0x36` off with the state setter `FUN_00639db0` (unit, state, on; stdcall
`ret 0xc`, skills.md:2761) and returns that call's EAX through a plain
`RET` (the `PUSH ESI` / `PUSH EDI` prologue is restored by the matching
pops).

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4ca000..0x4ca004 | `PUSH ESI` / `PUSH EDI` / `MOV EDI,ECX` / `CALL 0x006439f0` | the prologue, the unit into EDI, the skill lookup (EDX the id, untouched) |
| 0x4ca009..0x4ca00c | `MOV ESI,EAX` / `PUSH ESI` / `CALL 0x006446a0` | the record in ESI, then `skill_get_flags` — run even with a null record, which reads its `+0xc` word as 0 (skills.md:3338) |
| 0x4ca011..0x4ca01a | `TEST AL,0x1` / `JZ` / `OR EAX,0x2` / `PUSH EAX` / `PUSH ESI` / `CALL 0x00644660` | bit 0 of the flags word sets the mark: `skill_set_flags` writes `flags \| 2` |
| 0x4ca01f..0x4ca024 | `PUSH 0x0` / `PUSH 0x36` / `PUSH EDI` / `CALL 0x00639db0` | the state setter with (unit, 0x36, 0) — state `0x36` off, its meaning not traced here |
| 0x4ca029..0x4ca02b | `POP EDI` / `POP ESI` / `RET` | the callee popped its three arguments (`RET 0xc`); the plain `RET` carries the setter's EAX out |

## The callers

| Caller | Call site |
|---|---|
| `FUN_004c7890` (the skill-list callback, skills.md:3133) | `0x4c7909`, on the current skill record's `+0x2e` short 0x43 |
| the 0xa5 packet handler | `0x45d6fb` (net-packets.md:393) |

`XrefsTo 0x4ca000` on 2026-12-16 lists those two sites.

## The oracle

`tools/emu/skill_flag_and_state.py` hooks the four callees (the lookup, the
flags get/set pair and the state setter) and checks the call order, the
arguments and the final EAX against a model, plus the ESP the prologue and
the `RET 0xc` settle back on. It also checks that the flag read runs with a
null record too — the sibling `FUN_004c9420` skips that step without a
record. The mutants `no_flag_gate`, `test_full_word`, `set_without_or`,
`get_flags_skipped_without_rec`, `state_wrong`, `on_wrong` and
`state_off_skipped` are each caught by a fixed case, so they diverge at the
default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python skill_flag_and_state.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004ca000` | `skill_flag_and_state` | The unit in ECX (EDX the skill id, untouched): look the skill up, mark the record's `+0xc` flags with `\| 2` when bit 0 is set, then turn state `0x36` off with `FUN_00639db0` and return its EAX. Callers `FUN_004c7890` (the `+0x2e` 0x43 dispatch) and the 0xa5 packet handler | not ported (a client-side skill-state handler, like the sibling) |
