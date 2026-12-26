"""Shared marker decorator for domain bridge mixins bound by app.bridge."""

from collections.abc import Callable


def bridge_method[F: Callable](method: F) -> F:
    """Mark a mixin method so DesktopBridge binds it with _logged_call."""
    method._bridge_logged = True  # type: ignore[attr-defined]
    return method
