# SPDX-License-Identifier: GPL-3.0-or-later
add_library(dt1 STATIC dt1.cpp)
target_include_directories(dt1 PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(dt1 PUBLIC picture)
target_compile_features(dt1 PUBLIC cxx_std_${CMAKE_CXX_STANDARD})
