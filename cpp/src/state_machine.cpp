#include "equipment/state_machine.hpp"

#include <string>

#include "equipment/errors.hpp"

namespace equipment {

const char* to_string(State state) {
  switch (state) {
    case State::idle: return "idle";
    case State::homing: return "homing";
    case State::moving: return "moving";
    case State::paused: return "paused";
    case State::error: return "error";
    case State::recovering: return "recovering";
  }
  return "unknown";
}

bool is_allowed(State from, State to) {
  switch (from) {
    case State::idle:
      return to == State::homing || to == State::moving;
    case State::homing:
    case State::moving:
      return to == State::idle || to == State::paused || to == State::error;
    case State::paused:
      return to == State::homing || to == State::moving || to == State::error;
    case State::error:
      return to == State::recovering;
    case State::recovering:
      return to == State::idle || to == State::error;
  }
  return false;
}

State StateMachine::state() const {
  const std::lock_guard<std::mutex> lock(mutex_);
  return state_;
}

void StateMachine::transition_to(State next) {
  const std::lock_guard<std::mutex> lock(mutex_);
  if (!is_allowed(state_, next)) {
    throw InvalidTransitionError(std::string("cannot go from ") + to_string(state_) +
                                 " to " + to_string(next));
  }
  state_ = next;
}

}  // namespace equipment
