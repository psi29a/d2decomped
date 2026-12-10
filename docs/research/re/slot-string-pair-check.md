# FUN_0051e270 — `slot_string_pair_check`

An argument-free check with one data reference and no callers: the pointer at `0x72fb34`
references it, XrefsTo found nothing else (measured 2026-12-10). It reads two registered
strings through a tiny selector and answers zero for a failed pair, one from a decode or
the hex fill's own dword when it ended the run early.

## The disassembly (0x51e270..0x51e340)

| Address  | Instruction                             | Role                                             |
|----------|-----------------------------------------|--------------------------------------------------|
| 0x51e281 | `CALL FUN_005234d0`                     | entry bookend (storm-file.md frees registered buffers) |
| 0x51e288 | `CALL FUN_00523ab0` with ECX=0          | the selector: `[0x882744]` for key 0, `[0x88274c]` otherwise |
| 0x51e290 | `CALL FUN_00413750` on the pointer      | the real strlen (chat.md); 0x57 reporter on null |
| 0x51e2bc / 0x51e2fb | length 0x10 → `CALL FUN_0051ddd0` | hex fill over three stack locals (-0x14/-0x18/-0x1c); the dword answer becomes the result |
| 0x51e2b0 / 0x51e30c | length 0x1a → `CALL FUN_00522ae0` | residue decode; sets one regardless of its answer |
| 0x51e2d2 | `CALL FUN_0051bec0`                     | expansion test between the halves; zero ends the run carrying what the first half left |
| 0x51e2db | `CALL FUN_00523ab0` with ECX=1          | the second registered string, same length rules, no gate after it |
| 0x51e32a | `CALL FUN_005239c0`                     | exit bookend |

Two details worth pinning down. The gate stays unrun on a failed first half — a bad length
exits straight to the bookend with zero — and the fill's answer is the only value that
survives a zero expansion test, because the decode path overwrote the register with one
first. Any other first-half length zeroes the result through `XOR ESI,ESI` at 0x51e2f7.

## The oracle

`tools/emu/slot_string_pair_check.py` hooks the selector, both locals helpers (with their
ret-8 cleanups), the expansion test and the two bookends; strlen runs for real on
controlled strings and FUN_0041c340 is hooked inert with its one-dword cleanup for the
null case. Each recorded tuple carries the string pointer plus the frame-relative stack
locals, so the three locals stay pinned to -0x14/-0x18/-0x1c (-0x10 on decode). Checks
are the calls in order with their tuples, error code 0x57 on the null case and the
returned dword. Mutants `fail_returns_one`, `decode_keeps_zero`, `gate_ignored` and
`end_dropped` plant a failure path that answers one, a decode that keeps zero, a gate the
port skips and a dropped bookend; each is caught at the default count and at `--count 1`.
Cases cycle both lengths on either half, both fill results across the gate, the three
second-half outcomes and the null pointer.

The two global slots stay descriptive: they are what game init would fill, and this
function only reads them through the selector.