# SOURCE: Storm intrusive list helpers — game.exe 1.14d

`SOURCE` rows (Storm, statically linked) of `build/gaps/functions.tsv`
that were `untouched` on 2026-11-24, with a setter next to the cited
`storm_get_7792f4` of [source-frontier.md](source-frontier.md).
`tools/gaps.py` counts no callers for them but one for `FUN_00420750`
(`FUN_00420790`) and one for `FUN_0041c770`; rows ending in `_2`, `_3`
or `_4` are further copies of the same code. A list keeps its link offset at `+0` and its terminator
link at `+4`; a link keeps the previous link at `+0` and the next node at
`+4`, or the terminator's address complemented (negative) after the last
node; a list's terminator `+8` is its first node. Read from the
disassembly; each row is run by `tools/emu/storm_list.py` (its
`gaps-runs` line) on well-formed lists of 0 to 6 nodes against a model,
with `--mutation-check`. Re-check with `tools/ghidra/fn.py <address>`. The
**d2d** column is as in [game-frontier.md](game-frontier.md); d2d keeps
its lists in standard containers.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041c3a0` | `slink_next_link_2` | Another copy of `slink_next_link` (`FUN_004203f0`): the same reading, run on the same cases | no counterpart |
| `FUN_0041c560` | `slist_link_or_terminator_2` | Another copy of `slist_link_or_terminator` (`FUN_00420520`): the same reading, run on the same cases | no counterpart |
| `FUN_0041c580` | `slist_link_2` | Another copy of `slist_link` (`FUN_00420540`): the same 161 bytes (compared byte for byte in the image), run on the same cases; `FUN_0041c840` is its only caller, with mode 0 | no counterpart |
| `FUN_0041c630` | `slist_next_node_2` | Another copy of `slist_next_node` (`FUN_004205f0`): the same reading, run on the same cases | no counterpart |
| `FUN_0041c690` | `slist_unlink_2` | Another copy of `slist_unlink` (`FUN_00420650`): the same reading, run on the same cases | no counterpart |
| `FUN_0041c700` | `slist_raw_next_2` | Another copy of `slist_raw_next` (`FUN_004206e0`): the same reading, run on the same cases | no counterpart |
| `FUN_0041c770` | `slist_clear_2` | Another copy of `slist_clear` (`FUN_00420750`): the same reading, run on the same cases | no counterpart |
| `FUN_0041c7b0` | `slist_destroy_2` | Another copy of `slist_destroy` (`FUN_00420790`): the same reading, run on the same cases | no counterpart |
| `FUN_0041c840` | `slist_new_node_2` | As `slist_new_node` (`FUN_00420820`) with the tag `".?AUHANDLER@"` (0x708434) | no counterpart |
| `FUN_0041c8a0` | `slink_delete_2` | Another copy of `slink_delete` (`FUN_00420880`): the same reading, run on the same cases | no counterpart |
| `FUN_0041e900` | `slink_next_link_3` | Another copy of `slink_next_link` (`FUN_004203f0`): the same reading, run on the same cases | no counterpart |
| `FUN_0041eb40` | `slist_link_or_terminator_3` | A third copy of `slist_link_or_terminator` (`FUN_00420520`): the same reading, run on the same cases | no counterpart |
| `FUN_0041eb60` | `slist_unlink_3` | Another copy of `slist_unlink` (`FUN_00420650`): the same disassembly (66 bytes, 22 instructions) as `FUN_00426c10` and `FUN_0045bb70`, which are further items on the same machine. XrefsTo: 0 (2026-12-04) | no counterpart |
| `FUN_0041ed90` | `slist_link_3` | Another copy of `slist_link` (`FUN_00420540`): the same 161 bytes (compared byte for byte in the image), and the same 161 bytes as `FUN_00426b00`, a later item on the same machine. XrefsTo: 1, `FUN_0041eed0` (2026-12-04) | no counterpart |
| `FUN_0041ee40` | `slist_clear_3` | Another copy of `slist_clear` (`FUN_00420750`): the same 61 bytes (compared byte for byte in the image), and the same 61 bytes as `FUN_00426cf0`. XrefsTo: 3, in `FUN_0041f460` and `FUN_0041f6a0` (2026-12-04) | no counterpart |
| `FUN_0041f350` | `slist_count_splice` | `ECX` object, record (`RET 4`; a record argument of 0 runs nothing): per record the `+0x10` chain reaches, its `+0xc` grows by 1 and its `+4` chain is walked past the records whose count is below that new count; the record the walk left is unlinked (its previous link's word is written at the complement of its `+4` when that is negative, else at that `+4` plus the record minus the previous link's `+4`) and, when the walk left another record, takes the walked record's slot; the walked record is then linked after the record whose count stopped the walk or after the object's `+0x3060` head when the walk reached none, their `+0x10` words swap with the `+0x14` back pointers repaired, the object's `+4` grows by 1, and the walk goes on at the `+0x10` word the swap left; returns 0 | no counterpart |
| `FUN_004203a0` | `storm_set_7792f4` | Value (`RET 4`): `DAT_007792f4` = value, returns 1 (the getter is `storm_get_7792f4`) | no counterpart |
| `FUN_004203f0` | `slink_next_link` | `ECX` link, offset (`RET 4`): the next link: a negative next `+4` complemented (the terminator); else next + offset, and for a negative offset the link's own offset, link − its previous link's next | no counterpart |
| `FUN_00420520` | `slist_link_or_terminator` | `ECX` list, link (`RET 4`): the link, or the terminator `+4` when it is 0 | no counterpart |
| `FUN_00420540` | `slist_link` | `ECX` list, node, mode, anchor (`RET 0xc`; the node is its own link, offset 0; anchor 0 is the terminator): a linked node is first unlinked as `slist_unlink`; mode 1 links it after the anchor (the anchor's next link, as `slink_next_link` with the list's offset `+0`, takes it as previous), any other mode before it | no counterpart |
| `FUN_004205f0` | `slist_next_node` | `ECX` list, link (`RET 4`; 0 for the terminator): the link's next node `+4` when positive (signed), else 0, so the first node for 0 and 0 past the last | no counterpart |
| `FUN_00420650` | `slist_unlink` | `ECX` list, link (`RET 4`; 0 for the terminator): with a non-zero previous link, the next link (as `slink_next_link` with the link's own offset) takes the previous link, the previous link's next takes the link's next, and the link becomes 0, 0; nothing when its previous link is 0 | no counterpart |
| `FUN_004206e0` | `slist_raw_next` | `ECX` list, link (`RET 4`): the link's next `+4`, or the list's first node `+8` when the link is 0, as stored (negative at the end) | no counterpart |
| `FUN_00420750` | `slist_clear` | `ECX` list: while the first node `+8` is positive, unlinks it as `slist_unlink` taking the node itself as its link (a link offset of 0) | no counterpart |
| `FUN_00420790` | `slist_destroy` | `ECX` list: `slist_clear`, then unlinks the terminator `+4` itself, which ends 0, 0 | no counterpart |
| `FUN_00420820` | `slist_new_node` | `ECX` list, mode, size, flags (`RET 0xc`): `FUN_00413020(size + 0xc, ".?AUWNDREC@@" 0x708850, -2, flags | 8)` (`SMemAlloc`); a non-null node gets a 0, 0 link, and a non-zero mode links it as `slist_link(node, mode, 0)`; returns the node | no counterpart |
| `FUN_00420880` | `slink_delete` | `ECX` node, flags (`RET 4`): unlinks the node's link at `+0` as `slist_unlink`; with flags bit 0, `FUN_00412650(node, 0x6cc824, -1, 0)` (`SMemFree`); returns the node | no counterpart |
| `FUN_00426b00` | `slist_link_4` | Another copy of `slist_link` (`FUN_00420540`): the same 161 bytes as `FUN_0041ed90` (`slist_link_3`), its 73 instructions matching that one with the jump targets taken relative to its own start (the two disassemblies, compared 2026-12-05), and the same cases run on it by the same oracle. XrefsTo: 1, `FUN_00426dc0` at 0x426e05 (2026-12-05). Run: `cd tools/emu && .venv/bin/python slist_link_copies.py --exe /path/to/game.exe --mutation-check` | no counterpart |
| `FUN_00426c10` | `slist_unlink_4` | Another copy of `slist_unlink` (`FUN_00420650`): the same 66 bytes as `FUN_0041eb60` (`slist_unlink_3`), its 27 instructions matching that one with the jump targets taken relative to its own start (the two disassemblies, compared 2026-12-05), and the same cases run on it by the same oracle. XrefsTo: 0 (2026-12-05). Run: `cd tools/emu && .venv/bin/python slist_unlink_copy.py --exe /path/to/game.exe --mutation-check` | no counterpart |
| `FUN_0045b9a0` | `slink_next_link_4` | Another copy of `slink_next_link` (`FUN_004203f0`): the same 36 bytes and 18 instructions, `ECX` a pointer to a pair of dwords and one stack word (argument on the stack, cleaned by the function, `ret 4`). The answer is `~next` when the signed `next` at `ECX + 4` is negative, and otherwise `next + word`, that word standing for `ECX - [[ECX] + 4]` when it is itself negative; `ECX` comes back as the span on that path and as the pair otherwise. Its jump targets are the ones of `FUN_004203f0` taken relative to its own start (the two disassemblies, compared 2026-12-05). It stores nothing. XrefsTo: no in-image reference (2026-12-05). Run: `cd tools/emu && .venv/bin/python slink_next_link_copy.py --exe /path/to/game.exe --mutation-check`, which prints one `caught` line per mutant | no counterpart |
| `FUN_0045bb70` | `slist_unlink_5` | Another copy of `slist_unlink` (`FUN_00420650`): the same 66 bytes and 27 instructions as `FUN_0041eb60` (`slist_unlink_3`) and `FUN_00426c10` (`slist_unlink_4`), the jump targets taken relative to each function's own start (the disassemblies compared 2026-12-06), and the same cases and the same mutants run on it by the same oracle: `ECX` the list, one stack word the link (argument on the stack, cleaned by the function, `ret 4`), the link's own `+4` when that word is 0, nothing when the link's `+0` is 0. XrefsTo: no in-image reference (2026-12-05). Run: `cd tools/emu && .venv/bin/python slist_unlink_copy.py --exe /path/to/game.exe --mutation-check`, which prints one `caught` line per mutant | no counterpart |
| `FUN_0045bd40` | `slist_destroy_3` | Another copy of `slist_destroy` (`FUN_00420790`): the same 60 bytes and 22 instructions, its jump targets taken relative to its own start (the two disassemblies compared 2026-12-05). `ECX` the list and no stack argument (`RET`, so no argument word is popped): `0x45bd00` (61 bytes, the body of `slist_clear` (`FUN_00420750`) with the targets taken relative to its own start) runs with that same `ECX`, and the word it answers is overwritten by the `LEA` that follows. The link at `ECX + 4` is then unlinked as `slist_unlink`: the write address is the link's `+4` plus the link less the previous link's `+4` when that `+4` is signed non-negative (0x0 .. 0x7fffffff), and the complement of the link's `+4` when it is negative (0x80000000 .. 0xffffffff); the previous link takes the link stored at that address, the previous link's `+4` takes the link's `+4` read again after that store, and the link becomes 0, 0. Nothing happens when the link's `+0` is 0. EAX holds the link address (`ECX + 4`) at the `RET`. XrefsTo: 0 (2026-12-05) | no counterpart |
| `FUN_0045bdd0` | `slist_new_node_3` | As `slist_new_node` (`FUN_00420820`): the same 34 instructions with the node size `[ebp+0xc] + 0x130` instead of `+ 0xc` and the tag `".?AUTALLOCREC@@"` (0x711480) instead of `".?AUWNDREC@@"` (0x708850), which is the 3 bytes of its 85 against 82 (the disassemblies compared 2026-12-05). `ECX` list, mode, size, flags (arguments on the stack, cleaned by the function, `ret 0xc`): `FUN_00413020` (`storm_mem_alloc`, arguments on the stack, cleaned by the callee) with `(size + 0x130, 0x711480, -2, flags \| 8)`, the size wrapping at 32 bits; a node the allocation answers gets a 0, 0 link, and a non-zero mode links it with `0x45bbe0` (the same 73 instructions as `slist_link` (`FUN_00420540`), the jump targets taken relative to its own start) on the list, the node, the mode and 0, whether or not the allocation answered; returns the node, 0 when the allocation answers 0. XrefsTo: 0 (2026-12-05) | no counterpart |
| `FUN_0045be30` | `slink_delete_3` | Another copy of `slink_delete` (`FUN_00420880`): the same 81 bytes and 32 instructions, its jump targets taken relative to its own start (the two disassemblies compared 2026-12-05). `ECX` node, flags (argument on the stack, cleaned by the function, `ret 4`): with a non-zero `+0` the node is unlinked as `slist_unlink` taking the node itself as its link — the write address is the node's `+4` plus the node less the previous link's `+4` when that `+4` is not negative (0x0 .. 0x7fffffff), and the complement of the `+4` when it is (0x80000000 .. 0xffffffff) — and bit 0 of the low byte of the flags word then runs `0x412650` (`SMemFree`, the name the `slink_delete` row uses) with the words (node, 0x6cc824 "delete", -1, 0); the node is returned, 0, 0 left behind. `ECX` at that call is the node's `+4` read again after the unlink's stores, or the node itself when the `+0` is 0. XrefsTo: 0 (2026-12-05) | no counterpart |
| `FUN_0045be90` | `slink_delete_free_value` | One stack word, the node (argument on the stack, cleaned by the function, `ret 4`): the node's `+4` is clamped (the word itself when it is positive as a signed word, 0 when it is 0 or negative) and returned in EAX; with a non-zero `+0` the node is unlinked as in `slink_delete` (`FUN_00420880`), the write address being the complement of the `+4` read again when that `+4` is negative and `+4 + node - [link + 4]` when it is not, the `+0` pointer stored at that address, then `+0` and `+4` read again with the second read copied into the link's `+4`, and the node ends 0, 0; `0x412650` (`SMemFree`) then runs with four stack words (the node, `".?AUTALLOCREC@@"` 0x711480, -2, 0), the tag `slist_new_node_3` (`FUN_0045bdd0`) allocates its node with. On the zero-argument arm `ECX` is read instead (`ECX + 4`, then `[ECX + 4]`), so the value word is `[ecx + 8]` there. XrefsTo: 0 (2026-12-05). Run by `tools/emu/slink_delete_free_value.py`: `cd tools/emu && .venv/bin/python slink_delete_free_value.py --mutation-check`. | no counterpart |

`FUN_0045bd40` (0x45bd40..0x45bd7b, 60 bytes, read 2026-12-05) is run by
`tools/emu/slist_destroy_copy.py`, which hooks `0x45bd00` with a handler that
records the `ECX` it is entered with and answers a fresh word, and compares the
512-byte arena against the model. The targets include the link's own two words
and the previous link, which is where the order of the stores shows, and two
extra pages at 0 and over `0x7fffffff` are mapped so the two negative boundary
values of the sign test can run; `--mutation-check` prints one `caught` line
per defect planted in the model's `MUTATIONS` tuple.
`FUN_0045bdd0` (0x45bdd0..0x45be25, 85 bytes, read 2026-12-05) is run by
`tools/emu/slist_new_node_copy.py`, which hooks `0x413020` (recording the four
words it is called with, answering the block the case names or 0) and
`0x45bbe0` (recording `ECX` and its three stack words), and compares the list
arena and the block arena against the model. The mode against 0, the size
against its `+ 0x130` wrap, the flags against their `| 8` and a failed
allocation are walked from both sides; `--mutation-check` prints one `caught`
line per defect planted in the model's `MUTATIONS` tuple.
`FUN_0045be30` (0x45be30..0x45be80, 81 bytes, read 2026-12-05) is run by
`tools/emu/slink_delete_copy.py`, which hooks `0x412650` with a handler that
records the `ECX` and the four words it is entered with, and compares the
512-byte arena against the model. The targets include the node's own two words
and the previous link, which is where the order of the stores shows, the flags
words keep bit 0 of the low byte against 2 and `0x100`, and two extra pages at 0
and over `0x7fffffff` are mapped so the two negative boundary values can run;
`--mutation-check` prints one `caught` line per defect planted in the model's
`MUTATIONS` tuple.
`FUN_0041eb60` was read on 2026-12-04 from the local disassembly
(0x41eb60..0x41eba1) and is run by its own oracle
`tools/emu/slist_unlink_copy.py`, which drives layouts the well-formed lists of
`storm_list.py` do not reach: the argument against 0 for the `ECX + 4` default,
a previous link against 0, and a `+4` of 0, 1 and `0x7fffffff` against
`0x80000000` and `0xffffffff` on the `JGE` sign test, with the previous
link's `+4` chosen so the adjusted write lands on a chosen dword of the arena —
including the previous link, the link itself and one word past it, which is
where the order of the four stores shows. Two extra pages at 0 and over
`0x7fffffff` are mapped so the two negative boundary values can run; the whole
512-byte arena image is compared, so the dwords the function leaves alone are
checked as well. `--mutation-check` catches 19 planted defects.

`FUN_00426c10` (0x426c10..0x426c51, 66 bytes, read 2026-12-05) is the twin of
`FUN_0041eb60` on this machine: `slist_unlink_copy.py` keeps one `FUNCS` row per
copy and runs both on the same cases and the same mutants, so the reading above is
the one it is run with.

`FUN_0041ed90` was read on 2026-12-04 from the local disassembly
(0x41ed90..0x41ee2e) and is run by `tools/emu/slist_link_copies.py`, whose
`FUNCS` table takes one row per copy:

    cd tools/emu && .venv/bin/python slist_link_copies.py --exe "$D2_GAME_EXE" --mutation-check

It calls nothing, so nothing is hooked, and it drives layouts that the
well-formed lists of `storm_list.py` do not reach: the node and the anchor
against 0 for the `ECX + 4` default (which makes the node and the anchor the
same link), a previous link against 0, a `+4` of 0, 1 and `0x7fffffff` against
`0x80000000` and `0xffffffff` on each sign test, the complement of the target on
the complement arm, and a mode of 0, 1 and 2 against the `SUB 1` test.  The word
the mode-1 arm adds is the list's own link offset at `ECX + 0`, so a case aims it
at the target from either side of that test, and the link the anchor's `+0` names
carries the word that recomputed offset subtracts from.  Two extra pages, one at
0 and one covering `0x7fffffff`, are mapped so the complemented values can run.
The whole 0x600-byte arena and both pages are compared, so the dwords the
function leaves alone are checked as well, and the ESP the four frame pops and
the `RET 0xc` leave behind is required with `EIP`.  `--mutation-check` catches 35
planted defects.

`FUN_0041ee40` was read on 2026-12-04 from the local disassembly
(0x41ee40..0x41ee7c) and is run by `tools/emu/slist_clear_copies.py`:

    cd tools/emu && .venv/bin/python slist_clear_copies.py --exe "$D2_GAME_EXE" --mutation-check

It calls nothing, so nothing is hooked, and it drains chains of 0 to 3 nodes on
the terminator link, with the chain's last `+4` as the well-formed terminator
complement, as the last node's own `+4`, or as 0, 1, `0x7fffffff`, `0x80000000`
or `0xffffffff` -- each of which is the word the drain ends on -- and with the
first node replaced by a word of its own that the drain runs on out of a mapped
page. A case whose first node has a `+0` of 0 takes the `JZ` back to the loop top
with the word at `ECX + 8` unchanged, so it would not return; those cases are
left out and the model drops a case it cannot drain. `--mutation-check` catches
21 planted defects.

`FUN_0041f350` was read on 2026-12-05 from the local disassembly
(0x41f350..0x41f45b, 270 bytes, 104 instructions) and is run by its own oracle
`tools/emu/slist_count_splice.py`:

    cd tools/emu && .venv/bin/python slist_count_splice.py --exe "$D2_GAME_EXE" --mutation-check

XrefsTo: 5 call sites in 3 functions, `FUN_0041f510`, `FUN_0041f740` (twice) and
`FUN_0041f850` (twice), 2026-12-05. It calls nothing, so nothing is hooked, and
it drives four records of 0x20 bytes in a 0x3600-byte arena with the object at
`+0x400` (the counter at `+4`, the head at `+0x3060`); a page at 0 is mapped for
the reads at `[0 + 0x14]` and for the writes a `+0` of 0 asks for. The records
start as a chain whose last `+4` is the complement of the head, and a case
replaces single fields: a `+4` of 0, `0x80000000`, `0xffffffff` or a complement
against a record on the walk's sign test, a count of 0, 1, `0x7fffffff`,
`0x80000000`, `0xffffffff`, the sentinel or a random word on the unsigned
compare and on the increment, a previous link of 0 or of another record, and
`+0x10` and `+0x14` words that name a record, 0 or a word of their own, so the
two back-pointer compares take each arm and the walk runs over two records. The
word a computed address is aimed at comes from the fields of the case itself: a
`+4` that is the complement of the head writes into the object's head slot and a
coherent chain writes into the neighbouring record. The whole arena and the page
at 0 are compared, so the dwords the function leaves alone are checked as well,
and the ESP the frame pops and the `RET 0x4` leave behind is required with
`EIP`. A case the model cannot settle is left out: one whose `+4` chain or whose
`+0x10` chain does not end, and one that would read or write outside the mapped
blocks. `--mutation-check` plants defects, one per test, per store and per
observable (the returned EAX, the ESP, the three saved registers and the
caller's words above the frame). The unlink's own `MOV [EDX],0x0` and
`MOV [EDX+0x4],0x0` are not among them: the splice writes both words of that
record again before either is read, so no case can show that store.
