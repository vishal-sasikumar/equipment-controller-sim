#pragma once

#include <chrono>
#include <functional>
#include <mutex>

#include "equipment/robot_driver.hpp"

namespace equipment {

using Seconds = std::chrono::duration<double>;

// A simulated robot. It moves in straight lines at constant speed and controls
// no hardware.
class SimulatedRobot final : public RobotDriver {
 public:
  struct Config {
    double speed_mm_s = 200.0;
    Seconds tick{0.02};
    Position limits{300.0, 300.0, 100.0};
    Position start{50.0, 50.0, 20.0};
    // Replaced in tests so that motion takes no real time. Empty means a real sleep.
    std::function<void(Seconds)> sleep;
  };

  SimulatedRobot() : SimulatedRobot(Config{}) {}
  // Throws std::invalid_argument unless the speed and tick are positive.
  explicit SimulatedRobot(Config config);

  Position position() const override;
  bool is_homed() const override;
  void home() override;
  void move_to(const Position& target) override;
  void pause() override;
  void resume() override;
  void stop() override;
  void reset() override;

 private:
  void travel(const Position& target);
  void tick_once(Seconds duration, const Position& moved_to);
  void check_in_range(const Position& target) const;
  void throw_if_stopped() const;  // the caller must hold mutex_

  const Config config_;

  mutable std::mutex mutex_;  // guards the members below
  Position position_;
  bool homed_ = false;
  bool paused_ = false;
  bool stopped_ = false;
};

}  // namespace equipment
