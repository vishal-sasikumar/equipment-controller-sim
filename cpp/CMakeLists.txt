cmake_minimum_required(VERSION 3.24)
project(equipment_sim LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(ENABLE_TSAN "Build with ThreadSanitizer (GCC or Clang)" OFF)
if(ENABLE_TSAN)
  add_compile_options(-fsanitize=thread -g)
  add_link_options(-fsanitize=thread)
endif()

if(MSVC)
  set(WARNINGS /W4)
else()
  set(WARNINGS -Wall -Wextra -Wpedantic)
endif()

find_package(Threads REQUIRED)

add_library(equipment src/simulated_robot.cpp src/state_machine.cpp)
target_include_directories(equipment PUBLIC include)
target_link_libraries(equipment PUBLIC Threads::Threads)
target_compile_options(equipment PRIVATE ${WARNINGS})

add_executable(driver_demo examples/driver_demo.cpp)
target_link_libraries(driver_demo PRIVATE equipment)
target_compile_options(driver_demo PRIVATE ${WARNINGS})

# Tests. GoogleTest is downloaded during configuration.
include(CTest)
if(BUILD_TESTING)
  include(FetchContent)
  FetchContent_Declare(googletest
    GIT_REPOSITORY https://github.com/google/googletest.git
    GIT_TAG v1.17.0
    GIT_SHALLOW TRUE)
  set(gtest_force_shared_crt ON CACHE BOOL "" FORCE)  # needed with MSVC
  set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
  FetchContent_MakeAvailable(googletest)

  add_executable(equipment_tests
    tests/simulated_robot_test.cpp
    tests/state_machine_test.cpp)
  target_link_libraries(equipment_tests PRIVATE equipment GTest::gtest_main)
  target_compile_options(equipment_tests PRIVATE ${WARNINGS})

  include(GoogleTest)
  gtest_discover_tests(equipment_tests)
endif()
