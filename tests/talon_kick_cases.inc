// game.exe's FUN_005d5880 on row 255 (tools/emu/talon_kick.py inc 40 1).
constexpr int kPar1 = 5, kPar2 = 7, kRowSrcDam = 0;
// { level, the record's ED, the stored SrcDam }
constexpr KickCase kKickCases[] = {
    { 1, 5, 128 },
    { 2, 12, 128 },
    { 20, 138, 128 },
    { 25, 173, 128 },
    { 60, 418, 128 },
};
