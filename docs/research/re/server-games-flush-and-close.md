# FUN_0052fd90 — `server_games_flush_and_close`

The periodic sweep of the server's game table: on a 40 ms rhythm (or whenever a
caller pushes a nonzero word) it walks the 1024-slot handle table at
0x882d38..0x883d38, flushes each live game's client list and applies the
record policy whose close half docs/research/re/net-join.md:970 describes as
"A game with nobody in it closes after 300000 ms". docs/design/net-host.md:161
dates this entry as the client-queue flush on that rhythm; net-join.md:174-176
traces the frame flush `FUN_0052e320` ("one compressed frame per node", list at
record +0x88 with next +0x4a8, as net-join.md:580 describes for its analogous
walk) and puts that entry's period at 40 ms or more (FUN_0052fd90). The close
call `FUN_0052e770` carries the note "the empty-game close" for this site at
0x52fe7c (net-join.md:590), and net-join.md:593 documents the same table walk
over `server_close_all_games` (names.tsv row 0052e9c0) with values 0 and −1 as
the empty slots this sweep skips too. The unlock helper is already named:
`FUN_0052da90` = `server_record_unlock` (names.tsv), whose net-join.md:439 row
lists FUN_0052fd90 among its callers, as does the find helper
`FUN_0052e860` (`server_game_find_locked`, names.tsv). `XrefsTo 0x52fd90` on
2026-12-19 lists three call sites: two in FUN_0044cf20 (0x44cf77, 0x44d056) and
one in FUN_0044efa0 (0x44f162); neither caller has a names.tsv row yet. Both
callers also invoke `server_close_all_games` (net-join.md:593 places those calls
at 0x44d04d and 0x44f2f9), so each of the three sites sits within or beside a
pass over the open games — this sweep is its paced companion, run from
the per-frame loop FUN_0044efa0 (net-join.md) far more often than the close.

## The disassembly (0x52fd90..0x52fed8)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x52fd96..0x52fda8 | `PUSH EBP`/`MOV EBP,ESP`/`SUB ESP,0x18`; `[EBP-0x4]←0`; `LEA EAX,[EBP-0x18]`/`PUSH EAX`/`CALL [0x6cc25c]` (QueryPerformanceCounter); `CALL [0x6cc260]` (GetTickCount) | the frame and its two-block scratch area; the counter pair lands at `[EBP-0x18]`/`[EBP-0x14]` and the tick in EAX→EDI, saved to `[EBP-0x8]`. Both imports run whatever the gate decides below |
| 0x52fdae..0x52fdca | `CMP [EBP+0x8],0`/`JNZ`; `CMP [EBP+0xc],0`/`JNZ`; else `ECX=EDI`/`SUB ECX,[0x883d5c]`/`CMP ECX,0x28`/`JNC 0x52fdd5`; the no-pass path: `XOR EAX,EAX`/`POP EDI`/epilogue/`RET 0x8` | the gate: either stack word nonzero opens the body with no tick store; a both-zero call opens only on at least 40 ticks since the global, and answers zero under it |
| 0x52fdd5..0x52fde9 | `[0x883d5c]←EDI`; `MOV EAX,0x882d38`/`[EBP+0x8]←EAX`; `PUSH EBX`/`PUSH ESI`; slot value `EBX=[EAX]`; `TEST/JZ` and `CMP EBX,-0x1`/`JZ 0x52fe94` | the throttled pass stores its tick; the cursor starts at the table base, and the empty slots (0, −1) skip to the next slot |
| 0x52fdf8..0x52fe18 | `ECX=EBX`/`CALL 0x52e860` (find by key)/`ESI←EAX`; miss `JZ` onward; `EAX=[ESI+0x88]` (list head); `[EBP-0x4]←1` | a found record sets the flag word before its list is looked at — a record with an empty list still counts as found below |
| 0x52fe1a..0x52fe34 | per node: `EDI=[EAX+0x4a8]` (next, preloaded); `PUSH 1`/`PUSH ESI`/`CALL 0x52e320` with the node in EAX; loop while next≠0; then `EDI←[EBP-0x8]` | one flush call per list node, record pushed as its first word and 1 as its second; EDI returns to the tick afterwards (and already holds it when the head was zero) |
| 0x52fe37..0x52fe4f | `CMP [ESI+0x8c],0`/`JNZ 0x52fe83`; else `CMP [ESI+0x1dc0],0`/`JZ` → `[ESI+0x1dc0]←EDI` | the policy head: a set +0x8c word takes the clear-and-unlock branch at 0x52fe83; otherwise a zero stamp receives the current tick |
| 0x52fe4f..0x52fe71 | `EDX=EDI`/`SUB EDX,[ESI+0x1dc0]`/`CMP EDX,0x493e0`/`JA 0x52fe73`; `EAX=[ESI+0xa8]`/`CMP EAX,0x5dc`/`JLE 0x52fe8d`; `CMP EAX,0x1d4c`/`JGE 0x52fe8d` | elapsed over 300000 ticks (unsigned) closes; so does a level word strictly inside (0x5dc, 0x1d4c); an out-of-range level with a fresh stamp falls to the unlock-only branch |
| 0x52fe73..0x52fe94 | `ECX=ESI`/`CALL 0x52da90` (unlock); `ECX=EBX`/`CALL 0x52e770` (close)/`JMP 0x52fe94`; at 0x52fe83: `[ESI+0x1dc0]←0` falling into `ECX=ESI`/`CALL 0x52da90` | the close passes the slot's own key value in ECX (EBX still holds it — `LEA EBX,[EBX]` at 0x52fe1a is a copy); the flag branch clears the stamp and unlocks without closing |
| 0x52fe94..0x52fea2 | `[EAX]=cursor+4`; `CMP EAX,0x883d38`/`JL 0x52fde5`, cursor stored back | the walk covers the table's 1024 slots in address order and stops past its end word |
| 0x52fea8..0x52fed8 | `POP ESI`/`POP EBX`; flag test: zero → `[EBP-0x14]←0`/`POP EDI`/`RET 0x8`; set → second counter pair into `[EBP-0x10]`, `EAX=lo2−lo1`, high word stored to `[EBP-0x14]`, `POP EDI`/`RET 0x8` | the answer: zero unless a record was found, then the low word of the interval between the two counter pairs — both imports' return values feed nothing, so this is memory-to-memory arithmetic only |

