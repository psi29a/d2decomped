# DATATBLS: the table loaders and getters — game.exe 1.14d

The loaders, unloaders and small getters in `.\DATATBLS\*.cpp`
(`game-srcfiles.tsv`) that no other page covers. Every loader builds a
column list on the stack and calls CompileTxt (`FUN_006122f0`, see
[table-loaders.md](table-loaders.md)) with the table's name and record
size; the table's slot is in the data-tables block at `0x96bc30`
(`PTR_DAT_00744304`), given here as `+offset`. "Frees" is
`FUN_006125c0` (DataTbls.cpp line 0x924 with the .bin flag `0x744308`,
else 0x926) plus `FUN_006bd0b0` for a name link ([excel.md](excel.md)).
Strings named in a table go through `FUN_00524d30` (a .tbl key to its
string index: patch + 10000, expansion + 20000, else base;
[tbl-strings.md](tbl-strings.md)). d2d reads the `.txt` files itself
(`components/txt/`), so none of this changes d2d. Re-check with
`tools/ghidra/fn.py <address>`. "No caller" rows were byte-scanned and
are in [stubs.md](stubs.md).

## The table slots

From the CompileTxt calls (`grep "= FUN_006122f0(" game_all.c`):

| Slot | Table | Slot | Table |
|---|---|---|---|
| `+0x0` | playerclass | `+0xb98` | skills (rows) |
| `+0x8` | bodylocs | `+0xbbc` | overlay |
| `+0x10` | storepage | `+0xbc4` | charstats |
| `+0x18` | elemtypes | `+0xbcc` | itemstatcost |
| `+0x20` | hitclass | `+0xbe0` | monequip |
| `+0x28` | monmode (codes) | `+0xbe8` | pettype |
| `+0x30` | plrmode (codes) | `+0xbf8` | itemtypes |
| `+0x38` | skillcalc | `+0xc0c` | sets |
| `+0x58` | misscalc | `+0xc18` | setitems |
| `+0x6c` | skills (codes) | `+0xc24` | uniqueitems |
| `+0x74` | events | `+0xc30` | monprop |
| `+0x7c` | compcode | `+0xc3c` | montype |
| `+0x88` | monai | `+0xc50` | monumod |
| `+0xa4` | properties | `+0xc58` | levels |
| `+0xb4` | hiredesc | `+0xc60` | leveldefs |
| `+0xbc` | states | `+0xc64` | lvlprest |
| `+0x194` | sounds | `+0xc78` | experience |
| `+0x1a0` | hireling | `+0xc7c` | difficultylevels |
| `+0x9a8` | npc | `+0xdc0` | lvltypes |
| `+0x9b0` | colors | `+0xdd0` | lvlwarp |
| `+0xa78` | monstats | `+0xdd8` | lvlmaze |
| `+0xa84` | monsounds | `+0xe64` | gems |
| `+0xa90` | monstats2 | `+0xe6c` | runes |
| `+0xa9c` | monplace | `+0x101c` | itemratio |
| `+0xad4` | superuniques | `+0x1024` | qualityitems |
| `+0xb64` | missiles | `+0x102c` | lowqualityitems |
| `+0xb70` | monlvl | `+0x1034` | books |
| `+0xb78` | monseq | `+0x1838` / `+0x1840` / `+0x1848` | shrines, objects, objgroup |
| `+0xb8c` | skilldesc | `+0x1854` | monitempercent |
| `+0x1858..+0x1864` | uniquetitle, uniqueprefix, uniquesuffix, uniqueappellation | `+0x188c` | monmode (rows) |
| `+0x18b8` / `+0x18bc` | armtype, composit | `+0x18c4` / `+0x18c8` | inventory, belts |
| `+0x19d0` / `+0x19d8` | chartemplate, arena | `+0x19f8` | cubemain |

## Cited DATATBLS oracles

`tools/emu/datatbls_cited_suite.py` runs the 15 focused populated-path
oracles, the 11 `datatbls_probe.py` modes, and the ItemTbls helper oracle
on a local stock 1.14d executable. It does not open MPQs or host files.

`tools/emu/datatbls_probe.py` checks the zero-row path in 19 cited functions:
`FUN_00612600`, `00612750`, `00613260`, `0061de00`, `0061ebb0`, `0061f500`,
`00633730`, `00633f40`, `006342b0`, `00636b70`, `00637a00`,
`00638630`, `00638ae0`, `00638d80`, `006552e0`, `00656930`,
`00658520`, `00658720`, `00659c60`. For 18 loaders it runs game.exe 1.14d
with CompileTxt hooked to return zero rows and compares table names, record
sizes, the complete field schemas (names, types, sizes, offsets and linker
addresses) against SHA-256 digests recorded from game.exe, link creation
lines and the return or fatal outcome. For `FUN_00612600`, the row count is
passed as zero and no CompileTxt call occurs. These checks cover the named
paths; other populated-row algorithms remain cited until checked separately.

The same oracle also checks the no-write readback of `FUN_00613e90` (the
reader is hooked, with a scripted pointer and byte count), the
`DATA\\GLOBAL\\EXCEL\\demo.bin` open call of `FUN_00639420` (the open
helper returns failure without touching the filesystem), and the nested
free-call order of `FUN_0065a190` with all table globals zero.

Its `--writeback` case checks `FUN_00613e90` with the compile flag and an
existing table: `fopen("DATA\\GLOBAL\\EXCEL\\demo.bin", "wb")`, one
`fwrite` of 0x20 bytes, `fclose`, the pool free at DataTbls.cpp line 0x275,
and the binary readback at line 0x27a. The file calls are hooked, so no file
is created; the readback supplies a scripted pointer and size.
`--writeback-fail` gives `fopen` a null result: it skips `fwrite` and
`fclose`, still frees the source table, and still calls binary readback.
`--readback-present` keeps the compile flag clear with a nonnull source;
`--readback-null` sets the flag but leaves the source null. Both skip the
file calls and go directly to binary readback, establishing the two-part
write gate.

`--populated-check` adds a one-row case for 18 of the loaders.
It checks their compile calls, link lines and return or fatal value; derived
row fields and side arrays are generally not asserted by that case. The gems
case sets the row's item index to 1 and checks that Items row 0 gets -1 at
`+0xf0`, row 1 gets gem index 0, and the gem string id at `+0x2c` is written.
The gamble case checks fatal line 0x7e0 for an unknown item code.

The itemtypes case hooks the link insertion, then checks one matrix dword
(`0x96c834`) with bit 0 set and a stride of one dword (`0x96c830`).
The montype case checks the same one-dword stride (`0x96c878`) but its bit 0
stays clear: its is-a helper returns 0 for target type 0, unlike ItemTypes.
`--matrix` checks two zero-filled type rows: ItemTypes' two matrix dwords are
`1, 3` (type 0 matches both, type 1 matches itself); MonType's are `0, 2`
(type 0 matches neither, type 1 matches itself). The ItemTypes link insertion
is hooked; the matrix builders and is-a walks run in game.exe.
The monseq case checks a one-entry index: its first pointer is the row, and
both per-sequence counts are 1.

`--strings` checks `FUN_00612600` over two rows with stride 0x40 and field
offset 0x10: it clears eight bytes in each field, resolves one string per
row, then calls the copier with the resolved pointer and size 8.
`--strings-missing` makes the resolver return null; the same loop passes
UTF-16 `<>` as the fallback source to the copier for each row. The resolver
and final copier are hooked, while the fallback construction runs in
game.exe.
`datatbls_charstats.py` runs the `FUN_00613260` caller with zero, one and
three synthetic 0xc4-byte rows. Each row resolves a key at `+0x20`, clears
the 0x10-byte destination at `+0`, then copies the resolved UTF-16 text or
the same `<>` fallback to `+0`. This distinguishes the source offset from
the destination offset; the direct `FUN_00612600` oracle supplies both
offsets separately. CompileTxt, resolution and final copying are hooked.

`datatbls_leveldefs.py` runs `FUN_0061de00` through its real call to
`FUN_0061dd00` with synthetic LevelDefs rows. A nonzero Portal dword at
`+0x8c` contributes that row number to the `0x96c9f4` array in row order;
`0x96c9f8` holds the count. The array allocation at LvlTbls.cpp line
0x16c is exactly four bytes per flagged row. When no row is flagged the
prior array pointer remains untouched. CompileTxt is hooked.

`--superuniques` gives `FUN_006552e0` one row for each hcIdx 0..65 plus a
later duplicate of hcIdx 0. The 66-word index at `0x96c710` keeps the first
row for each id and the loader records all 67 rows.

`--monseq` gives `FUN_00659c60` three rows with sequence ids 0, 0, 1. Its
index has two entries: the first row pointer with both counters 2, then the
third row pointer with both counters 1.

The follow-up oracles use synthetic populated tables and run the original
post-CompileTxt code. `datatbls_code_tables.py` checks `FUN_00612750` with
the compile flag clear and set: compcode is unconditional, while the flag
enables fifteen more code tables (playerclass through events) in source order.
The oracle checks all sixteen table and link destinations, the two persistent
word counts, complete field-schema digests, and the source lines passed to
link creation for zero, one and three scripted rows. `datatbls_probe.py`
also checks fifteen direct loader
table pointers, row counts and link destinations on its zero-row and one-row
paths.

`datatbls_lvlsub.py` runs `FUN_0061f500` on LvlSub Type sequences. Its
index has `max(Type) + 1` dwords when the maximum is positive, starts at
zero, and a transition to a different Type stores that row number in that
Type's slot. A later transition to the same Type overwrites its prior slot.
Either loader cache flag allocates one pointer per row; the stock expansion
predicate calls the DS1 cache acquisition for every row in expansion mode,
or only rows with Expansion zero in classic mode. A cached DS1 whose `+0x4c`
word is zero is fatal at LvlTbls.cpp line 0x3c8. The cache oracle hooks
file-name normalization, allocation and DS1 acquisition, and checks the
loader's flags, gate and fatal response.

`datatbls_lvlprest.py` checks `FUN_0061ebb0` over three 0x1b0-byte rows,
with six filename slots at `+0x44 + 0x3c*n` each. In classic mode it walks
only rows whose Expansion dword at `+0x20` is zero; in expansion mode it
walks every row. It calls `FUN_0061e4a0` on all six filenames of each
eligible row, changing `/` to `\\` in multi-character names. With the
loader's cache flag set it allocates 0x18 bytes per row, then acquires a DS1
only for names longer than one character into that row's matching cache
slot. Storm allocation and DS1 acquisition are hooked; name normalization
runs in game.exe.

