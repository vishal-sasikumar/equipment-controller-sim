#pragma once

namespace equipment {

// A point in the robot's workspace, in millimetres.
struct Position {
  double x = 0.0;
  double y = 0.0;
  double z = 0.0;
};

inline bool operator==(const Position& a, const Position& b) {
  return a.x == b.x && a.y == b.y && a.z == b.z;
}

// Hardware abstraction layer: the interface every robot driver implements.
//
// home() and move_to() block until motion ends, and only one of them may run at
// a time. Every other method must be safe to call from another thread while
// motion is in progress.
class RobotDriver {
 public:
  virtual ~RobotDriver() = default;
  RobotDriver(const RobotDriver&) = delete;
  RobotDriver& operator=(const RobotDriver&) = delete;

  virtual Position position() const = 0;
  virtual bool is_homed() const = 0;

  // Moves to the origin and establishes the position reference.
  // Throws MotionAbortedError if the robot is stopped.
  virtual void home() = 0;

  // Moves in a straight line to the target.
  // Throws NotHomedError, OutOfRangeError or MotionAbortedError.
  virtual void move_to(const Position& target) = 0;

  // Holds position until resume() or stop(). Homing is kept.
  virtual void pause() = 0;
  virtual void resume() = 0;

  // Stops motion and refuses new motion until reset() is called. The position
  // reference is lost, so the robot must be homed again.
  virtual void stop() = 0;

  // Clears a stop or a pause. Does not move or home the robot.
  virtual void reset() = 0;

 protected:
  RobotDriver() = default;
};

}  // namespace equipment
