"""Exceptions raised by the controller and robot drivers."""


class EquipmentError(Exception):
    """Base class for every error this package raises on purpose."""


class NotHomedError(EquipmentError):
    """A move was requested before the robot was homed."""


class OutOfRangeError(EquipmentError):
    """A move target lies outside the robot's workspace."""


class MotionAbortedError(EquipmentError):
    """Motion was interrupted, or refused, because the robot was stopped."""


class InvalidTransitionError(EquipmentError):
    """The state machine was asked to make a change that is not allowed."""
