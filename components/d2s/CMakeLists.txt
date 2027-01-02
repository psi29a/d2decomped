# SPDX-License-Identifier: GPL-3.0-or-later
# Header-only D2 character-save (.d2s) header parser.
add_library(d2s STATIC d2s.cpp d2s_items.cpp hotkey.cpp)
target_include_directories(d2s PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(d2s PUBLIC txt)
target_compile_features(d2s PUBLIC cxx_std_${CMAKE_CXX_STANDARD})
