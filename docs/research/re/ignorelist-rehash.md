# ignorelist-rehash

The rehash pass of the chat ignore table, `FUN_006108d0`, traced against game.exe 1.14d
and modeled by an oracle that runs the real bytes.

| Address | Name | Notes | Counterpart |
| --- | --- | --- | --- |
| `FUN_006108d0` | `ignorelist_rehash` | ECX an ignore table: drains each bucket chain into a local list, grows the record array to twice its size via `FUN_006100b0`, then redistributes each node under the new mask; twin of `FUN_006101b0` shifted by 0x720 | no counterpart found in the tree; d2d owns its memory layout |

## Evidence

`objdump -d -M intel` over `0x6108d0..0x610a92` on 2026-12-15, diffed against
`0x6101b0..0x610372` with jumps and calls normalized: the 165 instructions match at
their relative offsets, so the two bodies are the same pass with different callee
targets. The stock bytes `0x6108d0..0x610a92` hash to
`fef3bd70a97499150211e6e3b6939a7d7ebf4856a3f253bcf4ca1137a59ecc79`; the oracle pins
that digest before it runs.

The callee contract check on the same day:

- `FUN_0060ecb0` (`stpl_list_unlink_all`, second instantiation): bare `RET`, drain body
  identical up to its loop target (`chat-ignorelist.md` describes this twin).
- `FUN_006100b0`: the same 97 instructions as `FUN_0060f9d0` with three call targets
  moved (the allocator and free helpers), `RET 0x4`, divides by the stride at
  `[descriptor+0xc]`.

The caller is `FUN_00610ca0` (`stpl_hash_grow_check`): past thirteen collisions in a
chain, and while the mask at `[this+0x24]` stays under 0x3ff, it zeroes the counter and
calls this pass. `chat-ignorelist.md` line 382 lists that chain; `names.tsv` keeps
`ignorelist_insert` (`FUN_00610d60`) beside it.

## What it does

The table object holds the mask at `+0x24`, the record array at `+0x1c`, and a
sixteen-byte descriptor at `+0x14` (`capacity`, `count`, `array`, `stride`). Each
record is a list header whose terminator link sits at `+4`; nodes embed their links at
`+4` with the negative encoding of `h-lists.md`.

The pass runs four phases (addresses are the sibling's plus `0x720`):

1. `0x610923..0x61099e` drains each record into a local list built on the frame.
2. `0x6109a3..0x6109e8` calls the grower with `2n`; records not already marked 4 are
   drained and rewritten `{4, rec+4, ~(rec+4)}`; the mask becomes `2n-1`.
3. `0x6109f0..0x610a4f` moves each node into the record its hash selects under the new
   mask.
4. `0x610a51..0x610a92` empties the local header and restores its terminator.

## What belongs to it

The grow check `FUN_00610ca0` is the single caller (`names.tsv`). The drain instantiation
`FUN_0060ecb0` and the grower `FUN_006100b0` are called with the object in `ECX`; both
are traced elsewhere. The twin `FUN_006101b0` carries its own doc and oracle
([stpl-hash-rehash.md](stpl-hash-rehash.md), `tools/emu/stpl_hash_rehash.py`).

## Oracle

    cd tools/emu && .venv/bin/python ignorelist_rehash.py --exe /path/to/game.exe --count 300
    cd tools/emu && .venv/bin/python ignorelist_rehash.py --exe /path/to/game.exe --mutation-check

The oracle runs `FUN_006108d0` on real bytes with the drain and the grower replaced by
stand-ins of matching contract, builds tables of 0 to 4 buckets whose nodes carry the
hashes of a fixed or random tuple, and compares the arena, the stack window under the
entry ESP, the registers and the call log against a model transcribed from the
disassembly. `--mutation-check` plants the sibling's defects with the addresses moved.
