#include "equipment/simulated_robot.hpp"

#include <cmath>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>

#include "equipment/errors.hpp"

namespace equipment {
namespace {

constexpr Position kHome{0.0, 0.0, 0.0};

SimulatedRobot::Config checked(SimulatedRobot::Config config) {
  // Written this way round so that NaN is refused too.
  if (!(config.speed_mm_s > 0.0 && config.tick.count() > 0.0)) {
    throw std::invalid_argument("speed and tick must be positive");
  }
  if (!config.sleep) {
    config.sleep = [](Seconds duration) { std::this_thread::sleep_for(duration); };
  }
  return config;
}

void check_axis(const char* axis, double value, double limit) {
  if (!(value >= 0.0 && value <= limit)) {
    throw OutOfRangeError(std::string(axis) + "=" + std::to_string(value) +
                          " is outside 0 to " + std::to_string(limit) + " mm");
  }
}

}  // namespace

SimulatedRobot::SimulatedRobot(Config config)
    : config_(checked(std::move(config))), position_(config_.start) {}

Position SimulatedRobot::position() const {
  const std::lock_guard<std::mutex> lock(mutex_);
  return position_;
}

bool SimulatedRobot::is_homed() const {
  const std::lock_guard<std::mutex> lock(mutex_);
  return homed_;
}

void SimulatedRobot::home() {
  {
    const std::lock_guard<std::mutex> lock(mutex_);
    throw_if_stopped();
    homed_ = false;
  }
  travel(kHome);
  const std::lock_guard<std::mutex> lock(mutex_);
  throw_if_stopped();  // a stop may arrive after the last tick; it must still win
  homed_ = true;
}

void SimulatedRobot::move_to(const Position& target) {
  {
    const std::lock_guard<std::mutex> lock(mutex_);
    throw_if_stopped();
    if (!homed_) {
      throw NotHomedError("home the robot before moving it");
    }
  }
  check_in_range(target);
  travel(target);
}

void SimulatedRobot::pause() {
  const std::lock_guard<std::mutex> lock(mutex_);
  paused_ = true;
}

void SimulatedRobot::resume() {
  const std::lock_guard<std::mutex> lock(mutex_);
  paused_ = false;
}

void SimulatedRobot::stop() {
  const std::lock_guard<std::mutex> lock(mutex_);
  stopped_ = true;
  paused_ = false;
  homed_ = false;
}

void SimulatedRobot::reset() {
  const std::lock_guard<std::mutex> lock(mutex_);
  stopped_ = false;
  paused_ = false;
}

void SimulatedRobot::travel(const Position& target) {
  const Position start = position();
  const double dx = target.x - start.x;
  const double dy = target.y - start.y;
  const double dz = target.z - start.z;
  const Seconds duration{std::hypot(dx, dy, dz) / config_.speed_mm_s};
  const double ticks = std::ceil(duration / config_.tick);

  for (double i = 1.0; i <= ticks; i += 1.0) {
    const double done = i / ticks;
    const Position point{start.x + dx * done, start.y + dy * done, start.z + dz * done};
    // Land exactly on the target, without rounding error.
    tick_once(duration / ticks, i == ticks ? target : point);
  }
}

// Lets one tick pass, then updates the position unless paused or stopped.
void SimulatedRobot::tick_once(Seconds duration, const Position& moved_to) {
  config_.sleep(duration);
  while (true) {
    {
      const std::lock_guard<std::mutex> lock(mutex_);
      throw_if_stopped();
      if (!paused_) {
        position_ = moved_to;
        return;
      }
    }
    config_.sleep(config_.tick);
  }
}

void SimulatedRobot::check_in_range(const Position& target) const {
  check_axis("x", target.x, config_.limits.x);
  check_axis("y", target.y, config_.limits.y);
  check_axis("z", target.z, config_.limits.z);
}

void SimulatedRobot::throw_if_stopped() const {
  if (stopped_) {
    throw MotionAbortedError("robot is stopped; reset it first");
  }
}

}  // namespace equipment
