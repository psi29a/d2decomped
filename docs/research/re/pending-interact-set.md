# pending_interact_set: arming the client's pending interaction

The tracing agent chose the name below after collision.md "pending interact"
(which describes what the four fields hold and names the readers). The oracle:

```sh
cd tools/emu && .venv/bin/python pending_interact_set.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00460780` | `pending_interact_set` | Fastcall ECX a kind word, EDX a record pointer P, two stack words (RET 8): when P is non-null, the dword at P is 0 and the pointer T at P+0x14 is non-null, it writes into T — +0x150 = 1, +0x154 = ECX, +0x158 = the first stack word (the target type), +0x15c = the second (the target id). A failed gate leaves T untouched; EAX ends as the type word on the taken path and as it arrived otherwise | no counterpart found in the tree: d2d models these clicks through walk.cpp and commands.cpp `walk_to` (collision.md) |

## Callers

XrefsTo measured 2026-12-21 found nine sites, each a click path:
`d2d_click_object_by_id` (`click_object_by_id`, names.tsv) at 0x4619c7; two in
`d2d_click_skill_walk_in_range` at 0x461bc2/0x461bd6; two in `FUN_00461c70`;
three in `click_unit_interact` (`FUN_00461dc0`) at 0x461ed2/0x461fa9/0x461ffc;
and one in `FUN_00641f20` at 0x641f4d — the site collision.md describes, which
also sets the flag itself first. The kinds seen at the sites include 0x13, the
walk command id.

## Notes

- The gates are `P != 0`, `*P == 0` and `T != 0`; with `count − base` style
  arithmetic absent here, nothing wraps: this is a three-way AND of liveness
  tests. The oracle fixes one state per failed gate plus the taken path.

## The disassembly

The body spans `0x460780`..`0x4607c1`: prologue at 0x460780..0x460781, the
three gates at 0x460783..0x460790, the four stores at 0x460792..0x4607ba, and
the epilogue `POP EBP / RET 8` at 0x4607c0..0x4607c1. Re-check: disassemble
`0x460780`..`0x4607c2`.

## The oracle

`tools/emu/pending_interact_set.py` runs the real code on structs it builds
(four fixed gate states plus 1000 random ones) with T's four fields preset to
a sentinel, and checks the written fields, the untouched ones and EAX.
`--mutation-check` plants five model defects and requires each to be caught:
`gate_ignored`, `kind_swap`, `type_id_swap`, `one_short`, `ret_w2`.
