# unit_state_burst — FUN_00580860 (game.exe 1.14d)

`FUN_00580860` pushes one unit's state out to the client in a fixed order. It is
a hybrid call: the first two dwords arrive on the stack (arg1 at `[EBP+8]`, kept
in EDI, is the client record; arg2 at `[EBP+0xc]` reads as an "already sent"
flag), ECX carries a client control block that it saves at `[EBP-4]`, and EDX
the unit lands in ESI. It closes with `RET 8`. Two callers: FUN_00537b50 at
0x537cad (a room change's resync — it pushes the client record and a zero, moves
the unit into EDX) and FUN_0053a500 at 0x53a572 (its per-unit dispatch case).

The body performs no memory writes; the sequence is:

1. `client_player_unit` (0x537860, pushed client record with force 0) puts the
   client's own player unit in EBX. A null unit (EDX at entry) skips the flag
   tests below but not the rest.
2. Bits of `[unit+0xc8]` pick a value for `unit_pkt_11_send` (0x548010, fastcall
   ECX the unit, EDX the client record): bit 16 pushes 1; otherwise bit 11 with
   the unit distinct from the player pushes 0. Neither bit set sends nothing.
3. When `[EBP+0xc]` is 0 and bit 0 of `[unit+0xc8]` is set: FUN_00597890 (ECX
   the control block, EDX the unit, pushed client record then 0), then
   `scmd_0x47_unit` (0x53d370) and `scmd_0x48_unit` (0x53d3c0), both fastcall on
   ECX the client record and EDX the unit, the second with a pushed 0.
4. Bit 0 of `[unit+0xc4]` calls `unit_mode_send` (0x5484b0) with ECX the control
   block and EDX the unit, the client record pushed.
5. FUN_00571cd0 runs whatever the unit is (fastcall ECX the unit, EDX the client
   record).
6. Bits 10, 8 and 15 of `[unit+0xc4]` call 0x571740, `unit_overhead_send`
   (0x571620) and `unit_stop_send` (0x547f70), one fastcall each on the same
   registers.
7. `state_words_any` (0x639f20, pushed unit): a nonzero answer admits
   `unit_stats_send_both` (0x571580) with a pushed 0.
8. FUN_00625a20 on the pushed unit: a nonzero answer admits `unit_state_send_b2`
   (0x5715a0). Steps 7 and 8 test only the two answers, so they run for a null
   unit too, with 0 in ECX.
9. The tail hands five codes to FUN_00625870, pushing callback 0x548520 (the
   `scmd_stat_update` entry), the code, then EBX (the player) and ESI (the unit);
   from the callee's side that reads as arg1=unit, arg2=player, arg3=code,
   arg4=callback. Codes in order: 0x43, 0x44, 0xc, 0, 2.

## Oracle

`tools/emu/unit_state_burst.py` runs game.exe 1.14d's own code with each callee
hooked at its entry, recording the registers and stack words it receives; since
the function stores nothing, that ordered event list plus the two predicates'
scripted answers is the whole observable. The model rebuilds the selection from
the bits above: which sends fire for a given pair of flag words, whether bit 16
or bit 11 wins for the pkt-11 value, the identity compare against the player
unit, the "already sent" gate on `[EBP+0xc]`, and the five tail codes. The fixed cases from `fixed_cases()` cover each branch (player is the unit,
distinct player, null unit); the oracle adds random cases up to `--count`
(default 24 in total) that re-roll the flag words, fixtures, predicates and the
sent flag. Run 2026-12-15: `cd tools/emu && .venv/bin/python unit_state_burst.py --exe <game.exe> --mutation-check`.

Six mutants are planted in the model: `pkt11_value_inverted` (the pushed value
flips), `player_identity_check_dropped`, `sent_flag_ignored`,
`mode_gate_from_c8` (bit 0 read from +0xc8 instead of +0xc4),
`stats_gate_inverted` and `tail_codes_reordered`. Each is caught; with default
cases the first hit lands on a fixed case.

Trace date: 2026-12-15.