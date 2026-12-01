cmake_minimum_required(VERSION 3.16)
project(BreathGuard LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)
add_compile_options(-Wall -Wextra -Wpedantic -Werror -O2 -ffp-contract=off)

if(CMAKE_SYSTEM_NAME STREQUAL "QNX")
    add_compile_definitions(_QNX_SOURCE)
else()
    set(host_platform core/src/platform_posix.c)
endif()

add_library(bg_core STATIC core/src/bg_lung.c core/src/bg_ctrl.c core/src/bg_nn.c
    core/src/bg_queue.c core/src/bg_exchange.c core/src/platform_qnx.c ${host_platform})
target_include_directories(bg_core PUBLIC core/include)
target_link_libraries(bg_core PUBLIC m)
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    target_link_libraries(bg_core PUBLIC rt)
endif()

add_executable(bg_sim_cli core/src/bg_sim_cli.c)
target_link_libraries(bg_sim_cli PRIVATE bg_core)
add_executable(bg_rt_demo core/src/bg_rt_demo.c)
target_link_libraries(bg_rt_demo PRIVATE bg_core)

add_executable(bg_nn_bench tests/bg_nn_bench.c)
target_link_libraries(bg_nn_bench PRIVATE bg_core)

enable_testing()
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

find_package(Threads REQUIRED)
add_executable(bg_live_demo core/src/bg_live_demo.c)
target_link_libraries(bg_live_demo PRIVATE bg_core Threads::Threads)
if(CMAKE_SYSTEM_NAME STREQUAL "QNX")
    target_link_libraries(bg_live_demo PRIVATE socket)
endif()
option(BG_LIVE_USE_STUDENT "Use the exported student model in bg_live_demo when available" ON)
if(student_export AND BG_LIVE_USE_STUDENT)
    target_compile_definitions(bg_live_demo PRIVATE BG_HAVE_STUDENT)
    target_include_directories(bg_live_demo PRIVATE colab/export)
endif()

add_executable(lungd qnx/lungd/lungd.c qnx/lungd/plant.c)
target_link_libraries(lungd PRIVATE bg_core Threads::Threads)
add_executable(ctrl qnx/ctrl/ctrl.c qnx/ctrl/peer.c)
target_link_libraries(ctrl PRIVATE bg_core)
add_executable(supervisor qnx/supervisor/supervisor.c)
target_link_libraries(supervisor PRIVATE bg_core)

add_executable(test_lungd_smoke tests/test_lungd_smoke.c qnx/lungd/plant.c)
target_include_directories(test_lungd_smoke PRIVATE qnx/lungd)
target_link_libraries(test_lungd_smoke PRIVATE bg_core)
add_test(NAME lungd_smoke COMMAND test_lungd_smoke)
add_executable(test_boundary_parity tests/test_boundary_parity.c qnx/lungd/plant.c qnx/ctrl/peer.c)
target_include_directories(test_boundary_parity PRIVATE qnx/lungd qnx/ctrl)
target_link_libraries(test_boundary_parity PRIVATE bg_core)
add_test(NAME boundary_parity COMMAND test_boundary_parity)

add_executable(supervisor_worker tests/supervisor_worker.c)
target_include_directories(supervisor_worker PRIVATE qnx/supervisor)
add_test(NAME supervisor_restart COMMAND sh "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_supervisor.sh"
    $<TARGET_FILE:supervisor> $<TARGET_FILE:supervisor_worker>)
add_test(NAME supervisor_backup COMMAND sh "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_supervisor_backup.sh"
    $<TARGET_FILE:supervisor> $<TARGET_FILE:supervisor_worker>)
set_tests_properties(lungd_smoke supervisor_restart supervisor_backup PROPERTIES TIMEOUT 10)

if(student_export)
    add_executable(aid qnx/aid/aid.c)
    target_include_directories(aid PRIVATE colab/export qnx/supervisor)
    target_link_libraries(aid PRIVATE bg_core)
    add_test(NAME aid_supervised COMMAND sh "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_aid.sh"
        $<TARGET_FILE:supervisor> $<TARGET_FILE:aid>)
    set_tests_properties(aid_supervised PROPERTIES TIMEOUT 10)
endif()