`datatbls_affixes.py` checks the post-CompileTxt arrays of `FUN_00633730`
and `FUN_00633f40` with distinct source tables: magic suffix, prefix and
automagic (0x90-byte records), and rare suffix and prefix (0x48-byte
records). The source tables are copied in that order into one array; the
segment pointers are byte offsets from its base, each merged record receives
its looked-up string ID at `+0x20` or `+0xc`, and the temporary source
tables are released in compile order. It checks zero and varying row counts.

`datatbls_uniqueitems.py` checks `FUN_006342b0`: each 0x14c-byte row receives
its zero-based word number at `+0`, is offered to the name link at `+2`, and
gets a string ID at `+0x22`; zero from the string lookup becomes 0x1507.
Counts 0x7fff and 0x8000 are fatal at ItemTbls.cpp line 0x37c, before a row
is read. The link insertion and string lookup are hooked.

`datatbls_gems.py` checks `FUN_00636b70` with four synthetic gem sets. It
views the same dword at `+0x28` as three letter bytes for the string lookup
and as a signed Items row index. ASCII space bytes become zero in the
temporary lookup key. The Items `+0xf0` reverse index is updated in row
order: for each gem row n, Items row n first becomes -1, then a nonnegative
index read from the gem row receives n. A later reset can overwrite an
earlier gem mapping. The string lookup is hooked.

`datatbls_superuniques.py` checks `FUN_006552e0` at 65, 66, 512, 513
and 600 rows, plus zero. The loader clamps a count above 511 to 512,
initializes all 66 short hcIdx slots to -1, records the first row for each
id 0..65, and rejects a missing slot at MonsterTbls.cpp line 0x782.
IDs 66 and above do not enter the index. CompileTxt is hooked.

`datatbls_monseq.py` checks `FUN_00659c60` on empty, duplicate, gapped and
out-of-order sequence rows. It allocates `(last row's sequence + 1) * 0xc`
bytes; each populated index entry points at that sequence's first row and
both counters equal the number of rows carrying the ID. Absent IDs leave a
zero entry. The fixture keeps all IDs at most the last row's ID because
the loader does not size the array from the maximum over all rows.

`datatbls_gamble.py` checks `FUN_00638ae0` on distinct item codes and levels.
The Items row's byte `+0xfd` becomes the gamble row level at `+4`, the looked
up Items index becomes its dword `+8`, and the original qsort reorders the
0xc-byte source rows in place by level. The sorted Items indices are copied
to `0x96cab4`; for each level 1..99, `0x96cabc` holds the first sorted row
whose level is greater, or the row count when none is greater. Its source
table is then freed. The oracle also freezes one equal-level qsort result:
levels `(5, 5, 1, 5, 1, 99)` sort their row indices to `(2, 4, 3, 1, 0, 5)`.
Equal levels do not keep input order in this case. CompileTxt and item-code
lookup are hooked. `tests/test_datatbls_gamble.cpp` applies that frozen
six-row order to d2d's `rules::gamble_by_level`.

`datatbls_itemstatcost.py` checks `FUN_00637a00` with populated rows. Row 0's
`+0x140` dword selects 1..8 stat bits; values outside that range become 6,
and `0x96c8a0` becomes the corresponding low-bit mask. Each row's 0x40-word
operation-link list at `+0x5e` starts at -1. Operations 1..13 can add the
source row number to an in-range target row's first free link; operations 4
and 5 also set the source marker at `+0x53`. Operation zero and values over
13 become zero. A nonzero byte at `+0x36` selects the row for the signed
`+0x34` priority sort; the sorted row-number array is at `0x96c808`.
Counts 512 and above are fatal at ItemTbls.cpp line 0x6b6. The oracle has
one fixture for the three parameter-stat slots: source row 0 points to
target rows 7, 9 and 11. Each target receives a six-byte back-reference
and its `+0x52` marker; the source gains flag bits `0xe0` at `+4` and bit
`0x01` at `+5`.

`datatbls_type_matrices.py` checks `FUN_00638d80` and `FUN_00658520` on
33 rows, crossing a 32-bit word boundary. Both allocate two dwords per
source row and set its own bit for source ids 1..32. ItemTypes also sets
target bit 0 for every source row; MonType leaves bit 0 clear. An Equiv1
link from row 1 to row 32 sets the second matrix word in both loaders.
The ItemTypes link insertion is hooked, while the is-a walks run in game.exe.

`datatbls_excel_open.py` checks `FUN_00639420` with two names/extensions and
both open results. It formats `DATA\\GLOBAL\\EXCEL\\<name><extension>`,
passes mode 1 to `FUN_00516e46`, and calls `FUN_00516e84` only when the open
returns nonzero. Both file callees are hooked, so no host path is opened.

`datatbls_monster_release.py` checks `FUN_0065a190` with all zero, all
nonzero, isolated guards and mixed pointer states. It records the five nested
free calls and the ordered table/link releases. It conditionally clears
`0x96c814`, `0x96c704`, `0x96c87c`, `0x96c880`, `0x96c6bc` and `0x96c7a4`;
it always clears `0x96c70c`, `0x96c884`, `0x96c6a8` and `0x96c864`.
Other tested source pointers remain set after release. The callees are
hooked; the oracle checks the loader's own pointer guards and writes.

## DataTbls.cpp

