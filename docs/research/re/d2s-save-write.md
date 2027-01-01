# SOURCE: d2s save write — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited`: `00569ad0`
(677 bytes), `PLAYER\PlrSave2.cpp`, refs bit-buffer.md:95 (the save checksum's
caller list, which names it "the save writer"), net-join.md:1062 (the host
serialize writes the .d2s into an 8 KB buffer through it), player-frontier.md:91
(the orphan wrapper `d2s_write_size` calls it) and net-packets.md:916 (its
writers don't touch data +0x2c). Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x569ad0 0x569d80 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00569ad0` | `d2s_save_write` | The .d2s writer: sequences one character's record into the caller buffer — six section writers over a cursor cell, two `items_write_at` passes over separate cells joined by a clamp formula, the corpse section between them and again after, and under a gate on the context's +0x70 word the "jf"/"kf" pet pairs; stores the written size in the caller's word and the buffer's +8, its save checksum answer in the buffer's +0xc; returns 0 or the failing writer's code, 2 for a null record or one whose first word is nonzero. `tools/emu/d2s_save_write.py` runs it | `write_save` (components/d2s/d2s_write.hpp): the same file, but for the two differences under "The whole file" |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## Reading

`XrefsTo 0x569ad0` on 2026-12-21 lists four call sites: `00532393` in
`FUN_00532340`, the host join serialize of net-join.md:1062 (the .d2s goes into
an 8 KB buffer for game +0x6a = 1 or 2); `005322bf` in `FUN_00532240`, which
writes the file straight away in single player; `00531d4c` in `FUN_00531d30`,
the orphan wrapper `d2s_write_size` (player-frontier.md:91); and `00531f1c` in
`FUN_00531eb0`. The serialize callers pass 0x2000 as the limit word, zero the
size word before the call and read it afterwards.

The function takes the buffer in the first stack word, a size out-pointer in
the second and a third word added to the buffer address for the sections' end;
ECX is a context whose +0x70 word gates the pet-list pairs, EDX the character
record. `RET 0x14`. The frame opens with a stack allocation (`0x6831b0`, which
moves ESP down by its 0x801c-byte request) and a cookie store; both epilogues
end with a cookie check (`0x681a48`) that leaves EAX as it was, so a stopped
run returns the failing writer's own code.

The run starts by zeroing the size word and testing the record: a null record
or one whose first word is nonzero exits with EAX 2 and the size word left at
0. Otherwise two cursor cells on the stack do the work — the first starts at
the buffer, the second points at a scratch word further down the frame.

Six section writers run over the first cell, each as fastcall ECX context, EDX
record with `&cell` and the end pushed: `d2s_header` (`0x568f20`, d2s-header.md),
`d2s_quests_write` (`0x569320`), `d2s_waypoints_write` (`0x5693e0`), the
intro/congratulation section `0x569490` (tag 0x7701, quests-act5.md),
`d2s_stats_write` (`0x569540`) and `d2s_skills_write` (`0x5696f0`) — player-frontier.md
documents their contracts and the "too little room" answers. A nonzero answer
from any writer stops the run with that code. Then `items_write_at`
(`0x5697b0`, items and a flag word of 1, on top of two caller words) runs over
the second cell, and the corpse-section writer — which corpse a save keeps,
combat.md:1241 — follows on the same cell.

Two frame words then meet: the items' travel (the second cell minus its start,
stored before the corpse ran) and the space that was left when the items began
(the end minus the first cell). The +0x70 gate of the context admits the "jf"
writer (`0x5699a0`) and the "kf" writer (`0x569a00`, hireling.md:90) — they run
on the second cell too — and afterwards the two words are compared signed: when
the travel exceeds the space left, a second `items_write_at` receives a
combined adjustment instead of the end; otherwise it receives the end. That
second items pass runs over the first cell with flag word 0, then the corpse
writer follows once more, ungated, and the gate admits the pet pair again at
the end, each of those tail writers taking the previous answer's word (a 0 by that
point) besides `&cell`, the end and a caller word.

On the clean pass the size is the first cell minus the buffer: it goes into the
caller's out-word and the buffer's +8, then `save_checksum` (`0x411130`,
bit-buffer.md) runs over the buffer with its size as the second argument and
its answer lands in the buffer's +0xc; the function returns 0.

## The oracle

