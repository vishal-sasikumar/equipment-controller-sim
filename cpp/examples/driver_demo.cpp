// Homes the simulated robot, then stops a move from another thread and recovers.

#include <chrono>
#include <cstdio>
#include <thread>

#include "equipment/errors.hpp"
#include "equipment/simulated_robot.hpp"
#include "equipment/state_machine.hpp"

using namespace equipment;

int main() {
  SimulatedRobot robot;
  StateMachine machine;

  const auto show = [&](const char* message) {
    const Position p = robot.position();
    std::printf("[%-10s] (%5.1f, %5.1f, %5.1f)  %s\n", to_string(machine.state()), p.x,
                p.y, p.z, message);
  };

  show("powered on");
  machine.transition_to(State::homing);
  robot.home();
  machine.transition_to(State::idle);
  show("homed");

  machine.transition_to(State::moving);
  show("moving, with a stop due in 0.5 s...");
  std::thread stopper([&] {
    std::this_thread::sleep_for(std::chrono::milliseconds(500));
    robot.stop();
  });
  try {
    robot.move_to({300, 300, 100});
    machine.transition_to(State::idle);
  } catch (const MotionAbortedError&) {
    machine.transition_to(State::error);
    show("stopped partway");
  }
  stopper.join();

  if (machine.state() == State::error) {
    machine.transition_to(State::recovering);
    robot.reset();
    machine.transition_to(State::idle);
    show("recovered; the robot must be homed before it can move");
  }
  return 0;
}
