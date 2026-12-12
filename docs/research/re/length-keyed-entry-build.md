# FUN_0051dfc0 — `length_keyed_entry_build`

One member of the registered-string family around `DAT_00881c48`, twin to
slot_string_pair_check's selectors: the string arrives in EDI, the output struct pointer
in ESI, one stack dword S (callers push it) and EBX travel through untouched. Callers:
`FUN_0051e340` and three sites inside `FUN_0051e0b0`.

## The disassembly (0x51dfc0..0x51e097)

| Address  | Instruction                          | Role                                            |
|----------|--------------------------------------|--------------------------------------------------|
| 0x51dfd1 | `CALL FUN_00413750` on EDI           | the real strlen (chat.md); null reaches the reporter with 0x57 and answers zero |
| 0x51dfd9 / 0x51dfdb | length 0x10 / 0x1a tests     | the route picker                                 |
| 0x51dffa | `CALL FUN_00522ae0`                  | residue decode for 0x1a, with a null-EDI guard before it; no success test on its answer |
| 0x51e017 / 0x51e082 | `PUSH 0x1a` / `PUSH 0x18`      | the tag each route carries into its registration helper |
| 0x51e028 / 0x51e08d | `CALL FUN_0051dc80` / `CALL FUN_005209d0` | register the entry: ECX = ESI+0x10, EDX = the frame pair {S, EBX}, tag on the stack; both end `RET 4` |
| 0x51e043 | `CALL FUN_0051ddd0`                  | hex fill for 0x10 over two frame locals; a zero answer returns without registering |

The entry it packs into ESI is `{len, local at +4, local at +8, 0}` — the two locals come
from whichever helper ran (the -0x18/-0x24 pair for decode, the -0x34/-0x24 pair for the
fill), and any other length or a null string leaves the struct alone with an answer of
zero.

## The oracle

`tools/emu/length_keyed_entry_build.py` lets the strlen run for real on controlled
buffers, so the route choice is genuine; the decode and hex-fill helpers and both
registration helpers are hooked, each writing one distinctive pattern into the pointer
arguments it holds so verify can pin which local lands in which output slot. Cases cycle
hex success, hex failure, decode, an unrelated length and a null EDI (which must reach
the reporter with 0x57); the pass-through pair {S, EBX} is read back at the registration
helper's EDX. Mutants `tag_swapped`, `fields_swapped`, `null_builds_entry` and
`fail_returns_one` plant the two tags exchanged, the +4/+8 slots exchanged, an entry
built for a null string and a zero fill answering one; each is caught at the default
count and at `--count 1`.

One harness note: `e.arg(0)` is the last-pushed argument, which for the decode call is
the -0x24 local — the first draft had that reversed, and the mismatch showed up as a
swapped slot immediately.