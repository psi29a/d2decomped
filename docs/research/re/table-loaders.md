# The two table loaders: LoadTxt and CompileTxt

Traced from game.exe 1.14d and run in the emulator: `tools/emu/txt_loaders.py`
(46 cases; the real splitter `FUN_006bd640` runs inside, see `excel.md`). The
file readers, `StoreDataTables`, the column parser and the allocator are
hooked, so this checks the loaders' own steps, not the column parsing. d2d
reads the `.txt` itself (`components/txt/txt.hpp`), so nothing here changes
d2d.

Both do the same: read the file, split it, allocate `rows * record size`,
zero it, call the column parser `FUN_006bd780` (pool-less: bin struct, column
list, out, rows, record size), free the split struct, store the row count at
`*rows` when that pointer is not null.

## LoadTxt (`FUN_00504430`, `.\Src\D2Comp.cpp`, stdcall pool, name, columns, &rows, record size)

| Flag `0x72ef2c` | What it does |
|---|---|
| 0 (the .txt) | `leveldefs` (any case, `_stricmp`) is read as `levels`; `FUN_005043e0` reads `<name>.txt`; a miss halts at line 0x9e3; records allocated at line 0x9fa |
| 1 (the .bin) | `DATA\GLOBAL\EXCEL\<name>.bin` through `FUN_00517079` (line 0x958); **the name is not mapped, so `leveldefs.bin`**; the first dword is the row count and the records follow it; nothing is parsed or copied |

## CompileTxt (`FUN_006122f0`, `.\DATATBLS\DataTbls.cpp`, same arguments)

Two flags: `0x96c8b4` (compile the .txt) and `0x744308` (read the .bin).
`-txt` sets the first (switches.md "-direct and -txt"); the second is 1 in
the image and never written, so 1.14d always reads the .bin.

1. With the compile flag: read `<name>.txt` through `FUN_00612280` (`leveldefs`
   is `levels`; lines 0x8b9 / 0x8c0; a miss halts at 0x8c2), parse it
   (alloc line 0x8c9), call `StoreDataTables` (`FUN_006121f0`) with
   `<name>.bin`, the records, their byte size and the row count, and free the
   records (0x8d6). **The cache is written under the unmapped name**
   (`leveldefs.bin`), and the table is split and parsed once for the cache.
2. Then load the table for use: with the bin flag, `<name>.bin` (line 0x8de,
   unmapped), count first; without it, the `.txt` again (0x8e2 mapped /
   0x8e4), **split and parsed a second time** (alloc line 0x904). A miss
   halts at 0x8e7.

## A table with a header and no data row

`FUN_006bd640` returns 0 (it frees what it made, `excel.md`) and both loaders
pass that to `FUN_006bcde0`, which reads the row count at +8: a read of address
8, an access violation in the original.
I did not check whether any shipped table is that short. d2d's `txt::Table` reads such a file as an empty table.

## Columns a table lacks

A loader's column list (`tools/emu/txt_fields.py`) can name a column the
shipped `.txt` doesn't have. The compile (`FUN_006122f0`) then leaves the
record's field 0, and the shipped `.bin` holds 0 there, so game.exe reads
the column as blank. weapons, armor and misc share one list
(`FUN_006315d0`), so each is asked for the others' columns: armor for
`reqdex`, misc for `wclass`. Levels' list (`FUN_0061c540`) has 25 monster
slots (`mon1`..`mon25` and the `nmon`, `umon` sets), where 1.14d's
Levels.txt has 10. MagicSuffix and AutoMagic go through MagicPrefix's
list (`FUN_00633730`), with `etype4`, `etype5` and `classspecific`.
`components/game/gamedata/blank_columns.inc` lists every such column
d2d reads. Re-check: `cd tools/emu && uv run python blank_columns.py`
checks that each list names its column, the `.txt` lacks it, and the
`.bin` holds 0 in its field in every record.

d2d's loader warns on a column it reads by name that the table lacks
(`txt::ColumnAudit`, `GameData::missed_columns`) unless it's on that
list. That catches a misspelt name in d2d, and a mod whose table drops a
column. `tests/game/test_table_columns.cpp` checks that 1.14d's tables
give no warning.

One of them is a misspelling in the shipped tables: the list's
`HraltiMagicLvl` (`0x6e9438`, record `+0x190`) is `HratliMagicLvl` in
weapons.txt and armor.txt. Their `.bin` holds 0 there, so Hratli's magic
weapons and armor get a MagicLvl of 0 (bugs.md 151). misc.txt
spells it as the list does.

## Reading a `.bin` back

