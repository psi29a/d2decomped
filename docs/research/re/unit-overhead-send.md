# unit_overhead_send — FUN_00571620 (game.exe 1.14d)

`FUN_00571620` (0x571620..0x57172f, plain `RET`, ECX the unit, EDX the
client) builds a 0x26 packet carrying one unit's overhead text and hands it
to the client sender. Callers: `d2d_unit_flags_send` (0x581b1e),
`FUN_00571f90` (0x572295), `FUN_00598220` (0x5982fc) and `FUN_00580860`
(0x58092e).

```asm
00571620  PUSH EBP / MOV EBP,ESP / cookie [EBP-4] = EBP ^ [0x749de0]
          / SUB ESP,0x124
          unit null: FUN_0053b3d0 (client, DL 0x76, args 6 then -1); return
          overhead = [unit+0xa4]; null: FUN_0053b3d0 (client, DL 0x76,
          args [unit] then [unit+0xc]); return
          FUN_005387c0 (client_game): result unused
          x = client_player_unit (client, 0)
          x != 0 and [unit] == 0: player_relation_flags_test
          (ECX x, EDX unit, mask 4) non-zero: return; then
          player_relation_flags_test (ECX unit, EDX x, mask 2) non-zero:
          return
          packet at [EBP-0x120]: +0 0x26, +1 5, +2 overhead_byte_8
          (overhead), +3 the low byte of [unit], +4 the dword [unit+0xc],
          +0xa 0; bytes +8, +9 and +0xb..+0x19 stay uninitialised
          memset (packet+0x1a, 0, 0x100); FUN_006611e0 (overhead, buf)
          copies the NUL-terminated string at overhead+0x10 into buf
          FUN_0053c750 (client, packet): sends it; it measures the text
          length and asserts it stays below 0x100 (error 0x5ba)
          cookie check FUN_00681a48 on both exits
```

The gate is a type-0 unit check combined with `x != 0`: `[unit]` is the
unit's type word (0 is a player-type unit), and the gate opens only when
that word is 0 and `x` (the client's player unit) is not. The two
relation masks 4 and 2 then decide whether the overhead text goes to this
client; a failed relation stops the send. `FUN_006611e0` is the
string copy out of the overhead record at `+0x10` and `FUN_00661220`
(`overhead_byte_8`) the flag byte at `+8`; `unnamed-frontier.md` lists this
function among the per-unit sends.

## Oracle

`tools/emu/unit_overhead_send.py` runs the function against fixtures (the
unit block with its word and id, the overhead block with the flag byte and
the text, a client token). The state getter, the relation check and the two
senders are hooked and answer the case; the memset hook zeroes its
destination; `FUN_006611e0` and `FUN_00661220` run for real. The
observable is the ordered event list (calls with arguments) plus EAX (0 on
both exits), recording the packet bytes +0..+7 and +0xa and the text and
skipping the uninitialised frame bytes. 13 fixed cases; 18 planted model
defects, each caught at `--count 1` and at the default count.

Trace date: 2026-12-16.