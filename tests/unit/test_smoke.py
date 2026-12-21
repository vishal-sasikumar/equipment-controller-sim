"""Checks that the package installs and its entry point runs."""

import pytest

from equipment_controller import __version__
from equipment_controller.__main__ import main


def test_version_flag_prints_package_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])

    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_running_without_arguments_succeeds(capsys):
    assert main([]) == 0
    assert "no hardware" in capsys.readouterr().out