1.14d reads every compiled table from its `.bin` (`CompileTxt`'s read path),
so a `.bin` is only the record array: a row-count dword, then the rows, laid
out by the table's column list. `tools/emu/bin_columns.py` boots the table
load (`FUN_00619300`) with `CompileTxt` (`0x6122f0`) hooked and takes each
call's name, column list and record size: 73 tables. The column list's
entries are 0x14 bytes: name, type, size (a string's length, a bit's number),
record offset, link.

**The types** (`FUN_006bd780`, the column parser; the class is the byte at
`0x6be0d7 + type`):

| Types | Class | In the record |
|---|---|---|
| 1 | 0 | the text, at most `size` characters; a shorter one ends with a NUL |
| 2 / 8, 3, 4 / 6, 5 | 1 | the number as a dword, word or byte; type 5 only when the cell isn't empty |
| 0x1a | 1 | bit `size` of the dword: set when the number isn't 0 |
| 9 | 2 | a four-character code, blanks as spaces |
| 0xb, 0xd, 0xf | 4 | a code looked up in the `link` (`FUN_006bd130`): its row as a dword, byte or word |
| 0x13, 0x14, 0x15 | 5 | a name looked up in the `link` (`FUN_006bd3c0`): its row as a dword, word or byte |
| 0x16 | 6 | what the `link` function makes of the text, as a word |
| 0x17, 0x19 | 7 | whatever the `link` function stores: it gets the text, the field, the row and the column. 0x19 is a calc, compiled into the table's code buffer, its offset in the field, but for `FUN_006336a0`'s (the affix and unique tables' `par` columns): a number, else the row of a skill, montype or state of that name, else 0 |
| 0xa, 0xc, 0xe, 0x10, 0x11, 0x12 | 3 (skipped; read in a first pass) | the row's key, added to the `link` (`FUN_006bd230` codes, `FUN_006bd500` / `FUN_006bd5a0` names); nothing in the record unless its offset says so (weapons, armor and misc keep `code` at +0x80) |

**Links.** A link's rows count up as keys are added (excel.md), so a stored
row is the key's place in the order the link took them: its table's row,
but for the item link, which takes weapons, then armor, then misc (an armor
key's row counts the weapons before it); a link that looks a name up before
adding it (`FUN_006bd5a0`), where a name seen before takes no row
(`FUN_006bd500` counts a repeat); and the treasure class link, whose
unnamed first class and auto classes come before TreasureClassEx's rows. In `.bin` mode the name links stay empty
(Skills' `0x96c7cc`, Missiles' `0x96c798`: count 0 after the load): nothing
reads a name back. The key's table, from the lists that add to each link
(`FUN_00612750` for the small ones, which runs only when compiling the
`.txt`):

| Link | Keys |
|---|---|
| `0x96bcb0`, `0x96bc34`, `0x96bc3c`, `0x96bc44`, `0x96bc4c`, `0x96bc54`, `0x96c5e4`, `0x96bce8`, `0x96bc5c`, `0x96bc64`, `0x96c6d0`, `0x96bc6c`, `0x96bc8c` | `code` of compcode, playerclass, bodylocs, storepage, elemtypes, hitclass, colors, hiredesc, monmode, plrmode, monplace, skillcalc, misscalc |
| `0x96bcbc`, `0x96bca0`, `0x96bca8` | monai `AI`, skills `skill`, events `event` |
| `0x96bcc4` | weapons, armor, misc `code`, one count through the three in that order |
| `0x96c824` | itemtypes `code` |
| the seventeen name links | their table's own key column (properties `code`, states `state`, monstats `Id`, missiles `Missile`, ...) |
| `0x96bdc8` | sounds (MonsterTbls.cpp line 0xc99) |
| `0x96c5e8` | treasure class names (MonsterTbls.cpp line 0x60e): `FUN_006541c0`'s unnamed class and auto classes (`<code>N` for N = 3, 6 .. 96 of each ItemTypes row with TreasureClass), then each TreasureClassEx row (`FUN_00653f90` through `FUN_006bd500`, a repeat counted) |
| Skills' `skilldesc`, `summon`, `range` | stack links of `FUN_00613f80`: skilldesc, monstats `Id`, and `none`, `h2h`, `rng`, `both`, `loc` added in that order (line 0x51f) |

**What a `.bin` doesn't keep.** A key column added by name (type 0x11, 0x12)
has no field: skill, missile, state, stat and monster names are not in the
records, only the rows that point at them. Reading a `.bin` back needs the
names from somewhere else: the `.txt`, or a stand-in per row.

**Calcs.** A calc field is an offset into its table's code buffer, written
and read back as a `.bin` of its own by `FUN_00613e90` (EDX the name): Skills'
`skillscode` (`0x96bc70`) and `skilldesccode` (`0x96bc7c`), the items'
`itemscode` (`0x96bcc8`), Missiles' `misscode` (`0x96bc90`). They come with
the 1.14d patch. The bytecode is the calc VM's (skills.md "The calc
language"); `txtbin::read` gives a calc as `#` and its bytes, up to the op
the VM ends at (`FUN_006c0bc0`'s jump table at `0x6c1164`: an operand of an
unsigned byte, a signed word or a dword, a constant of a signed byte, a
signed word or a dword; 0, 2 and 3 end it), which `rules::compile_calc`
decodes. Missiles' operands are misscalc.txt's (`FUN_00661880`), written
`#m`: d2d compiles Missiles.txt's calc text by skillcalc.txt's names, so
each goes to the skillcalc operand of its code. `DmgCalc1` is the
exception: d2d keeps it as a misscalc row (its loader decodes it with
misscalc's names on both sides).

## Where a `.bin` differs from its `.txt`

`txtbin::read` reads a `.bin` back over its `.txt` (the names come from the
`.txt`, as the `.bin` has none). `test_bin_tables` reads each of the 73
tables back, as a loader then reads it, and compares it with its `.txt`
(2026-12-09: 952,200 cells of the columns game.exe's lists read, among them
Armor's repeated `mindam` and `maxdam`, whose cells come from the `.txt`, not
the `.bin`; 27,677 calcs, Missiles' `DmgCalc1` among them compared as its
operand's row, and 1,510 CubeMain inputs and outputs compiled and compared;
the columns no list reads come from the `.txt` and aren't counted; the
counts are its last line, `ctest --test-dir build -R '^test_bin_tables$' -V`
with the game data). They agree, but where game.exe's
own parse made something else of the `.txt`, which is what the game then
uses, and d2d too, reading the `.bin` (with `--txt`, the `.txt`'s):

| Cells | The `.txt` | The `.bin` |
|---|---|---|
| Missiles row 568 `pclthitfunc`, `psrvhitfunc` | `*16`, `*12` | 64952, 64948: class 1 takes every character as a digit (`'*' - '0'` is -6) |
| Skills `scroll` (1), Misc `tmogmin`, `tmogmax` (3 each) | a blank | set; 240: a space is a digit of -16 |
| Misc `rarity` (7) | past 255 (row 37: 999) | the low byte (231) |
| MagicPrefix `itype1` (9) | longer than four (row 412: `staff`) | its first four, linked (`staf`) |
| UniqueItems `prop6`..`prop10` (13), MonEquip `monster` (1) | `*enr`, `*end*  do not remove`, ... | no link (-1) |
| Objects `token` (1) | `NU0` | `NU`: a string of 3 with its NUL |
| MonStats `namestr` row 707 | `Lilith` | 0x1506 (key `dummy`), `FUN_006117b0`'s answer for a key it doesn't find, though 1.14d's patchstring has `Lilith` |

**Function columns read back** (`txtbin::read`): `FUN_006117b0`'s string id
as its key (`FUN_00524d30` looks a key up in patchstring, + 10000, then
expansionstring, + 20000, then string; none or empty gives 0x1506);
`FUN_006336a0`'s number or row; MonStats' `Sk<n>mode` (`FUN_00651150`: a
used skill's mode, its monmode row at +0x180 + n, or 14 and its monseq row
at +0x188 + 2n); MonStats2's component lists (`d2d_monstats2_components`:
up to 12 compcode rows at +0x26 + 12n, their count at +0x15 + n; an empty
item ends the list); MonPreset's `Place` (`FUN_00659990`: kind at +1, 2 a
superunique, 1 a monster, 0 a monplace row, the row at +2); CubeMain's
inputs and outputs (`d2d_cube_compile_cube_input` / `_output`, laid out as
cube.md "The rows" gives them) as words d2d's `compile_cube_input` /
`compile_cube_output` read the same.

A table names a column twice in its header (Armor's `mindam` and `maxdam`):
the field goes to the first, the repeat reads nothing (`FUN_006bce20`).

## Not traced

`FUN_006bd780`, the column parser (it consumes the column lists
`tools/emu/txt_fields.py` decodes), and `FUN_00612280` / `FUN_005043e0` (the
file readers). `StoreDataTables` (`FUN_006121f0`) writes
`DATA\GLOBAL\EXCEL\<name>` with `fopen` "wb" under the working folder:
the row count's dword, then the records; a failed open writes nothing.

Re-check: `cd tools/emu && uv run python txt_loaders.py`.

The per-table loaders, unloaders and getters built on these two are in
[datatbls.md](datatbls.md).
