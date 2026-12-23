"""Library metadata. No executable, URL or build settings come from a design."""

from typing import Annotated, Literal

from pydantic import Field, field_validator

from .common import EngineConfig

LibraryName = Annotated[str, Field(min_length=1, max_length=150)]
LibraryVersion = Annotated[str, Field(min_length=1, max_length=100)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class LibraryKey(EngineConfig):
    name: LibraryName
    version: LibraryVersion

    @field_validator("name", "version")
    @classmethod
    def non_blank_printable(cls, value: str) -> str:
        if not value.strip() or any(
            ord(char) < 32 or ord(char) == 127 for char in value
        ):
            raise ValueError("Library name and version must be non-blank text.")
        return value


class LibraryRelease(LibraryKey):
    sha256: Digest
    source: Literal["arduino", "github", "zip"]
    origin: str


class LibraryInventory(EngineConfig):
    directory: str
    installed: list[LibraryRelease]
    drivers: list[LibraryRelease]
    ready: bool
    radio_driver: LibraryRelease
    radio_ready: bool


class ArduinoInstall(LibraryKey):
    source: Literal["arduino"]
    sha256: Digest


class GithubInstall(EngineConfig):
    source: Literal["github"]
    repository: Annotated[str, Field(min_length=1, max_length=220)]
    ref: Annotated[str, Field(min_length=1, max_length=120)]
    sha256: Digest | None = None


class DriverInstall(EngineConfig):
    source: Literal["drivers", "radiolib"]


InstallRequest = Annotated[
    ArduinoInstall | GithubInstall | DriverInstall, Field(discriminator="source")
]
