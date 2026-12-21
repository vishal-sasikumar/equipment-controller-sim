"""Exceptions raised by the controller and robot drivers."""


class EquipmentError(Exception):
    """Base class for every error this package raises on purpose."""


class NotHomedError(EquipmentError):
    """A move was requested before the robot was homed."""


class OutOfRangeError(EquipmentError):
    """A move target lies outside the robot's workspace."""


class MotionAbortedError(EquipmentError):
    """Motion was interrupted, or refused, because the robot was stopped."""


class MotionTimeoutError(EquipmentError):
    """The robot did not reach its target in time."""


class CollisionError(EquipmentError):
    """The robot hit something and halted."""


class CommandDroppedError(EquipmentError):
    """The robot never acknowledged a command, and did not move."""


class InvalidTransitionError(EquipmentError):
    """The state machine was asked to make a change that is not allowed."""


class ControllerNotRunningError(EquipmentError):
    """A command was sent before the controller started or after it shut down."""


class QueueFullError(EquipmentError):
    """Too many commands are already waiting."""


class ProtocolError(EquipmentError):
    """A client sent a message the server cannot understand."""