`tools/emu/d2s_save_write.py` hooks the thirteen callees with scripted per-case
values and advances, presets a record block, a context block with its gate
word, the buffer (whose +8/+0xc words start as markers) and the size word.
Twelve fixed cases cover the plain run with the formula's low arm and both pet
pairs, the formula's high arm (F2), a failure at the second section (F3), a
nonzero record word (F4) and a null record (F5), failures at the first items
pass (F6), the first corpse pass (F7), the first pair's opening entry (F8) and
the tail pair's golem entry (F9), a zero-moves boundary run (F10) and a failure
at the second items pass after its formula ran (F11); 1000 random cases mix the
rest. It checks the call trace with arguments, registers included — the trace
labels are d2s_header/quests_write/waypoints_write/intros_write/stats_write/
skills_write/items_write_at/corpse_write/merc_write/golem_write plus the frame
allocation and the cookie check — the size word, both buffer words, the
untouched gate word, the returned EAX on each exit, the preserved EBX/ESI/EDI
and the ESP the `RET 0x14` leaves. Eight planted model defects (each pet pair
skipped, the record gate ignored, a stopped run storing the size instead of 0,
the two buffer words swapped, the items' caller words swapped, the formula's arm
forced, the second items pass's advance forgotten) are caught at the default
count and at `--count 1` (runs of 2026-12-21: ok 1012 and ok 13 cases; each
mutation printed "caught").

Run: `cd tools/emu && .venv/bin/python d2s_save_write.py --exe /path/to/game.exe --mutation-check`

## The whole file

`tools/emu/d2s_whole_file.py` runs the writer with the list writers under it
for real (`FUN_005697b0`, `FUN_005697f0`, `FUN_005699a0`, `FUN_00569a00`) and
the checksum; the six section writers, the inventory walk and one item's bytes
(`FUN_006313e0`) are the oracle's. `tests/test_d2s_whole_file.cpp` holds
`write_save` to its sizes and checksums. d2d differs twice:

- **A corpse's 12 bytes.** A dword the writer never sets (`0x56994e` reads it
  from its own frame), then the corpse's x and y. The reader steps over all 12
  (`FUN_0056a830`). d2d writes zeros.
- **A file past 0x2000 bytes.** Every caller passes that limit. The first items
  pass measures the lists in a 0x8000-byte scratch; when they don't fit, the
  second gives the player's items only what the corpse and the pets leave. The
  item that doesn't fit makes `FUN_006313e0` answer 0, and `FUN_005316d0` ends
  the process (line 0x75c, `0x53171b`): the game closes, the save on disk is
  the last one. d2d writes the whole file and reads it back; game.exe reads
  only 0x2000 bytes of it (`FUN_005344b0`).

### The pets' readers

| Address | Reading | d2d |
|---|---|---|
| `FUN_0056ac10` | Stack: merc unit or 0, `&cursor`, end, version, error out; ECX the game. A classic game, or no room for the tag: 0, nothing moved. A tag other than "jf": 0x16. With a merc its item list follows (`FUN_0056a7e0`; an error is 0x16 too), goes on it, and a living merc's life (stat 6) is filled to its maximum. | `parse_merc`; the life in `Fight::merc_joins`. A save without "jf" loads with no merc items instead of being refused |
| `FUN_0056ae50` | Stack: `&cursor`, end, version; ECX the game, EDX the player. A classic game, or no room: 0, nothing moved. A tag other than "kf": 0x17. Then a byte: 0 no golem, else its item (`FUN_0056ace0`); 0x17 when the player has no Iron Golem skill or the item doesn't read. | `parse_golem`; without the skill the save loads (deviations.md) |

The oracle runs both on the files it wrote, down to the making of one item
(`FUN_00558cb0`), and their refusals; the test holds the C++ readers to the
same ends.

Run: `cd tools/emu && uv run python d2s_whole_file.py --mutation-check`

### Loading the corpse list

A save of version 0x5c or up reads it in `FUN_0056a830` (from `FUN_0056b180`,
after the player's own list):

- "JM" and a word count, 0 or 1. Its refusals all answer 0x15, with an error
  word: 0x66 the list cut before the count, 0x67 another tag, 0x68 a count past
  1, 0x69 a corpse's 12 bytes cut short.
- Per corpse, the 12 bytes (stepped over) and its own item list, read by
  `FUN_0056a7e0` -> `FUN_005337f0` with mode 0, as the player's: `FUN_005335e0`
  -> `FUN_00531210`, each item placed by its mode (a worn one through
  `FUN_005606b0`, requirements skipped). An item with no place is deleted and
  its socketed items with it.
- **No event 4.** `FUN_00531520`, which places a corpse's items and raises
  `0x543d80` for them, is `FUN_00533850`'s: the saves before 1.09
  (`FUN_00534020`). d2d loads only later ones, so a save's corpse moves no
  quest as it loads.

`tools/emu/d2s_corpse_load.py` runs these on made-up bytes and
`tests/test_d2s_corpse_load.cpp` holds `parse_corpse` to the same reads. d2d's
reader takes two things game.exe refuses: a file that ends without the list,
and a count past 1 (the lists are read one after another).

Run: `cd tools/emu && uv run python d2s_corpse_load.py --mutation-check`

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_005343a0`, `FUN_005344b0` | fopen, 0x2000 bytes at most, fclose, then the reader / writer; no other rule | reads and writes its saves whole and atomically (components/d2s/save_file.hpp) |
