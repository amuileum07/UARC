"""Resolve the bench HAL before Arduino headers for the two project objects."""

from pathlib import Path

Import("projenv")  # noqa: F821 - PlatformIO exports the project environment
project = projenv  # noqa: F821
project.Prepend(CPPPATH=[str(Path("shim").resolve())])
# The board ID in the greeting comes from the board actually being compiled.
project.Append(CPPDEFINES=[("UARC_USB_BOARD", project["BOARD"])])
