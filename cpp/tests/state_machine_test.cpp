#include "equipment/state_machine.hpp"

#include <gtest/gtest.h>

#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include "equipment/errors.hpp"

using equipment::InvalidTransitionError;
using equipment::State;
using equipment::StateMachine;

namespace {

// Written out separately from the code, so a wrong edit there fails here.
const std::set<std::pair<State, State>> kAllowed = {
    {State::idle, State::homing},      {State::idle, State::moving},
    {State::homing, State::idle},      {State::homing, State::paused},
    {State::homing, State::error},     {State::moving, State::idle},
    {State::moving, State::paused},    {State::moving, State::error},
    {State::paused, State::homing},    {State::paused, State::moving},
    {State::paused, State::error},     {State::error, State::recovering},
    {State::recovering, State::idle},  {State::recovering, State::error},
};

const std::map<State, std::vector<State>> kPathTo = {
    {State::idle, {}},
    {State::homing, {State::homing}},
    {State::moving, {State::moving}},
    {State::paused, {State::moving, State::paused}},
    {State::error, {State::moving, State::error}},
    {State::recovering, {State::moving, State::error, State::recovering}},
};

TEST(StateMachine, StartsIdle) { EXPECT_EQ(StateMachine{}.state(), State::idle); }

TEST(StateMachine, EveryPairOfStates) {
  for (const auto& [from, path] : kPathTo) {
    for (const auto& [to, unused] : kPathTo) {
      SCOPED_TRACE(std::string(to_string(from)) + " to " + to_string(to));
      StateMachine machine;
      for (const State step : path) {
        machine.transition_to(step);
      }
      if (kAllowed.count({from, to}) > 0) {
        machine.transition_to(to);
        EXPECT_EQ(machine.state(), to);
      } else {
        EXPECT_THROW(machine.transition_to(to), InvalidTransitionError);
        EXPECT_EQ(machine.state(), from);
      }
    }
  }
}

}  // namespace
