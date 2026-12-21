#include "equipment/simulated_robot.hpp"

#include <gtest/gtest.h>

#include <atomic>
#include <functional>
#include <future>
#include <limits>
#include <stdexcept>
#include <thread>
#include <type_traits>
#include <vector>

#include "equipment/errors.hpp"

using namespace equipment;

namespace {

static_assert(std::is_abstract_v<RobotDriver>);
static_assert(!std::is_copy_constructible_v<SimulatedRobot>);

// A robot at 100 mm/s with 0.1 s ticks, where time is counted, not waited for.
class SimulatedRobotTest : public ::testing::Test {
 protected:
  SimulatedRobot::Config config() {
    SimulatedRobot::Config c;
    c.speed_mm_s = 100.0;
    c.tick = Seconds{0.1};
    c.sleep = [this](Seconds duration) {
      elapsed += duration.count();
      ++ticks;
      if (on_tick) on_tick(ticks);
    };
    return c;
  }

  void home() {
    robot.home();
    elapsed = 0.0;
    ticks = 0;
  }

  double elapsed = 0.0;
  int ticks = 0;
  std::function<void(int)> on_tick;
  SimulatedRobot robot{config()};
};

TEST_F(SimulatedRobotTest, HomingGoesToOriginAndSetsReference) {
  EXPECT_FALSE(robot.is_homed());
  robot.home();
  EXPECT_EQ(robot.position(), (Position{0, 0, 0}));
  EXPECT_TRUE(robot.is_homed());
}

TEST_F(SimulatedRobotTest, MoveBeforeHomingIsRejected) {
  const Position before = robot.position();
  EXPECT_THROW(robot.move_to({10, 10, 10}), NotHomedError);
  EXPECT_EQ(robot.position(), before);
}

TEST_F(SimulatedRobotTest, MoveReachesTargetInExpectedTime) {
  home();
  robot.move_to({30, 40, 0});  // 50 mm at 100 mm/s
  EXPECT_EQ(robot.position(), (Position{30, 40, 0}));
  EXPECT_NEAR(elapsed, 0.5, 1e-9);
}

TEST_F(SimulatedRobotTest, MoveToCurrentPositionTakesNoTime) {
  home();
  robot.move_to({0, 0, 0});
  EXPECT_EQ(ticks, 0);
}

TEST_F(SimulatedRobotTest, TargetOutsideWorkspaceIsRejected) {
  home();
  const double nan = std::numeric_limits<double>::quiet_NaN();
  const double inf = std::numeric_limits<double>::infinity();
  const std::vector<Position> targets = {{-1, 0, 0},  {301, 0, 0}, {0, 301, 0},
                                         {0, 0, 101}, {nan, 0, 0}, {0, inf, 0}};
  for (const Position& target : targets) {
    EXPECT_THROW(robot.move_to(target), OutOfRangeError);
  }
  EXPECT_EQ(robot.position(), (Position{0, 0, 0}));
  EXPECT_TRUE(robot.is_homed());
}

TEST_F(SimulatedRobotTest, StopInterruptsMovePartway) {
  home();
  on_tick = [this](int tick) {
    if (tick == 3) robot.stop();
  };
  EXPECT_THROW(robot.move_to({100, 0, 0}), MotionAbortedError);
  EXPECT_NEAR(robot.position().x, 20.0, 1e-9);  // only two ticks completed
  EXPECT_FALSE(robot.is_homed());
}

TEST_F(SimulatedRobotTest, StoppedRobotNeedsResetThenHoming) {
  home();
  robot.stop();
  EXPECT_THROW(robot.move_to({10, 0, 0}), MotionAbortedError);
  EXPECT_THROW(robot.home(), MotionAbortedError);
  robot.reset();
  EXPECT_THROW(robot.move_to({10, 0, 0}), NotHomedError);
  robot.home();
  robot.move_to({10, 0, 0});
  EXPECT_EQ(robot.position(), (Position{10, 0, 0}));
}

TEST_F(SimulatedRobotTest, PauseHoldsPositionAndResumeReachesTarget) {
  home();
  std::vector<double> seen;
  on_tick = [&](int tick) {
    if (tick == 3) robot.pause();
    if (tick == 4 || tick == 8) seen.push_back(robot.position().x);
    if (tick == 8) robot.resume();
  };
  robot.move_to({50, 0, 0});  // normally 5 ticks
  ASSERT_EQ(seen.size(), 2u);
  EXPECT_NEAR(seen[0], 20.0, 1e-9);
  EXPECT_NEAR(seen[1], 20.0, 1e-9);
  EXPECT_EQ(robot.position(), (Position{50, 0, 0}));
  EXPECT_EQ(ticks, 10);
}

TEST_F(SimulatedRobotTest, StopEndsAPause) {
  home();
  on_tick = [this](int tick) {
    if (tick == 2) robot.pause();
    if (tick == 5) robot.stop();
  };
  EXPECT_THROW(robot.move_to({50, 0, 0}), MotionAbortedError);
  on_tick = nullptr;
  robot.reset();
  robot.home();  // the pause does not carry over
  EXPECT_TRUE(robot.is_homed());
}

TEST_F(SimulatedRobotTest, InvalidSettingsAreRejected) {
  for (const double bad : {0.0, -1.0, std::numeric_limits<double>::quiet_NaN()}) {
    auto speed = config();
    speed.speed_mm_s = bad;
    EXPECT_THROW(SimulatedRobot{speed}, std::invalid_argument);
    auto tick = config();
    tick.tick = Seconds{bad};
    EXPECT_THROW(SimulatedRobot{tick}, std::invalid_argument);
  }
}

// Uses real threads. Building with ENABLE_TSAN checks it for data races.
TEST(SimulatedRobotThreads, StopFromAnotherThreadWhileOthersRead) {
  std::promise<void> moving;
  int sleeps = 0;  // used only by the motion thread
  SimulatedRobot::Config config;
  config.speed_mm_s = 1.0;  // homing would take over a minute
  config.tick = Seconds{0.001};
  config.sleep = [&](Seconds duration) {
    if (++sleeps == 20) moving.set_value();  // let it move for a while first
    std::this_thread::sleep_for(duration);
  };
  SimulatedRobot robot{config};

  auto motion = std::async(std::launch::async, [&] { robot.home(); });
  std::atomic<bool> done{false};
  std::thread reader([&] {
    while (!done) {
      robot.position();
      robot.is_homed();
      std::this_thread::yield();
    }
  });

  moving.get_future().wait();
  robot.pause();
  robot.resume();
  robot.stop();

  EXPECT_THROW(motion.get(), MotionAbortedError);
  done = true;
  reader.join();
  EXPECT_LT(robot.position().x, 50.0);  // it had started moving
  EXPECT_FALSE(robot.is_homed());
}

}  // namespace