Three facts pin the model. First, the gate reads its two stack words before
anything is stored and the throttled path's tick store at 0x52fdd5 belongs to
that path alone: a forced call leaves `[0x883d5c]` holding whatever it held,
while both imports still ran — a model that moves either import after the gate
or stores on the wrong side fails the log and the tick-word probe at once.
Second, the flag word at `[EBP-0x4]` is set by the `MOV` at 0x52fe11 before the
list head is tested, so a found record with an empty +0x88 list still takes the
second counter pair and the nonzero answer; the exit choice therefore rides on
find hits, and the chain walk's preload of next makes each flush call carry one
node while EDI ends at the tick whichever way the walk went. Third, the callee
stack accounting was measured for this page: the frame flush pops two words
(`RET 0x8`, seen at both its exits), unlock, close and find return plain, so
the hooks pin those exact counts — with any other count the policy's stack
reads come from the wrong slots — and `PUSH EBX`/`POP EBX` plus `PUSH ESI`/
`POP ESI` bracket both outcomes, leaving final EBX and ESI equal to what
arrived while EDI is saved and POPped back on each path.

## The oracle

`tools/emu/server_games_flush_and_close.py` replays the function under Unicorn
with the two imports as slot replacements — QueryPerformanceCounter answers
`(1, 1)`, stdcall popping its pushed pointer, after writing a scripted counter
pair into that buffer, and GetTickCount answers `(tick, 0)` — plus the frame
flush hooked at two words (logging the record, the flag word and the node from
EAX) and unlock, close and find hooked plain, logging ECX and answering a
scripted record or zero for find. Planting zeroes the table, writes the fixed
and random handles into their slots (a `-1` slot among them), allocates each
record block with its +0x8c flag word, +0xa8 level word, +0x1dc0 stamp and a
+0x88 list of linked node blocks, then seeds the tick word.

Twelve fixed cases cover the gate from both sides (a both-zero call under 40
ticks, one at exactly 40), the forced passes that leave the tick word alone, a
three-node chain, the stale boundary at exactly 300000 ticks with the high level
boundary, an elapsed difference that reads negative when signed, fresh stamps
against both level boundaries, the last table slot beside a miss and a `-1`
slot, and high-bit tick arithmetic; random draws extend to the default count of
60. Each case compares the call log (the COUNTER/TICK pair around each run,
then FIND, FLUSH, UNLOCK and CLOSE entries with their arguments), state probes
over the tick word and each stamp the policy stored, the registers (EAX the
answer, EBX a canary, ESI and EDI the incoming sentinels), plus final ESP
against BASE. Fourteen planted model defects are each caught by that run at the
default count and at `--count 1` (2026-12-19): the gate skipped or off by one
tick, the tick store on the forced path, the stale threshold or comparison
changed, the fresh store dropped, the flag branch reading the stamp word, the
level boundaries made strict, the chain walk cut short, the last slot missed,
the −1 slot no longer skipped, the found record answering zero and the answer
reading the high words or the close entry preceding its unlock.