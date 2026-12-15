# Quake-decal forwarder — FUN_004cecc0

`game.exe` 1.14d, 91 bytes at `0x4cecc0`, `RET 0x8`. Oracle:
`tools/emu/quake_decal_forward.py`. `collision.md:2486` reads this function as part of
the Andariel control-missile batch; this note records what the oracle pins down.

## Reading

Fastcall: ECX the unit and EDX the missile go through untouched, the first stack word
is a record id and the second is the gating value (`FUN_004d5310`, andycontrol0,
passes the record's `+0x22` short and the missile age). The body's only callee is
`FUN_004cea00`, hooked here as a recorder taking two stack words.

Two branches, gated on the second stack word alone:

- a value in `[0xc9, 0xe0]` (`LEA ECX,[EAX-0xc9]`, `CMP ECX,0x17`, `JA`) forwards the
  unit, the missile, the record id and `6`, twice.
- outside that range, a value whose low two bits are clear forwards the same three
  words with `0x14` (20), once. The sign arithmetic in the second test — `AND EAX,
  0x80000003`, `JNS`, `DEC EAX`, `OR EAX,-4`, `INC EAX`, `JNZ` — reduces to that two-bit
  test: with the sign bit set the sequence lands on zero only when both low bits are
  clear, so a negative multiple of four still forwards.
- any other value forwards nothing.

EAX on the way out is the last forwarded call's result when a call happened; on the
no-op path the function leaves its own arithmetic there — the masked gate for a
non-negative value, `((masked - 1) | 0xfffffffc) + 1` for a negative one. EBX, ESI,
EDI and EBP are restored, and `RET 0x8` takes the two stack words.

## What the oracle checks

Each case calls the real wrapper with a record id, a gate, ECX and EDX preloaded and
the four preserved registers given distinct values, then compares the recorded
(unit, missile, record id, magnitude) list, EAX, ESP (entry + 4 + 8), the return into
the magic address and the preserved registers.

Fixed cases cover both range edges, the interior, the two values just outside the
range, a multiple of four, a gate that is not one, zero, a zero record id, negative
gates that are and are not multiples of four, and a case named
`negative_gate_outside_the_range_multiple_of_four` (0xffffffd0 is outside 0xc9..0xe0
and takes the multiple-of-four path).
Fifteen planted defects — range edges off by one, the second forward dropped, either
magnitude wrong, the two-bit test dropped, moved to another bit or inverted, the sign
path refused, the record id forwarded wrong or replaced by the gate, either register
forwarded as zero, and three variants of the leftover EAX — are each caught.

| address | name | notes |
| --- | --- | --- |
| `004cecc0` | `quake_decal_forward` | forwards (ECX unit, EDX missile, record id, 6 or 0x14) to `FUN_004cea00` |
