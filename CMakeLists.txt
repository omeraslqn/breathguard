cmake_minimum_required(VERSION 3.16)
project(BreathGuard LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)
add_compile_options(-Wall -Wextra -Werror -O2 -ffp-contract=off)

add_library(bg_core STATIC core/src/bg_lung.c core/src/bg_ctrl.c core/src/bg_nn.c core/src/platform_posix.c)
target_include_directories(bg_core PUBLIC core/include)
target_link_libraries(bg_core PUBLIC m)

add_executable(bg_sim_cli core/src/bg_sim_cli.c)
target_link_libraries(bg_sim_cli PRIVATE bg_core)
add_executable(bg_rt_demo core/src/bg_rt_demo.c)
target_link_libraries(bg_rt_demo PRIVATE bg_core)

add_executable(bg_nn_bench tests/bg_nn_bench.c)
target_link_libraries(bg_nn_bench PRIVATE bg_core)

include(CTest)
if(BUILD_TESTING)
    add_executable(test_nn_fixture tests/test_nn.c)
    target_link_libraries(test_nn_fixture PRIVATE bg_core)
    add_test(NAME nn_fixture COMMAND test_nn_fixture)

    # Reconfigure an existing build when T-007 creates or removes this export.
    file(GLOB student_export CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/colab/export/student_v1.h")
    if(student_export)
        add_executable(test_nn_student tests/test_nn.c)
        target_compile_definitions(test_nn_student PRIVATE BG_NN_STUDENT_EXPORT)
        target_include_directories(test_nn_student PRIVATE colab/export)
        target_link_libraries(test_nn_student PRIVATE bg_core)
        add_test(NAME nn_student COMMAND test_nn_student)
    endif()
endif()
