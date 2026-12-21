#pragma once

#include <stdexcept>

namespace equipment {

// Base class for every error this library throws on purpose.
struct EquipmentError : std::runtime_error {
  using std::runtime_error::runtime_error;
};

// A move was requested before the robot was homed.
struct NotHomedError : EquipmentError {
  using EquipmentError::EquipmentError;
};

// A move target lies outside the robot's workspace.
struct OutOfRangeError : EquipmentError {
  using EquipmentError::EquipmentError;
};

// Motion was interrupted, or refused, because the robot was stopped.
struct MotionAbortedError : EquipmentError {
  using EquipmentError::EquipmentError;
};

// The state machine was asked to make a change that is not allowed.
struct InvalidTransitionError : EquipmentError {
  using EquipmentError::EquipmentError;
};

}  // namespace equipment