| Address | What |
|---|---|
| `FUN_00611d20` | Returns `0x96c8a4` (callers `FUN_0066a8f0`, `FUN_0066a9b0`, `FUN_0066aa80`, AnimTbls.cpp) |
| `FUN_00611d60` | (ECX mask, bit): sets mask bit n for every States row (0x3c bytes) whose flag bit `bit` (at `+0x10`) is set |
| `FUN_00611dc0` | (&list, &count, bit): a word list of the States rows with that flag (line 0x64b) |
| `FUN_00611e60` | (&list, &count, offset): a word list of the States rows whose word at `offset` is positive (line 0x662) |
| `FUN_00611ee0` | A player class's name (CharStats `+0x20`, 0xc4-byte rows), else `player %d`; ESI the size, EDI the buffer |
| `FUN_00611f40` | A monster class's name (MonStats `+6` string, not 0x1506), else `monster %d` |
| `FUN_00611fa0` | An object class's name (Objects.txt row), else `object %d` |
| `FUN_00611fe0` | An item class's name (Items `+0xf4` string, not 0x1506), else `item %d` |
| `FUN_00612030` | `missile %d` |
| `FUN_00612050` | A unit's name by type through the five above; `NULL Unit`, `Invalid Unit`. No caller |
| `FUN_00612120` | The same by (type, class); `Invalid Unit Type`. No caller |
| `FUN_006125a0` | The compile flag `0x96c8b4` = (arg == 0); called at `0x44d9cc` |
| `FUN_006125c0` | Frees one table (line 0x924 / 0x926) |
| `FUN_00612600` | Fills each row's string field from its .tbl key (wide → narrow, `FUN_00524e20`, `FUN_00526700`, `FUN_00526790`). Caller `FUN_00613260` |
| `FUN_00612ea0` | Frees compcode, and with the compile flag playerclass, bodylocs, storepage, elemtypes, hitclass, colors, hiredesc, monmode, plrmode, monai, monplace, skillcalc, misscalc, skills codes and events |
| `FUN_00613d30` | Loads experience (0x20-byte rows: Amazon .. Druid, ExpRatio) |
| `FUN_00613e60` | ExpRatio for a level (row level + 1), row 0's for level 0 and below; 0 past the last |
| `FUN_00613e90` | With the compile flag, writes a table to `DATA\GLOBAL\EXCEL\<name>.bin` and frees it (line 0x275), then reads the .bin back (`FUN_00612280`, 0x27a). Callers `FUN_00613f80`, `FUN_006315d0`, `FUN_00661b20` |
| `FUN_00617c30` | Frees the skills block: three side arrays (lines 0x5b8..0x5d4), skills and skilldesc |
| `FUN_00617d90` | Loads difficultylevels (0x58); anything but 3 rows is fatal (0x61f) |
| `FUN_00618c90` | Frees states and its derived lists (lines 0x6e8..0x6fc, 0xa0 bytes at `0x96bcfc`) |
| `FUN_00618d90` | Loads pettype (0xe0; more than 0xff rows is fatal, 0x72b) |
| `FUN_00619140` | Unloads every table (the list above, then the other files' unloaders) |

## LvlTbls.cpp

| Address | What |
|---|---|
| `FUN_0061c540` | Loads levels (0x220; more than 0x3ff is fatal, 199). Verified by `tools/emu/load_levels.py` |
| `FUN_0061ddf0` | Returns `0x96c9f4` and puts `0x96c9f8` in ECX's slot |
| `FUN_0061de00` | Loads leveldefs (0x9c), then `FUN_0061dd00` |
| `FUN_0061e440` | Frees leveldefs and `0x96c9f4` (line 0x1d9) |
| `FUN_0061e4a0` | A lvltypes file name: `/` to `\`, then `<prefix>\<name>` in place |
| `FUN_0061e520` | Loads lvltypes (0x788: 32 file names of 0x3c, `+0x780` act, `+0x784` expansion), fixing each name |
| `FUN_0061ea90` | Frees lvltypes |
| `FUN_0061eaa0` | A lvltypes row (fatal 0x251 unloaded) |
| `FUN_0061eae0` | Is a lvltypes row's act (`+0x780`) arg |
| `FUN_0061eb40` | Copies a lvltypes row's file n (n < 32) |
| `FUN_0061f030` | Frees lvlprest and its cached DS1s (`0x96ca20`, 6 a row) |
| `FUN_0061f0b0` | A lvlprest row (0x1b0), 0 out of range |
| `FUN_0061f130` | Loads lvlwarp (0x30) |
| `FUN_0061f300` | Frees lvlwarp |
| `FUN_0061f380` | Loads lvlmaze (0x1c: Level, Rooms, Rooms(N), Rooms(H), SizeX, SizeY, Merge) |
| `FUN_0061f480` | Frees lvlmaze |
| `FUN_0061f9c0` | Frees lvlsub (0x15c rows at `0x96ca10`), its DS1s and its index (line 1000) |
| `FUN_0061fa90` | A lvlsub row by type through the index `0x96ca18` (fatal 0x3f1..0x3f3) |
| `FUN_0061fae0` | Builds a 0x1000-byte DT1 set per lvltypes row (`FUN_00604a40` per file up to the first one named `0`, expansion files only in the expansion, `FUN_00408f20`; lines 0x410, 0x413) |
| `FUN_0061fbf0` | Frees it (0x43a) |
| `FUN_006200d0` | Frees `0x96ca28` (line 0x551) |

## ItemTbls.cpp

| Address | What |
|---|---|
| `FUN_00633540` | Frees the items link first, then non-null rows `0x96ca5c` and index `0x96ca78` (lines 0x1c8, 0x1cb); clears the rows pointer but leaves the index pointer in place. Verified by `tools/emu/item_tbls.py` |
| `FUN_00633590` | The items count's address (`0x96ca58`) |
| `FUN_006335a0` | The items index word n (fatal 0x1e2); -1 out of range |
| `FUN_006336a0` | Column callback: a leading minus or decimal digit uses signed `_atol` (so `25tail` gives 25 and `-18x` gives -18); an empty value writes zero, and a null destination writes nothing. A leading `+` or space enters name lookup, not the numeric branch. Other names search skills, montype, then states links in that order, continuing after negative results and accepting the first nonnegative one. `tools/emu/item_tbls.py` checks numeric, empty and staged link-fallback cases |
| `FUN_00633730` | Loads magicsuffix, magicprefix and automagic (0x90 each) into one array (line 0x297), names to .tbl at `+0x20` |
| `FUN_00633ea0` | Frees the magic affix array at `0x96ca80` only when non-null (line 0x2b7), then clears its pointer. Verified by `tools/emu/item_tbls.py` |
| `FUN_00633f40` | Loads raresuffix and rareprefix (0x48) into one array (0x2f4), names at `+0xc` |
| `FUN_00634220` | Frees it (0x30b) |
| `FUN_00634250` | The rare affix count's address |
| `FUN_00634260` | Rare affix row n is 1-based: n from 1 through count returns table + `0x48 * (n - 1)`; a missing table is fatal at line 0x31f. Verified by `tools/emu/item_tbls.py` |
| `FUN_006342b0` | Loads uniqueitems (0x14c; more than 0x7ffe is fatal, 0x37c): the row number at `+0`, the name link, the name's string at `+0x22` (0x1507 when missing) |
| `FUN_00634d90` | Frees uniqueitems |
| `FUN_00634dc0` | Loads sets (0x128) and setitems (0x1b8) and links them. Verified by `tools/emu/load_sets.py` |
| `FUN_00636730` | Frees sets and setitems |
| `FUN_00636770` | Loads qualityitems (0x70), the two effect strings at `+0x6c` / `+0x6e` |
| `FUN_00636b00` / `FUN_00636b10` / `FUN_00636b20` | Free / count address / row (fatal 0x4f2, 0x4f3) |
| `FUN_00636b70` | Loads gems (0xc0): the letter's string at `+0x2c`; each gem's item (`+0x28`) gets its gem row in Items `+0xf0` (-1 for the rest) |
| `FUN_006372a0` | Frees gems |
| `FUN_006372c0` | Gem row n: for n below count except -1, returns table + `0xc0 * n`; this includes other negative indices. A missing table is fatal at line 0x563. Verified by `tools/emu/item_tbls.py` |
| `FUN_00637320` | Loads books (0x20) |
| `FUN_00637490` / `FUN_006374a0` | Free / count address |
| `FUN_00637500` | Loads lowqualityitems (0x22), the name's string at `+0x20` |
| `FUN_006375a0` / `FUN_006375b0` / `FUN_006375c0` | Free / count address / row (fatal 0x5d0, 0x5d1) |
| `FUN_00637620` | Loads itemratio (0x44) |
| `FUN_006378f0` | Frees it |
| `FUN_006379d0` | qsort compare on the word at `+2` (descpriority) |
| `FUN_00637a00` | Loads itemstatcost (0x144; more than 0x1ff is fatal, 0x6b6; `+0x140` of row 0 the bits per stat, 1..8): the op chains (op 1..13 base stats link their derived stats, flags at `+0x51..+0x55`), then the stats with a descpriority sorted into `0x96c808` (line 0x748) |
| `FUN_006385d0` | Frees non-null itemstatcost rows, link, then sorted index (line 0x763); clears rows, link, count and sorted count, but leaves the sorted pointer. Verified by `tools/emu/item_tbls.py` |
| `FUN_00638630` | Loads properties (0x2e) |
| `FUN_00638aa0` | Passes properties rows `0x96bcd4` to `FUN_006125c0`, then link `0x96bcd8` to `FUN_006bd0b0`, including null values; leaves both globals in place. Verified by `tools/emu/item_tbls.py` |
| `FUN_00638ae0` | Loads gamble (0xc): each code's Items row and level (Items `+0xfd`, fatal 0x7e0), sorted by level into `0x96cab4` (0x7db), and the first row past each level 1..99 at `0x96cabc` |
| `FUN_00638c80` | Frees it (0x80d) |
| `FUN_00638cd0` | Is ItemTypes row a one of b (its Equiv1 / Equiv2 walked; returns 0 when more than 0x7c entries remain after a pop) |
| `FUN_00638d80` | Loads itemtypes (0xe4) and builds the is-a bit matrix `0x96c834` (rows of `0x96c830` dwords, line 0x893) that `FUN_00629b50` reads |
| `FUN_006393e0` | Unconditionally frees the ItemTypes matrix (line 0x8a7), then table rows and link; leaves their globals unchanged. Verified by `tools/emu/item_tbls.py` |
| `FUN_00639420` | Does `DATA\GLOBAL\EXCEL\<name><ext>` open (`FUN_00516e46`). Caller `FUN_006394a0` |
| `FUN_006394a0` | Loads runes (0x120), Name's string id at `+0x82`. Verified by `tools/emu/load_runes.py` |
| `FUN_00639c90` / `FUN_00639cb0` | Free runes / its count address |
| `FUN_00639cc0` | Writes runes row n (0x120 bytes), growing the array (line 0x95b) only when n is at least the current count. For the first row, bin mode allocates 0x124 bytes, writes count 1 before the row and passes `0xfffffffc` as the old pointer to realloc when the table pointer is null. For later n it preserves old rows, zeroes rows skipped since the old count, copies row n and sets count to n + 1. An in-range n replaces only that row without growth or count change. Verified by `tools/emu/item_tbls.py` (the realloc copy uses the hook's model) |

## MonsterTbls.cpp

| Address | What |
|---|---|
| `FUN_00653d60` | Sets MonStats row's word `+0x32` (fatal 0x2ef). No caller |
| `FUN_00653db0` | Loads unique name table n (0..3: title, prefix, suffix, appellation; 2-byte rows, `Name`). No caller: the shipped loader makes the four calls itself |
| `FUN_00653e20` | Frees all four |
| `FUN_00653ed0` / `FUN_00653f10` / `FUN_00653f50` | A random unique prefix / suffix / appellation string from the seed (`d2d_seed_rand_below`), else the empty string `0x96d4b4` |
| `FUN_00653f90` | Adds a treasure class named arg (0x2c bytes, grown 16 at a time, line 0x3a2) |
| `FUN_00654010` | Grows a treasure class's item list (0x1c each, `+0x28`; line 0x3ba) |
| `FUN_00654080` | Appends an item with the class's running totals (`+8`, `+0xc`) |
| `FUN_006540c0` | Changes an item's chance and moves the totals after it |
| `FUN_00654410` | Splits off the next number at character AL (`FUN_00687740`), `_atol` |
| `FUN_00654440` | Adds a TreasureClassEx cell and its Prob to a class (drops.md). Verified by `tools/emu/load_treasure.py` |
| `FUN_006547d0` | Loads treasureclassex into the classes `FUN_0065a390` holds, up to the first empty name (drops.md). Verified by `tools/emu/load_treasure.py` |
| `FUN_00654d50` | Frees the treasure classes (lines 0x643, 0x647) |
| `FUN_00654dd0` | A treasure class by name. No caller |
| `FUN_00654e80` | (difficulty, act, chest): the parsed treasure class at `0x96c5f4[15 d + 3 a + c]`, each clamped (d 0..2, a 0..4, c 0..2). Caller `FUN_00585b90` (objects.md "Chest treasure class") |
| `FUN_00654f20` | Loads monitempercent (4: HeartPercent, BodyPartPercent, TreasureClassPercent, ComponentPercent) |
| `FUN_00654fc0` / `FUN_00654fe0` | Free / row (fatal 0x6dc, 0x6dd). The row has no caller, so nothing reads the table (skills.md "Its gear never drops") |
| `FUN_00655030` | Loads monumod (0x20) |
| `FUN_006552e0` | Loads superuniques (0x34): the first row of each hcIdx below 0x42 into `0x96c710`; a hcIdx with none is fatal (0x782) |
| `FUN_006556e0` | Superunique row n (0x34 bytes at `0x96c704`), 0 for n >= count (signed) |
| `FUN_00655710` | The superunique count |
| `FUN_00655720` | Loads hireling (0x118): NameFirst / NameLast strings at `+0x114` / `+0x116` (checked in the expansion: lines 0x816..0x818), the first row per (version 0 / 100, `+4`) into `0x96bdd8`, only for a signed row id below 0x100 (bugs.md 73) |
| `FUN_006562b0` | Frees it and clears that index |
| `FUN_00656390` | (expansion, name string, after): the next hireling row of that version whose name range holds the string |
| `FUN_00656440` | (expansion, id, after): the next row of that version with `+8` == id |
| `FUN_006564d0` | (expansion, seller, difficulty, after): the next hireling row whose `+0x14` is seller, `+0x10` is difficulty + 1 and version word is 0 / 100 |
| `FUN_00656620` | Loads npc (0x4c) |
| `FUN_00656900` | The npc row of a monster class (0x4c rows, `+0`) |
| `FUN_00656930` | Loads monsounds (0x94) |
| `FUN_00656f90` | A monsounds row |
| `FUN_00656fc0` | The monsounds row of MonStats row n (`+0x14` word, signed, below the sounds count); 0 without either table or for n >= the MonStats count |
| `FUN_00657010` | Parses a MonStats2 component list (`"a,b,..."`, up to 12 codes of at most 4 characters, through the compcode link) for layer n into `+0x15 + n` (count) and `+0x26 + 12n`; layer 15 also sums the extra choices into `+0x25` (at most 0xfe). Caller `FUN_006571a0` |
| `FUN_00658460` | Is MonType a one of b (its three equivs walked) |
| `FUN_00658520` | Loads montype (0xc) and its is-a bit matrix (line 0xafc) |
| `FUN_006586d0` | Frees it (0xb16) |
| `FUN_00659500` | Loads monlvl (0x78) |
| `FUN_00659a10` | Loads monpreset (4: act, Place) and the first row and count per act at `0x96c6dc` / `0x96c6f0` |
| `FUN_00659af0` | Frees it |
| `FUN_00659b40` | (act, &count): the act's first monpreset row (act < 5) |
| `FUN_00659b80` | (kind, n): n + the superunique count (kind 0), + the MonStats count (kind 2), else n |
| `FUN_00659bb0` | With the compile flag, loads sounds (2: `Sound`, link line 0xc99) |
| `FUN_00659c30` | Frees it |
| `FUN_00659c60` | Loads monseq (6) and the per-sequence index (first row, two counts; line 0xccc) |
| `FUN_00659de0` | Frees it (0xcea) |
| `FUN_00659e60` | Loads monequip (0x1c; more than 0x7ffe is fatal, 0xd1c): MonStats `+0x2a` = its first row (-1 none); a slot with a bad location (1..10) or an unknown code is cleared |
| `FUN_0065a190` | Frees the monster tables (monequip, npc, hireling, monpreset, superuniques, monumod, monstats, monstats2, monprop, monsounds, monseq, the treasure classes, monlvl, the unique names) |
| `FUN_0065a390` | Loads the treasure classes (link line 0x60e; `FUN_006541c0`, `FUN_006547d0`, `FUN_0065a2c0`); more than 0xfffe is fatal (0x616) |

## TokTbls.cpp, MissileTbls.cpp, OverlayTbls.cpp

| Address | What |
|---|---|
| `FUN_0065adc0` | Loads plrtype and plrmode (0x34, `token`) into one array (line 0x37) |
| `FUN_0065aef0` | Loads monmode (0x34, the `*_Dir` columns) |
| `FUN_0065b1b0` | Loads objtype and objmode into one array (line 0x94) |
| `FUN_0065b2e0` | Loads composit (0x34) |
| `FUN_0065b350` | Loads armtype (0x34) |
| `FUN_0065b3c0` | Frees the token tables (lines 0xd6, 0xe2) |
| `FUN_00663210` | Frees missiles and its side array (line 0x19e) |
| `FUN_00664150` | Loads overlay (0x84, link line 0x38) |

## FieldTbls.cpp and AnimTbls.cpp

| Address | What |
|---|---|
| `FUN_0066a2b0` | The field: width at `+2`, height at `+6`, bytes from `+10` copied (line 0x3e); the half sizes at `0x96d664` / `0x96d668` and ten row offsets at `0x96d630..0x96d650` (nine dwords, 4 bytes apart; the Ghidra output's ten is off by one) |
| `FUN_0066a420` | Frees it (0x5b) |
| `FUN_0066a470` | The half width and height. No caller |
| `FUN_0066a4b0` / `FUN_0066a500` / `FUN_0066a540` | Allocate (8 bytes, line 0x87) / free (0x94) / set an origin pair |
| `FUN_0066a580` | The field byte at (x, y) from an origin. No caller |
| `FUN_0066a700` | Reads `DATA\GLOBAL\expfield.d2` (line 0x28) into `FUN_0066a2b0` |
| `FUN_0066a770` | Reads `DATA\GLOBAL\AnimData.d2` (line 0x8a): 256 hash buckets, each a count then 0xa0-byte records, into a 0x4a4-byte header (`+0x40c` = 0x800, `+0x410` = 0x100) |
| `FUN_0066a830` | Frees it (lines 0xbe, 0xbf) |

## Where d2d does the same

d2d keeps its tables in its own containers, so the loaders, frees and
link tables above stay oracle-only: d2d has no step to cite them at. They
are listed in replaced.tsv, with the load-time helpers (the calc compilers
`FUN_00611bd0` / `FUN_00611c70` and their buffer `FUN_006118b0`, the States
masks and lists, the compile flag and the .bin read, the treasure-class
builders, AnimData.d2's reader). These
have a step d2d does the same, cited where it does it:

| game.exe | What d2d does the same | d2d |
|---|---|---|
| `FUN_0061e4a0` | A LvlPrest / LvlTypes file name: `/` to `\`, after `DATA\GLOBAL\TILES` | `components/drlg/outdoor_data.hpp` |
| `FUN_0061eaa0` | LvlTypes row n: d2d finds it by Id, and 1.14d's 36 Ids are the compiled row numbers | `load_room_dt1s` |
| `FUN_00653ed0` / `00653f10` / `00653f50` | A unique's prefix / suffix / appellation: rand(row count) on the seed. `FUN_004ac870` draws the suffix, then the prefix; when `FUN_0045c390` < 50, a second pass draws the appellation, suffix, then prefix | `unique_name` (`components/game/ai.cpp`) |
| `FUN_00654e80` | The chest treasure class by (difficulty, act, chest), each clamped | `rules::chest_tc` |
| `FUN_00656900` | The vendor's npc.txt row (none is fatal in `FUN_0062efb0`, line 0xcdc; d2d skips the mults) | `rules.cpp` prices |
| `FUN_00656fc0` | MonStats' MonSound row, the last fallback | `rules::boss_sound` |
| `FUN_00657010` | A MonStats2 look list: one leading quote skipped, a later one ends it, stop at an empty entry or one over 4 characters, at most 12 codes. 1.14d's lists hit none of these limits (`act2male` S1v's trailing comma adds nothing). Ported, `tools/emu/component_list.py` | `split_variants` (`components/game/gamedata/gamedata.cpp`) |
| `FUN_00659b40` / `00659b80` | MonPreset by act, then a row's id by its kind (MonPlace past MonStats and SuperUniques, a superunique past MonStats) | `ds1_units` (`components/drlg/units.cpp`) |

`FUN_0061fae0`'s per-row DT1 set stops at the first file named `0` (Act 1
Town, Act 1 Jail and Act 2 Basement have names after it), but rooms list
their DT1s through `FUN_0066f240` by mask bit with no such stop, as d2d does.
So the per-row set (`FUN_0061fae0`, each file through `FUN_00604a40`) and
the load-all that builds it (`FUN_00619300`) are loaders d2d has no step
for: listed in replaced.tsv.

## Verified in the emulator

Three oracles in `tools/emu/` run these 54 helpers from stock game.exe 1.14d
(SHA-256 `631066c1...adaaf`) on random tables, with the data-tables globals
written directly (no MPQ is read) and the callees hooked and logged. Each
compares the return value, the table bytes after the call, the callee log and
the bytes `ret n` popped against a hand-written model, and `--mutation-check`
breaks the model 26 / 14 / 19 ways and needs each to fail. Re-check:
`cd tools/emu && uv run python monster_tbls.py` (4,930 cases), `item_tbls.py`
(2,078), `lvl_tbls.py` (3,220), each with `--mutation-check`.

The hooked callees are the growing allocator `0x40b4b0` (modelled as a realloc
that copies the old block, which is **assumed**, not traced: `FUN_0040a1f0`),
the excel link `0x6bd500` / `0x6bd3c0`, the table free `0x6125c0`, the link
free `0x6bd0b0`, the pool and client releases, the seeded random `0x45c3e0`,
the string lookup `0x524a30`, the DS1 release `0x668300` and `wsprintfA`. The
C runtime's `memset`, `strchr` and `atol` run for real.

**What the traces settled**

- The row getters differ in what they let through. `FUN_00654fe0`,
  `FUN_00636b20` and `FUN_006375c0` return 0 for `n >= count` **and for -1
  only**: any other negative `n` is below the count and gives
  `table + n * size`, an address before the table. With no table they halt on
  the line in the rows above (0x6dc / 0x4f2 / 0x5d0); an address that wraps to
  zero halts on the second line (0x6dd / 0x4f3 / 0x5d1). `FUN_006335a0` (items index)
  returns -1 for any `n < 0` or `n >= count`. `FUN_00656f90` and
  `FUN_0061e470` / `FUN_0061f0b0` return 0 outside `0 <= n < count`.
  `FUN_0061eaa0` checks neither bound (n * 0x788 + table for any n, drawn from
  -8 to the row count + 8) and `FUN_0061fa90` only n < 0 (it has no count; the
  index is read at n, drawn up to 15).
- `FUN_00658460` (MonType) and `FUN_00638cd0` (ItemTypes) walk equivalents with
  a stack (a 128-int local) and **no visited set**: the depth guard (`0x7c <`
  entries left after a pop) returns 0 only for a walk that grows. A cycle of
  single links (A names B, B names A, the wanted class elsewhere) never
  returns; the oracle sees the instruction limit run out (bugs.md 69). The two
  differ at the edge: `b < 1` is 0 for MonType and **1** for ItemTypes; MonType
  reads three equivalents (`+2`, `+4`, `+6`), ItemTypes two (`+4`, `+6`). The
  first equivalent is pushed only when positive; the later ones when non-zero,
  so a negative one is pushed and indexes the table below row 0. The oracles
  fill the rows before row 0 with real equivalents and build walks that reach a
  target only through such a row; skipping the negative equivalent is one of
  the mutations and is caught.
- `FUN_00653f90` grows the treasure class array by 16 records (0x2c bytes) only
  when the count is a multiple of 16 (the pool call is `0x40b4b0` with the old
  block in EDX, line 0x3a2), then zeroes the new record; `FUN_00654010` /
  `FUN_00654080` do the same per class for the 0x1c-byte items (line 0x3ba).
  `FUN_00654010` does not handle a smaller count: it would hand `memset` a
  negative length (not run; the callers traced here only grow).
- `FUN_006540c0` (change a treasure item's chance) keeps two running columns in
  step: for the chance column (`+4` of each item, class total `+0xc`) always,
  for the other (`+0` of each item, class total `+8`) only when the stack flag
  is zero. The span is measured to the next item's value, or to the class
  total for the last item; every later item and the total move by the
  difference. The item index is a signed division of the pointer difference
  by 0x1c.
- `FUN_00654410` splits a number off a cursor (`*ESI`) at the character in AL:
  the separator is overwritten by 0, the cursor moves past it, a missing
  separator sets the cursor to null, and the return value is `atol` of the
  text before it (white space and a sign allowed; values past 32 bits stop the emulated C runtime and were not tested).
- `FUN_00653ed0` / `00653f10` / `00653f50` (unique title / prefix / suffix):
  nothing is drawn unless the flag in ECX is non-zero **and** the count is
  positive. The seed pointer is flag + 0x20, the draw is below the count, a
  zero 16-bit entry or a missing string gives the empty string `0x96d4b4`.
- `FUN_00656390` (hireling by name string) and `FUN_00656440` (by id) start
  after the row passed in (index + 1), or at row 0 for null, and match the
  version word (`+0`: 100 in the expansion, else 0). The string range is
  inclusive at both ends (`+0x114` <= s <= `+0x116`).
- `FUN_00656900` returns the **first** npc row with the id; `FUN_0061f0e0` the
  first lvlprest row with `+4` (LevelId) == key; `FUN_0061f490` the first lvlmaze row;
  `FUN_0061f310` halts unless a lvlwarp row has the id and a letter that is
  `b`, equals the request or the request is `b`.
- `FUN_0061fc10` and `FUN_0061fc80` are string-to-index lookups in two static
  tables of game.exe: 36 level-type names at `0x6e7d50` (16 bytes each:
  `None`, `1 Town`, `1 Wilderness`, `1 Cave`, `1 Crypt`, `1 Monestary`,
  `1 Courtyard`, `1 Barracks`, `1 Jail`, `1 Cathedral`, `1 Catacombs`,
  `1 Tristram`, `2 Town`, `2 Sewer`, `2 Harem`, `2 Basement`, `2 Desert`,
  `2 Tomb`, `2 Lair`, `2 Arcane`, `3 Town`, `3 Jungle`, `3 Kurast`,
  `3 Spider`, `3 Dungeon`, `3 Sewer`, `4 Town`, `4 Mesa`, `4 Lava`, `5 Town`,
  `5 Siege`, `5 Barricade`, `5 Temple`, `5 Ice`, `5 Baal`, `5 Lava`; the
  spelling `Monestary` is the binary's) and 20 DT1 piece names at `0x6e7f90`
  (8 bytes: `fl wl wr wtlr wtll wtr wbl wbr wld wrd wle wre co sh tr rf ld rd fd
  fi`). The EDI argument is compared as a whole string, case-sensitively; a
  name starting with `0` returns 0 without a search; a miss halts (0x4a5 /
  0x4d0).
- `FUN_0061e4a0` turns `/` into `\` in the path and, for two or more
  characters, rewrites it as `prefix\path` through `wsprintfA` into a 60-byte
  local, then copies the result back over the caller's path (read from the
  decompile; a longer result is unchecked: bugs.md 70).
  `FUN_0061ddf0` returns `0x96c9f4` and stores `0x96c9f8` through ECX.
  `FUN_0061eb40` stores a 0 byte at the destination, then copies string `k` of
  a lvltypes row only when `k < 0x20` (signed, so a negative `k` reads before
  the row: not run); the oracle shows the 0 byte for `k >= 0x20` and the copy
  for `k < 0x20`.

**Verified versus assumed.** Verified: the rows above for the inputs the
oracles draw (random tables, edge counts, null tables, the wrapped pointer, the
depth edge of the walks). Assumed: the realloc copy semantics of `0x40b4b0`;
the callees' own behaviour (each is traced elsewhere or not at all); the
negative `memset` length of `FUN_00654010`; atol past 32 bits; negative `k` in
`FUN_0061eb40`; the 60-byte buffer overflow of `FUN_0061e4a0` (a longer `prefix\path` overruns
the local and the copy back into the caller's buffer; the /GS cookie check ends
in `__security_check_cookie`).

| Oracle | Functions |
|---|---|
| `monster_tbls.py` | `FUN_00653d60`, `00653ed0`, `00653f10`, `00653f50`, `00653f90`, `00654010`, `00654080`, `006540c0`, `00654410`, `00654dd0`, `00654fc0`, `00654fe0`, `00655710`, `00656390`, `00656440`, `00656900`, `00656f90`, `00658460`, `00659b40`, `00659b80`, `00659c30` |
| `item_tbls.py` | `FUN_00633540`, `00633590`, `006335a0`, `006336a0`, `00633ea0`, `00634250`, `00634260`, `00636b10`, `00636b20`, `006372c0`, `00637490`, `006374a0`, `006375b0`, `006375c0`, `006379d0`, `006385d0`, `00638aa0`, `00638c80`, `00638cd0`, `006393e0`, `00639c90`, `00639cb0`, `00639cc0` |
| `lvl_tbls.py` | `FUN_0061ddf0`, `0061e440`, `0061e470`, `0061e4a0`, `0061ea90`, `0061eaa0`, `0061eae0`, `0061eb40`, `0061f030`, `0061f0b0`, `0061f0e0`, `0061f300`, `0061f310`, `0061f480`, `0061f490`, `0061fa90`, `0061fc10`, `0061fc80`, `006200d0` |

### Loaders and getters (`monster_loaders.py`)

`tools/emu/monster_loaders.py` runs 19 more MonsterTbls.cpp functions from stock
game.exe 1.14d: the table loaders, the freers and four getters (4,050 cases,
`--mutation-check` breaks the model 36 ways). Each loader builds a column list
(5 dwords an entry: name, type, size, offset, linker) and calls CompileTxt
`0x6122f0`; the oracle hooks CompileTxt, records the list, the table name, the
record size and the row-count address, then writes a scripted row count and
returns a scripted table. The link creator `0x6bd040`, the table and link
frees, the pool free, the fatal path, `D2CheckExpansionGame` `0x408f20` and
the string lookup `0x524d30` are hooked and logged (the lookup's log holds its name pointer only; its output
pointer is not checked); `strchr` runs for real. Each
loader and freer case fills the data page `0x96b000..0x96e000` with random
dwords and requires the dwords that changed to be exactly the ones the model writes. Re-check:
`cd tools/emu && uv run python monster_loaders.py` (needs `D2_MPQ_DIR`; no MPQ
is read) and with `--mutation-check`.

- **Schemas.** Compared column by column (name, type, size, offset, linker) with
  the model: `FUN_00653db0` (one `Name` KEY_WORD column, linker `0x6117b0`,
  record 2, into `0x96d488 + 4n`, count `0x96d498 + 4n`; `n >= 4` unsigned,
  so -1 too, does nothing), `FUN_00654f20` (4 CHAR columns), `FUN_00655030` (16 columns, link
  `0x96c87c`, `exclude1/2` linked to the MonType link `0x96c868`),
  `FUN_00655720` (70 columns: `namefirst` / `namelast` ASCII 32 at `+0xd3` /
  `+0xf3`, six skill groups linked to the skills link `0x96c7cc`, `hiredesc`
  CODE_CHAR at `+0xd2` linked `0x96bce8`), `FUN_00656620` (20 columns, `npc`
  linked to the MonStats link `0x96c6ac`), `FUN_00659a10` (`Act` CHAR, `Place`
  LINKER_BIT with the function `0x659990`) and `FUN_00659bb0` (`Sound`
  NAME_I_WORD, link at line 0xc99, only with the compile flag `0x96c8b4`).
- `FUN_00655030` caps the monumod row count at 0x100 with a **signed** compare
  (a negative count is kept). `FUN_0065a390` is fatal (0x616) when the parsed
  treasure class count is 0xffff or more, also signed; its three callees
  (`FUN_006541c0`, `FUN_006547d0(pool)`, `FUN_0065a2c0`) run in that order after
  the link (line 0x60e) and are hooked, so their own work is not covered
  here (`FUN_006547d0`'s is, by `load_treasure.py`).
- `FUN_00655720` after the compile: all 512 dwords of the two id-line tables
  `0x96bdd8..0x96c5d8` are set to -1; per row the string ids of NameFirst and
  NameLast go to `+0x114` / `+0x116` (low 16 bits of the lookup result); with
  the expansion flag the loader is fatal on a zero first id (0x816), a last id
  not above the first (0x817, tested second) and a row id of 0x100 or more
  (0x818). The first row of each (version >= 100, id) is stored as
  `table[0x100 * (version >= 100) + id]`, only while the entry is still
  negative, and only for a signed id below 0x100 (a classic-mode id of 0x100 is
  skipped). Below version 100 an id of -2 addresses the hireling table pointer
  and overwrites it when that pointer is signed-negative (bugs.md 73). A halt
  leaves the earlier rows' ids written.
- The free functions leave pointers behind (bugs.md 71): `FUN_006562b0` unloads
  hireling and zeroes the count and id lines but not `0x96bdd0`;
  `FUN_00659af0` unloads monpreset and clears the per-act tables but not
  `0x96c6d8`; `FUN_00659de0` clears the MonSeq count `0x96c7b0` (not the table,
  link or extra block pointers) and, when an extra block was freed, its count
  `0x96c7b8`; `FUN_006586d0` clears MonType's table and link but not the extra
  block pointer `0x96c874` (left dangling; its body is guarded on `0x96c86c`, so
  a second call does nothing, and only the other three free twice); `FUN_00653e20` and `FUN_00654d50` do clear what they free.
  `FUN_006562b0` calls the unload unconditionally, the others test the pointer.
- `FUN_00659a10` builds the per-act first-row / count tables from the Act byte
  of each row: act 1's table starts at the first row, every act step records
  the row where the next act starts and the count of the finished one. The two
  tables have five slots (`0x96c6dc..0x96c6ec`, `0x96c6f0..0x96c700`) and are
  adjacent; an Act byte above 5 writes `perAct[5]` over `perActId[0]` and so on,
  and an Act-6 row's final `perActId[5]` store lands on `0x96c704`, the superunique
  table pointer (bugs.md 72; the shipped monpreset uses acts 1..5).
- `FUN_006564d0` is not a lookup by class: it matches `+0x14` (the `seller`
  column, the NPC class) with its second argument, `+0x10` (difficulty) with the
  third plus one, and the version word with 0 / 100. It starts after the
  previous row (pointer difference divided by 0x118, truncating toward zero,
  plus one; an unaligned or lower pointer is not rejected), and returns 0 past
  the table.
- `FUN_00656fc0` and `FUN_006556e0` reject only `n >= count` (signed): a negative
  `n` indexes below the table (bugs.md 73), as for the row getters above.
- `FUN_00654e80` clamps each of difficulty, act and chest (`<= 0` gives 0) and
  indexes `0x96c5f4 + 4 * (15 d + 3 a + c)`; act has five values (0..4), the
  others three.
- `FUN_00657010` (component list for MonStats2 layer `slot`, `slot < 0x10`
  else nothing): clears the slot's count byte (`+0x15 + slot`) and its 12 code
  bytes (`+0x26 + 12 slot`) to 0xff; a null text stops there. A leading `"` is
  skipped, any other `"` is overwritten with NUL (the scan continues past it, so
  `ab"cd` reads as `ab`). The text is then split on commas; an empty token or one
  of more than four characters ends the list without storing it (the codes
  before it are kept); a token is padded with spaces to four characters,
  resolved with `GetClassIdFromName(compcode link, code, 1)` (hooked) and its
  low byte stored; at most 12 codes. The count is stored to `+0x15 + slot`. On
  slot 15 only, the byte at `+0x25` is the sum over the 16 count bytes
  `+0x15..+0x24` of (n - 1) for each n above 1 (the sum includes slot 15's own
  count), capped at 0xfe.

**Assumed here.** The string lookup, `GetClassIdFromName` and the three
treasure class builders are hooked (call order and arguments checked, not their
work; for the string lookup only the first argument, the name pointer, is
logged and checked); `FUN_006541c0`'s register inputs are unknown and are not logged.
`CompileTxt`'s own behaviour is verified by `txt_loaders.py`. The row bytes the
parser would write are not produced (CompileTxt returns a scripted table), so
what a real `.txt` yields for these columns is not claimed.

| Oracle | Functions |
|---|---|
| `monster_loaders.py` | `FUN_00653db0`, `00653e20`, `00654d50`, `00654e80`, `00654f20`, `00655030`, `006556e0`, `00655720`, `006562b0`, `006564d0`, `00656620`, `00656fc0`, `00657010`, `006586d0`, `00659a10`, `00659af0`, `00659bb0`, `00659de0`, `0065a390` |

Function names such as `TXT_FreeExpansionLvlTbls` or `LVLTBLS_BuildPortalLevelArray`
in the sections below come from the redivivus (Ghidra) database; the stock binary
carries no names, so each name is a label for the address, not a claim about its source.

### Loaders and getters, second batch (`txt_schemas.py`)

`tools/emu/txt_schemas.py` runs nine CompileTxt loaders and one getter from stock
game.exe 1.14d (1,200 cases, `--mutation-check` breaks the model 25 ways). The
harness is `monster_loaders.py`'s rig: CompileTxt 0x6122f0 is hooked and logs the
column list, the table name, the count address and the record size; the string
lookup 0x524d30 is hooked and logs the name pointer it was given.

* **FUN_00617d90** (difficultylevels, stdcall pool): 22 INT columns in the
  array's order (`ResistPenalty` at 0, ..., `GambleUltra` at 0x54), record 0x58,
  table `0x96c8ac`, count `0x96c8b0`. Any count other than 3 halts (line 0x61f) after the store.
* **FUN_00637620** (itemratio, fastcall pool): `Version` SHORT at 0x40, `Uber` and
  `Class Specific` CHAR at 0x42 / 0x43, then 16 INT columns; record 0x44, table
  `0x96cc4c`, count `0x96cc48`.
* **FUN_0061f130** (lvlwarp): 11 INT columns and `Direction` as a one-byte ASCII
  column at 0x2c; record 0x30. The table goes to `0x96ca00`; the count is written
  to `0x96ca04` from a stack slot (the rig logs the slot's address, which is not checked).
* **FUN_0061f380** (lvlmaze): 7 INT columns, record 0x1c; table `0x96ca08`, count `0x96ca0c`.
* **FUN_00659500** (monlvl): 30 INT columns (AC, TH, HP, DM, XP with their (N) and
  (H) variants, then the L- per-level variants; `XP(N)` is at 100), record 0x78,
  table `0x96c7a0`, count `0x96c7a4`.
* **FUN_00637500** (lowqualityitems): one ASCII column of 0x1f bytes, record 0x22;
  table `0x96cc5c`, count `0x96cc58`. Then for each row, in order, the name goes to
  STRTABLE_LookupString and the id is stored as a short at row +0x20.
* **FUN_00636770** (qualityitems): 21 columns (`nummods` CHAR at 0x0a; `mod1code`
  and `mod2code` NAME_INT at 0x0c / 0x1c linked to `0x96bcd8`; the three
  parameter triples at 0x10 and 0x20; `effect1` / `effect2` ASCII 0x1f at 0x2c /
  0x4c; the ten equipment flags at 0..9 with `wand` at 4 and `scepter` at 3), record
  0x70, table `0x96cc54`, count `0x96cc50`. After the compile, each row's `effect1`
  is looked up when its first byte is non-zero and its id stored as a short at
  +0x6c; `effect2` likewise to +0x6e. The first store is written through the
  `effect2` field's address (`effect2 + row + 0x20`), so it lands at +0x6c, the last
  two bytes before the record's end; the disassembly agrees with the decompile.
* **FUN_00618d90** (pettype, fastcall pool): creates the link at `0x96c81c`
  (`.\\DATATBLS\\DataTbls.cpp`, line 0x729), 20 columns (`pet type` NAME_I_INT on
  that link, `group` / `basemax` SHORT, six BIT columns in the dword at +4 with bit
  numbers 0..5, the icon and class strings, `name` KEY_WORD linked to
  DATATBLS_LookupStringId 0x6117b0), record 0xe0, table `0x96c818`, count
  `0x96c820`. A count above 0xff (signed) halts at line 0x72b; after the compile the
  count is stored as 0 when below 1 (`size & ((size < 1) - 1)`); the decompile's
  later 0x100 clamp is then unreachable.
* **FUN_00637320** (books, fastcall pool): 9 columns, `name` KEY_WORD linked to
  0x6117b0, two RAW4 spell codes at +0x18 / +0x1c, `pSpell` INT, two NAME_INT skill
  columns linked to the skills link `0x96c7cc`, record 0x20, table `0x96cc64`,
  count `0x96cc60`.
* **FUN_00613e60** (TXT_Experience_GetExpRatio, stdcall level): the table at
  `0x96c8a8`. Level <= 0 gives row 0's ExpRatio (+0x1c, not 0 as the decompile's
  first branch suggests when the table is set); a level above the first dword
  (signed) gives 0; otherwise row level + 1 (`+0x20 * level + 0x3c`). A null table
  gives 0. The disassembly (`00613e60`..`00613e8d`) agrees with the decompile.

The oracle's table pointers, column lists, record sizes and count addresses are
the model's; the data page `0x96b000..0x96e000` is checked dword by dword, and the
two post-process loaders also compare their row tables byte by byte after the
lookups. Re-check: `cd tools/emu && uv run python txt_schemas.py` (needs
`D2_MPQ_DIR`; no MPQ is read), and with `--mutation-check`.

**Not covered here:** the other cited DataTbls.cpp, ItemTbls.cpp, LvlTbls.cpp, MonsterTbls.cpp, TokTbls.cpp,
MissileTbls.cpp, OverlayTbls.cpp, FieldTbls.cpp and AnimTbls.cpp functions that
are not in the tables above.

| Oracle | Functions |
|---|---|
| `txt_schemas.py` | `FUN_00617d90`, `00618d90`, `00637620`, `00637320`, `0061f130`, `0061f380`, `00659500`, `00637500`, `00636770`, `00613e60` |

### FieldTbls.cpp (`fieldtbls.py`)

`tools/emu/fieldtbls.py` runs eight FieldTbls.cpp functions from stock game.exe
1.14d (600 cases, `--mutation-check` breaks the model 17 ways). The archive
reader is hooked (D2FILE `0x517079`, logged with the path it was given); the
fatal path, the pool and client releases run as hooked logs; the memmove
`0x6829c0` runs for real.

* **FUN_0066a2b0** (InitFieldData, stdcall archive and an unused second stack argument `dwUnused`, which the oracle passes but the code never reads): the archive's width is the
  dword at +2, its height the dword at +6, the bytes from +10. The copy is
  `w * h` bytes. **The stride is the height**: the nine row offsets at
  `0x96d630 + 4k` are `Y[k] * h + X[k]` (X at `0x749780`, Y at `0x7497a4`, the
  table of game.exe's step deltas), though the Ghidra output multiplies by
  `nWidth`. Half height goes to `0x96d664` and half width to `0x96d668`; the
  table pointer to `0x96d654`, the size to `0x96d660`, width `0x96d65c` and
  height `0x96d658`. The archive is freed as client memory (line 0x50).
* **FUN_0066a420** (FreeFieldData): frees the table if set (pool, line 0x5b),
  clears the table, the size, the dimensions and the half sizes, returns 1.
* **FUN_0066a470** (GetFieldCenterOffsets, stdcall two pointers): the half
  height at `0x96d664` goes through the **first** pointer and the half width at
  `0x96d668` through the second (the decompile's names are the other way round).
* **FUN_0066a4b0 / 0066a500** (AllocPoint / FreePoint): an 8-byte pool block
  (line 0x87) with x = y = 0; the free checks null (line 0x93) and frees (line 0x94).
* **FUN_0066a540** (SetXY, stdcall point, x, y): x at +0, y at +4; null halts (line 0xa1).
* **FUN_0066a580** (field byte, stdcall origin, x, y): null halts (line 0xb0);
  otherwise the byte at `table + x + ((y - origin[1]) << 8) - origin[0]`. The row
  stride here is 0x100, not the width.
* **FUN_0066a700** (LoadExpFieldFile, fastcall pool): wsprintfA gives
  `DATA\GLOBAL\expfield.d2`, then D2FILE with line 0x28, then InitFieldData.

Not reached here: the null allocation halts of InitFieldData (line 0x40) and
AllocPoint (line 0x88): the allocator hook returns fresh memory in this oracle, so the null branch is not run.

| Oracle | Functions |
|---|---|
| `fieldtbls.py` | `FUN_0066a2b0`, `0066a420`, `0066a470`, `0066a4b0`, `0066a500`, `0066a540`, `0066a580`, `0066a700` |

### Token, missile and overlay tables (`tok_overlay.py`)

`tools/emu/tok_overlay.py` runs six functions from stock game.exe 1.14d (540
cases, `--mutation-check` breaks the model 17 ways), on `monster_loaders.py`'s rig.

* **FUN_0065aef0** (monmode, fastcall pool): name ASCII 0x1f, token RAW4 at 0x20,
  fourteen BYTE direction counts `DT_Dir`..`KB_Dir` at 0x24..0x31, then `SQ_Dir`
  and `RN_Dir` at 0x32 / 0x33; record 0x34. The table goes to `0x96d4bc` and also
  `0x96d4c0` / `0x96d4c4`; the count (copied from a stack slot) to `0x96d4b8`.
* **FUN_0065b2e0** (composit) and **FUN_0065b350** (armtype): name ASCII 0x1f,
  token RAW4 at 0x20, record 0x34, no count (null). Tables to `0x96d4ec` / `0x96d4e8`.
* **FUN_0065b3c0** (free the token tables): frees the merged plr block `0x96d4dc`
  (TokTbls.cpp line 0xd6) and the merged obj block `0x96d4cc` (line 0xe2) through
  the pool; unloads monmode `0x96d4bc`, composit `0x96d4ec` and armtype `0x96d4e8`
  through the table free `0x6125c0`, and clears the five pointers. The calls run in the
  order plr free, monmode, obj free, composit, armtype. The mirror pointers are not
  cleared and stay set: monmode's Mode2 / Mode3 `0x96d4c0` / `0x96d4c4`, the plr
  mirrors `0x96d4e0` / `0x96d4e4`, and the obj mirrors `0x96d4d0` / `0x96d4d4`.
* **FUN_00663210** (free the missiles, MissileTbls.cpp line 0x19e): pool free of
  `0x96bc90` (cleared with the side counts `0x96bc94` / `0x96bc98`), unload of the
  list `0x96c794` and link free of `0x96c798` (both **left set**), then `0x96c79c`
  cleared.
* **FUN_00664150** (overlay, fastcall pool): link `0x96c7e8` (OverlayTbls.cpp line
  0x38), 25 columns (overlay NAME_I_WORD on the link, Filename ASCII 0x40 at +2, and
  the frame, offset, height, colour and flag fields), record 0x84, table `0x96c7ec`,
  count `0x96c7f0`.

Not covered here: FUN_0065adc0 (plrtype/plrmode) and FUN_0065b1b0 (objtype/objmode)
merge two compiled tables with AllocServerMemory, memcpy and two unloads; their
decompile needs the copy and unload helpers modelled, and is left for a later pass.

| Oracle | Functions |
|---|---|
| `tok_overlay.py` | `FUN_0065aef0`, `0065b2e0`, `0065b350`, `0065b3c0`, `00663210`, `00664150` |

### AnimTbls.cpp (`anim_tbls.py`)

`tools/emu/anim_tbls.py` runs the AnimData loader and the record free from stock
game.exe 1.14d (80 cases, `--mutation-check` 7 ways), on the field oracle's rig.

* **FUN_0066a770** (TXT_AllocTxt_AnimTbls, fastcall pool): a `0x4a4`-byte block
  (line 0x83), zeroed by memset; wsprintfA gives `DATA\GLOBAL\AnimData.d2`, which
  D2FILE loads with no size pointer (line 0x8a). The archive's address is stored at
  +0, then 256 slots from +4: slot k is the address of bucket k, the next bucket
  starts `4 + count * 0xa0` bytes after the one before. The defaults are
  `0x800` at +0x40c and `0x100` at +0x410. (The Ghidra output's bucket loop is
  garbled; the disassembly is the model.)
* **FUN_0066a830** (ANIMDATA_FreeAnimDataRecord, fastcall record): a null record
  does nothing; otherwise the client release of its records (+0, line 0xbe) and the
  pool free of the record (line 0xbf), in that order.

| Oracle | Functions |
|---|---|
| `anim_tbls.py` | `FUN_0066a770`, `0066a830` |

### TokTbls.cpp merges (`tok_merge.py`)

`tools/emu/tok_merge.py` runs the two token merges from stock game.exe 1.14d (160
cases, `--mutation-check` 8 ways). The compile hook returns one scripted table per
call, and the source tables are real blocks, since the merge copies from them.

* **FUN_0065adc0** (plrmode_plrtype, fastcall pool): compiles `plrtype`, then
  `plrmode` (record 0x34); allocates `(t + m) * 0x34` (line 0x37); copies plrtype
  then plrmode behind it; unloads both sources. Stores: Mode1 `0x96d4dc` = the
  block, Mode2 `0x96d4e0` = the block, Mode3 `0x96d4e4` = block + t * 0x34, count
  `0x96d4d8` = t + m.
* **FUN_0065b1b0** (objtype_objmode): the same with `objtype` and `objmode` (line
  0x94): ObjType `0x96d4cc`, ObjTypeMode `0x96d4d0`, ObjMode `0x96d4d4` = block +
  t * 0x34, count `0x96d4c8`.

| Oracle | Functions |
|---|---|
| `tok_merge.py` | `FUN_0065adc0`, `0065b1b0` |

### LvlTbls.cpp: expansion free, lvlsub free and portal array (`lvl_small.py`)

`tools/emu/lvl_small.py` runs three LvlTbls.cpp functions from stock game.exe 1.14d
(440 cases, `--mutation-check` 15 ways).

* **FUN_0061f9c0** (TXT_FreeTxt_LvlSub): N = `0x96ca14`. The DS1 file array at
  `0x96ca24`: each non-null slot released (`0x668300`, given the slot's address),
  then client-freed (line 0x3d8) and cleared. The sub-preset rows at `0x96ca10`
  (0x15c bytes each): room data freed (`0x670630`) for each of the N rows, then
  unloaded (`0x6125c0`) and cleared. The index at `0x96ca18` is pool-freed (line
  0x3e8) and cleared. The three parts are independent: the row loop runs even when
  the file array is null.

* **FUN_0061fbf0** (TXT_FreeExpansionLvlTbls): if `0x96ca1c` is set, pool-free it
  (line 0x43a); the pointer is **not** cleared (the Ghidra output agrees).
* **FUN_0061dd00** (LVLTBLS_BuildPortalLevelArray, cdecl, the LevelDefs row table
  in EAX): counts the rows whose dword at +0x8c is non-zero (rows of 0x9c bytes,
  the level count at +0xc5c of the Items table at `0x744304`), stores the count at
  `0x96c9f8`; with a non-zero count, allocates `count * 4` (line 0x16c) into
  `0x96c9f4` and fills it with the flagged row indices in order. A zero count
  leaves `0x96c9f4` alone. The fill's halt (line 0x177) needs a table that changes
  between the two loops, so it is not run.

| Oracle | Functions |
|---|---|
| `lvl_small.py` | `FUN_0061fbf0`, `0061f9c0`, `0061dd00` |

### Small helpers (`item_free_small.py`)

`tools/emu/item_free_small.py` runs ten small helpers from stock game.exe 1.14d (400
cases, `--mutation-check` 9 ways). Their callees (the table unload `0x6125c0`, the
link free `0x6bd0b0`, the pool free) are logged, not run.

* **FUN_00611d20**: returns the dword at `0x96c8a4`.
* **FUN_006125a0** (stdcall one argument): the compile flag `0x96c8b4` = (argument == 0).
* **FUN_00636b00 / 006372a0 / 006375a0 / 006378f0 / 00637490**: unload `0x96cc54`,
  `0x96ca94`, `0x96cc5c`, `0x96cc4c`, `0x96cc64`. No null test: the unload runs for 0.
* **FUN_006374a0**: returns the address `0x96cc60` (the books count) without reading it.
* **FUN_00634220**: pool-free `0x96caa4` (ItemTbls.cpp line 0x30b) when set, then clear it.
* **FUN_00634d90** (ITEMTBLS_FreeUniqueItems, not the sets free, which is FUN_00636730):
  link free of `0x96c850` and unload of `0x96c854`, neither null-tested, then the
  count `0x96c858` is cleared.

| Oracle | Functions |
|---|---|
| `item_free_small.py` | `FUN_00611d20`, `006125a0`, `00636b00`, `006372a0`, `006375a0`, `006378f0`, `00637490`, `006374a0`, `00634220`, `00634d90` |

### States helpers (`states_tbls.py`)

`tools/emu/states_tbls.py` runs three States helpers from stock game.exe 1.14d (600
cases, `--mutation-check` 7 ways). The States table is the row block at `0x96bcec`
with the count at `0x96bcf4`; rows are 0x3c bytes, and a row's flag byte for bit b
is at row + 0x10 + (b >> 3). The masks `gadwBitMasks[k] = 1 << k` are at `0x6ce268`.

* **FUN_00611d60** (DATATBLS_BuildStatesDataBitMask, fastcall struct, bit): ORs
  `1 << i` into word `i >> 5` of the struct for each state i whose flag bit is set.
* **FUN_00611dc0** (DATATBLS_BuildStatesDataList, fastcall list, counter; stack bit):
  allocates `2 * count` bytes (DataTbls.cpp line 0x64b), zeroes them, stores the ids
  of the flagged states as shorts, and the count as a short at the counter.
* **FUN_00611e60** (TXT_States_AllocItemTypesStateDataTable, fastcall list, counter;
  stack offset): as above (line 0x662); a state is listed when the short at
  row + offset is positive (signed). The Ghidra output's `overlay + offset - 2` is
  the same address.

| Oracle | Functions |
|---|---|
| `states_tbls.py` | `FUN_00611d60`, `00611dc0`, `00611e60` |

### The states row getter (`states_row.py`)

`FUN_00452040` (`states_row`, 37 bytes, GAME/Record.cpp) is the bounded row
getter of the states slot: ECX the state id, the row pointer
`[0x744304]+0xbc + id * 0x3c` for `0 <= id < [0x744304]+0xc4` (signed), 0
outside that; the same shape as `monstats_row` (0x451f80) and `skill_row`
(0x45c4b0), no assert. The three calls are `FUN_00625a70` (0x625b13, the
state bit set and clear in the unit's state words), `FUN_00453470`
(0x453535) and `FUN_0056d790` (0x56d7d6, the srvactivefunc runner of state
event 5, skills.md); d2d cites the first and the last (gamedata.cpp:78,
units.hpp:479, fight/states.cpp:480) and reads the row fields itself. Run by
`tools/emu/states_row.py` (--mutation-check, 2026-12-16): a fake tables
struct with decoy dwords beside base and count, the returned pointer and
both memory images compared against a model; 8 mutants, each caught by the
fixed cases (a wrapping id, id -1, id == count, a negative count).

### Whole loads against d2d's (`load_*.py`)

Each oracle runs one loader whole in stock game.exe 1.14d, `CompileTxt`, the
column parser, the links and its own code after them included, on your own
table (from its `.bin` and its `.txt`, which give the same lines) and on
made-up rows. `tests/game/test_load_*.cpp` prints the same lines from what d2d
keeps of the table: the made-up ones are frozen in `tests/load_*_cases.inc`,
the 1.14d table's as a digest only. Re-check:
`cd tools/emu && uv run python load_treasure.py --mutation-check`, with
`--d2d <file>` of what `test_load_treasure real` prints for a line diff; the
others alike.

* **FUN_006547d0** (`load_treasure.py`, with `FUN_0065a390` and `FUN_00654440`):
  every TreasureClassEx column. drops.md has the record.
* **FUN_006394a0** (`load_runes.py`): Runes.txt's columns but `Rune Name`. The
  loader's own field, `+0x82`, is Name's string id; its low 12 bits are the
  runeword id d2d saves.
* **FUN_00634dc0** (`load_sets.py`): Sets.txt and SetItems.txt, but the items'
  `flippyfile` and `invfile`. After the parse it links each item to its set
  in row order: the set's count (`+0xc`) and item pointers (`+0x110`, six),
  the item's place (`+0x2e`) and its set's version (`+0x22`). An item past a
  set's sixth keeps place 0 and version 0 and isn't counted.
  Six sets' full bonuses have a `state` mod naming a States row
  (`fullsetgeneric` 175, `monsterset` 176: Trang-Oul's), which `FUN_006336a0`
  looks up; the stat (0x62) puts that state on its owner (`FUN_0055b800`, case
  0x62). d2d's `apply_mod` finds no state by name and puts 0, and nothing in
  d2d reads that stat, so the oracle leaves that param out.
* **FUN_00669130** (`load_cube.py`): every CubeMain.txt column but
  `description` (d2d keeps it; the oracle doesn't compare it), inputs and
  outputs compiled. cube.md has the record.
* **FUN_0061c540** (`load_levels.py`): the Levels.txt columns d2d keeps in its
  levels; the oracle's docstring lists the others. The loader counts each
  monster list up to its first empty slot (`+0x33` mon, `+0x34` nmon, `+0x35`
  umon) and keeps the texts of LevelName (`+0x16e`) and LevelWarp (`+0x1be`).
  Its column list puts `camt1`..`camt4` all at `+0xdc`, so only the last
  counts; 1.14d leaves the four blank. d2d keeps all four, as its critters'
  counts, and the oracle doesn't compare them.

## Fourteen more functions, run in the emulator

`tools/emu/datatbls_finish.py` (`--mutation-check` 54 ways, 2,150 cases): each
function runs from stock game.exe 1.14d against a hand-written model with its
callees hooked and compared in order. The CRT `strncpy`, `_snprintf` and
`memset` run for real. The first reading of each came from the Redivivus Ghidra
database (program `win`, no revision reported) as a candidate; the emulator
decided it. The Redivivus reading of FUN_00611bd0 and FUN_00611c70 matched the code; the
description of them in skills.md did not (below, fixed), and the lvltypes row
above said a file named `0` is skipped, where it ends the row.

- **FUN_006118b0** (fastcall: ECX &buffer, EDX &size; stack &capacity, source,
  n; `ret 0xc`) appends to a growing buffer. While `size + n >= capacity`
  (signed) the capacity grows by 0x400 and the buffer is reallocated
  (FUN_0040b4b0, pool 0, DataTbls.cpp line 0x292, flag 0); a capacity that reaches
  0x7fffffff gives 0, with the capacity left grown and nothing copied. Else the
  source is copied to buffer + size, size += n, and the old size is returned.
  A capacity just under (0x7fffffff - 0x400) wraps negative on the next step and
  would loop about two million times; that is not run.
- **FUN_00611bd0** (skills) and **FUN_00611c70** (skill descriptions): ECX the text,
  EDX the record, stack offset, size, row, column (`ret 0x10`), not
  `(text, offset, record)`. No record: nothing. Otherwise FUN_006c1ae0(text, a
  0x400-byte buffer, 0x400, 0x611930, 0x6119e0, 0x6119f0) compiles it, unless
  there is no text; a length of 0 or less (or no text) stores -1, else the
  bytes are appended with FUN_006118b0 to the buffer {0x96bc70, size 0x96bc74,
  capacity 0x96bc78} (FUN_00611c70: {0x96bc7c, 0x96bc80, 0x96bc84}) and the old
  size is stored at record + offset. Both use the same three callbacks, the
  skillcalc ones: FUN_00611c70 has no misscalc lookup (skills.md said so; fixed
  there).
- **Class names** (buffer EDI, size ESI, id in ECX for players, EDX for monsters,
  EBX for objects and items, EAX for missiles). Size 0 or less writes nothing,
  except in the item name string path, which converts without testing the size.
  The last byte of the size is always forced to 0, so a name or text as long
  as the size loses its last character. FUN_00611ee0: CharStats row id (table
  +0xbc4, count +0xbc8 of the Items table pointer 0x744304, rows of 0xc4, name
  at +0x20, copied with `strncpy`) when `0 <= id < count` and the name is not
  empty, else `player %d`. FUN_00611f40: MonStats (+0xa78, count +0xa80, rows of
  0x1a8) name string id (word at +6, not 0x1506) through FUN_00524a30 and
  FUN_00526f70(buffer, wide, size); else `monster %d`. FUN_00611fa0: the row
  from FUN_00640e90(id), name at its start, non-empty; else `object %d`.
  FUN_00611fe0: the row from FUN_006335f0(id), name string id at +0xf4 (not
  0x1506); else `item %d`. FUN_00612030: `missile %d`. `%d` prints a negative
  id with its sign.
- **FUN_00617c30** frees the skills block, pool 0: the arrays at 0x96c7d4
  (line 0x5b8), 0x96c7dc (0x5be), 0x96c7e4 (0x5c5), the code buffers 0x96bc70
  (0x5cc) and 0x96bc7c (0x5d4), each cleared when freed, and the sizes and
  capacities (0x96c7d8, 0x96c7e0, 0x96bc74, 0x96bc78, 0x96bc80, 0x96bc84)
  always zeroed. Then the Skills table (0x96c7c8) and, after the link free
  FUN_006bd0b0 of 0x96c7cc, SkillDesc (0x96c7bc) and the link of 0x96c7c0:
  a table is freed at line 0x926, or four bytes before it at line 0x924 when
  0x744308 is non-zero; the table pointers are not cleared. 0x96c7d0 and 0x96c7c4
  (the counts) are zeroed. **FUN_00618c90** (states) is the same shape: the five
  arrays at 0x96bcf8, 0x96bd9c, 0x96bda4, 0x96bdac, 0x96bdb4 (lines 0x6e8,
  0x6ed, 0x6f2, 0x6f7, 0x6fc, cleared), 0xa0 bytes zeroed at 0x96bcfc, the table
  0x96bcec as above and the link 0x96bcf0.
- **FUN_00619140** (tables unload) runs 49 steps in one fixed order, listed in the
  oracle's `FREE_PLAN`: 43 unloaders (no push and no ECX in the asm; the hooks log only the address) (FUN_00612ea0
  first), and inline the CharStats (0x96c7f4), pet type (0x96c818), experience
  (0x96c8a8) and difficulty (0x96c8ac, last) table frees by the 0x924 / 0x926
  rule above, the pet link (0x96c81c, FUN_006bd0b0) and the animation data
  (0x96c8a4 in ECX, FUN_0066a830).
- **FUN_00613d30** (stdcall pool) compiles `experience`: eight INT columns
  Amazon, Sorceress, Necromancer, Paladin, Barbarian, Druid, Assassin and
  ExpRatio at 0, 4 .. 0x1c, record 0x20, no row count, table to 0x96c8a8.
  **FUN_0061e520** (fastcall pool) compiles `lvltypes` (32 ASCII `File n`
  columns of 0x3b at 0x3c steps, Act CHAR at 0x780, Expansion INT at 0x784,
  record 0x788, count 0x96c9fc, table 0x96c9f0), then calls FUN_0061e4a0 on each
  of the 32 names of each row with the string at 0x6e867c (`DATA\GLOBAL\TILES`).
- **FUN_0061fae0**: no lvltypes table is fatal (line 0x410). It allocates
  0x1000 bytes a row (LvlTbls.cpp line 0x413) into 0x96ca1c and clears them. For
  each row, each of its names in turn: a name that is exactly `0` ends the row
  (it is a stop, not a skip as the row above this section says); any other name,
  an empty one included, gets FUN_00604a40(the row's 0x1000 block, the name),
  but only when the game is the expansion or the row's flag (+0x784) is 0.
  Negative row counts are not run (a 4 GB allocation).

| Oracle | Functions |
|---|---|
| `datatbls_finish.py` | `FUN_006118b0`, `00611bd0`, `00611c70`, `00611ee0`, `00611f40`, `00611fa0`, `00611fe0`, `00612030`, `00613d30`, `00617c30`, `00618c90`, `00619140`, `0061e520`, `0061fae0` |

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_006121f0` | writes a compiled table to DATA\GLOBAL\EXCEL\<name>.bin (the -txt compile step), only caller CompileTxt FUN_006122f0 | reads the tables into its own containers (components/txt, gamedata_load): no loader to match |
| `FUN_00633ed0`, `FUN_006412f0`, `FUN_006414b0`, `FUN_00641500`, `FUN_00646140`, `FUN_0065b480`, `FUN_0065b500`, `FUN_0065b570`, `FUN_0065b5e0`, `FUN_0065b620`, `FUN_00664ab0` | a loaded table's row n, row count or address, with a bounds check: no rule | reads the tables into its own containers (components/txt, gamedata_load): no loader to match |
| `FUN_00650eb0`, `FUN_006617b0`, `FUN_00668510` | a table code padded with spaces to four characters; d2d keeps codes trimmed | reads the tables into its own containers (components/txt, gamedata_load): no loader to match |
| `FUN_00651040`, `FUN_006619a0`, `FUN_006685c0`, `FUN_00669080`, `FUN_006690b0` | loader steps: monster type nesting depths, a calc column compiled into the code buffer, cubemain.txt's input and output columns split | reads the tables into its own containers (components/txt, gamedata_load): no loader to match |
| `FUN_00663750` | the next Hireling row of an Id, or holding a name string (+0x114..+0x116), of Version 0 (classic) or 100, and its Act - 1: d2d walks rules.hirelings | reads the tables into its own containers (components/txt, gamedata_load): no loader to match |
