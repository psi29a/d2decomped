# FUN_004c9990 — `charge_copy_batch`

collision.md's batch 10 records this as the Charge copy batch: "as many copies
as the skill node's `+0x20` holds (0, then one more each client frame it runs,
two at most: `FUN_004c9db0`), 15 pixels apart back down the path's way
(`FUN_00648300`), each drawn a frame older than the last. Under the unit when it
goes down the screen, over it when up." Its two callers are
`unit_selected_skill_dispatch`: 0x4d8520 passes the literal 1, 0x4d85c0 the
literal 0.

## The disassembly (0x4c9990..0x4c9b36, fastcall, `RET 0x4`)

ECX carries the unit and EDX a sprite id the body stores at `[EBP-0x34]` and
later forwards unread to the draw. The stack argument gates the whole body.

| Address   | Instruction                                        | Reading                                              |
|-----------|----------------------------------------------------|------------------------------------------------------|
| 0x4c999e  | `CALL FUN_00620250` with (unit)                    | the selected skill node; `ret 4`                     |
| 0x4c99aa  | `JZ 0x4c9b2e`                                      | a null node exits at once, leaving the unit alone     |
| 0x4c99b2  | `CALL FUN_00620650` / `CALL FUN_006206b0`          | the unit's screen x and y; `ret 4` each              |
| 0x4c99d2  | `CALL FUN_00648300` with (unit, &a, &b)            | the path's way; `ret 0xc`, 0 / 0 without one          |
| 0x4c99d7  | `CMP [EBP+8],0` then `CMP EDI,0`                   | the gate: see below                                   |
| 0x4c9a04  | `CMP ECX,EAX` / `LEA` pair                         | the divisor: half of \|b\| + 2\|a\| or \|a\| + 2\|b\| |
| 0x4c9a1b  | `MOV ECX,1`                                        | a zero divisor becomes 1                              |
| 0x4c9a28  | `IDIV ECX` twice                                   | `a * 15 / divisor` and `b * 15 / divisor`, truncated  |
| 0x4c9a3c  | `CALL FUN_004f51d0`                                | the renderer's perspective flag; plain `RET`          |
| 0x4c9a47  | `SAR EBX,8`                                        | the frame base: the unit's +0x44 word shifted down    |
| 0x4c9a54  | `CALL FUN_00644500`                                | `skill_get_20`: the copy count; `ret 4`               |
| 0x4c9a5b  | `JLE 0x4c9b27`                                     | a count of 0 or less skips the loop                   |
| 0x4c9a87  | `SUB [EBP-8],1` / `JNS` / `ADD [EBP-8],8`          | the frame word steps down, wrapping up by 8           |
| 0x4c9aa0  | `MOV [ESI+0x44],ECX`                               | the stepped word is stored back, `<< 8`               |
| 0x4c9ab1  | `CALL FUN_00620410` / `CALL FUN_006203b0`          | the exact y and x; `ret 4` each                       |
| 0x4c9abe  | `CALL FUN_004f67c0`                                | `renderer_project_scaled`; `ret 0x18`                 |
| 0x4c9ac3  | `CALL FUN_0045afc0` / `CALL FUN_0045afd0`          | the two view offsets, added to the screen point       |
| 0x4c9ae6  | `SUB EAX,EDI` / `SUB ECX,EBX`                      | the running pair, subtracted on both paths            |
| 0x4c9b03  | `CALL FUN_00471ec0`                                | the draw (unit, sprite id, x, y, 1, 0); `ret 0x10`    |
| 0x4c9b0e  | `ADD` pair                                         | the offsets step by the quotients                     |
| 0x4c9b27  | `SHL EBX,8` / `MOV [ESI+0x44],EBX`                 | the incoming frame word's high bits, shifted back     |

The gate at 0x4c99d7 compares the stack argument with zero and then `b` with
zero: the body runs only when the argument is set and `b` is not negative, or
the argument is clear and `b` is. Either side failing jumps to 0x4c9b2d, the
epilogue, so nothing is drawn and the unit's +0x44 word keeps its incoming
value.

The divisor is built from the two words' magnitudes. `|a| > |b|` gives
`(|b| + 2|a|) >> 1`, otherwise `(|a| + 2|b|) >> 1`; a zero result becomes 1 at
0x4c9a1b. Each word is then `word * 15 / divisor` through `IDIV`, which
truncates toward zero.

