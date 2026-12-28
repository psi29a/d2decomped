// game.exe's FUN_005d6170 (tools/emu/trap_do.py inc 60 1), a player out of town:
// { skill level, class in MonStats, traps made, the level-up's bonus level }
constexpr TrapCase kTrapCases[] = {
    { 1, 0, 0, 0 },
    { 1, 1, 1, 1 },
    { 20, 0, 0, 0 },
    { 20, 1, 1, 20 },
    { 25, 0, 0, 0 },
    { 25, 1, 1, 25 },
    { 60, 0, 0, 0 },
    { 60, 1, 1, 60 },
};
