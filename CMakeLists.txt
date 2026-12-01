cmake_minimum_required(VERSION 3.16)
project(BreathGuard LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)
add_compile_options(-Wall -Wextra -Werror -O2 -ffp-contract=off)

add_library(bg_core STATIC core/src/bg_lung.c core/src/bg_ctrl.c core/src/platform_posix.c)
target_include_directories(bg_core PUBLIC core/include)
target_link_libraries(bg_core PUBLIC m)

add_executable(bg_sim_cli core/src/bg_sim_cli.c)
target_link_libraries(bg_sim_cli PRIVATE bg_core)
add_executable(bg_rt_demo core/src/bg_rt_demo.c)
target_link_libraries(bg_rt_demo PRIVATE bg_core)