The running offsets start at `count` times the quotients and step down by them
when the stack argument is set, and start at one quotient and step up by it when
the argument is clear. Both paths subtract the running pair at 0x4c9ae6 /
0x4c9aec; the only difference is where the pair starts and which way it moves.

The two view offsets are leaf getters: 0x45afc0 answers `[0x7a520c] -
[0x7a5214]` and 0x45afd0 answers `[0x7a5208] - 8`. automap.md records
`0x7a520c` as the player's client x less W/2 and `0x7a5208` as the client y
less H/2 plus 16, and menu.md records `FUN_0045aea0` as setting `0x7a5214` to
−W/4, +W/4 or 0 for the side panel. They are added to the point the projection
wrote, so they shift the drawn copies with the view.

## The projection

`renderer_project_scaled` (0x4f67c0) checks the driver's mode, asserts
`[0x72da48]` is set, then forwards `[EBP+8]`, `[EBP+0xc]`, `[EBP+0x14]` and a
constant zero tall flag to the driver slot at `[[0x7c8cc0]+0x68]`, which is
`FUN_0050de10`. That function is the whole of the screen point:

| Step | Reading |
|------|---------|
| `EDX = (x - [0x880b60]) * 24 >> 16`, `ECX = (y - [0x880b68]) * 24 >> 16` | the camera-relative offsets, `LEA *3` then `ADD *2` three times |
| `EAX = (ECX + EDX) * 0x2d4`, `EBX = (EAX * 0x376) >> 20` | the depth |
| `entry = table[(depth - 0x1000) & 0x1fff]` | the perspective table at `[0x880b6c]` |
| `out_x = (((ECX - EDX) * entry) * 0x2d4) >> 20 + ([0x7c9138] >> 1)` | the screen x |
| `ESI = (entry * (EDI >> 10)) >> 20` | the size term |
| `out_y = ([0x7c913c] >> 1) + ESI - 0x10` | the screen y |
| `EDI = (((EDI >> 10) + 0x37400) * table[(depth - 0xf80) & 0x1fff]) >> 20` | the far term |
| `[0x880b64] = ((ESI - EDI) * 0x466) >> 10` | the sprite size; `0x4cc` on the tall branch |

The `CDQ` at 0x50de7e clobbers `EDX` before both screen bases are formed, so
each base is the screen half on its own and the point's own offset enters only
through the table term. The wrapper's constant zero tall flag means the `0x4cc`
branch at 0x50ded0 is unreachable from this caller.

## The oracle

`tools/emu/charge_copy_batch.py` plants a skill node, the path pair, the screen
and exact positions, the perspective flag, the copy count, the frame word and
the three view words, then runs the function with the twelve callees hooked at
the `ret n` the disassembly confirms (1, 1, 1, 3, 0, 1, 1, 1, 0, 0, 6, 4 for
0x620250, 0x620650, 0x6206b0, 0x648300, 0x4f51d0, 0x644500, 0x6203b0, 0x620410,
0x45afc0, 0x45afd0, 0x4f67c0 and 0x471ec0). The projection hook runs
`FUN_0050de10`'s arithmetic — re-derived above and checked against game.exe
over a grid of 714 points at both tall flags — writing the screen point through
the two out-pointers and the sprite size at 0x880b64. The draw hook records the
+0x44 word it sees, so the per-copy frame steps are checked copy by copy and
not only the restored word.

The model recomputes each step from the table above, wrapping each stored word
to 32 bits like the CPU and truncating each division like `IDIV`. Fixed cases
cover both subtract paths, the gate on each side, a null skill node, a zero
count, a frame word that wraps past zero and one that starts negative; random
cases re-roll everything. Nine planted defects — `count_from_caller`,
`gate_ignored`, `pair_step_wrong`, `helpers_ignored`, `frame_base_wrong`,
`frame_wrap_lost`, `bases_swapped`, `size_ignored` and
`null_node_still_draws` — each diverge on a fixed case, so each is caught at
the default count and at `--count 1`.

d2d's counterpart is `rules::charge_copies` (components/rules/ui/unit_copies.hpp),
which computes the copy offsets only; the screen placement and the frame steps
traced here are not part of it.