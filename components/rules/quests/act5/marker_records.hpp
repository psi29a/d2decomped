// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

namespace d2d::rules {

// The marker fields owned by a game's quest records, not by any level whose
// rooms happen to contain their preset objects.
struct MarkerRecords {
    bool larzuk_made = false;                         // record 0x1f data +0x15 (FUN_00587840)
};

}  // namespace d2d::rules
