# SPDX-License-Identifier: GPL-3.0-or-later
# The D2 string-table (.tbl) parser (header-only), game.exe's second
# UTF-8 reader (unicode.cpp), chat's bytes on the wire (ansi.cpp) and its
# text rules (colour_text.cpp), a player's name on their things (label.cpp).
add_library(tbl STATIC ansi.cpp colour_text.cpp font_map.cpp label.cpp number_text.cpp tbl.cpp text_units.cpp unicode.cpp)
target_include_directories(tbl PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_features(tbl PUBLIC cxx_std_${CMAKE_CXX_STANDARD})
