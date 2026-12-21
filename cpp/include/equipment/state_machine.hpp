#pragma once

#include <mutex>

namespace equipment {

enum class State { idle, homing, moving, paused, error, recovering };

const char* to_string(State state);

bool is_allowed(State from, State to);

// Holds the current state and rejects transitions that are not allowed.
class StateMachine {
 public:
  State state() const;

  // Checks and changes the state as one atomic step.
  // Throws InvalidTransitionError, leaving the state unchanged.
  void transition_to(State next);

 private:
  mutable std::mutex mutex_;
  State state_ = State::idle;
};

}  // namespace equipment
