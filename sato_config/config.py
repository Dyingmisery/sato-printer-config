# SPDX-License-Identifier: GPL-3.0-or-later
"""Host, port, and model from the command line, the environment, or a file.

Nothing in the repository supplies an address. Example files belong in the
README only.
"""

from __future__ import annotations

import os

from sato_config.sbpl import SBPLError, validate_host, validate_port


def config_paths(explicit: str | None) -> list[str]:
    if explicit:
        return [explicit]
    env = os.environ.get("SATO_CONFIG")
    paths = []
    if env:
        paths.append(env)
    xdg = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    paths.append(os.path.join(xdg, "sato-config", "config"))
    paths.append(os.path.expanduser("~/.sato-config"))
    return paths


def read_config(explicit: str | None) -> tuple[dict[str, str], str | None]:
    for path in config_paths(explicit):
        if path and os.path.isfile(path):
            return _parse(path), path
    if explicit:
        raise SBPLError(f"config file not found: {explicit}")
    return {}, None


def _parse(path: str) -> dict[str, str]:
    found: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, 1):
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if "=" not in line:
                raise SBPLError(f"{path}:{line_number}: expected name=value")
            key, value = line.split("=", 1)
            found[key.strip().lower()] = value.strip()
    return found


def resolve(args: object) -> dict[str, object]:
    """Merge CLI, environment, and the first config file that exists."""
    file_data, path = read_config(getattr(args, "config", None))
    host = _first(
        getattr(args, "host", None),
        os.environ.get("SATO_HOST"),
        file_data.get("host"),
    )
    port_text = _first(
        getattr(args, "port", None),
        os.environ.get("SATO_PORT"),
        file_data.get("port"),
        9100,
    )
    model = _first(
        getattr(args, "model", None),
        os.environ.get("SATO_MODEL"),
        file_data.get("model"),
        "cg412",
    )
    timeout_text = _first(
        getattr(args, "timeout", None),
        os.environ.get("SATO_TIMEOUT"),
        file_data.get("timeout"),
        3,
    )
    try:
        port = int(port_text)
        timeout = float(timeout_text)
    except (TypeError, ValueError) as exc:
        raise SBPLError("port and timeout must be numbers") from exc
    if timeout <= 0:
        raise SBPLError("timeout must be greater than zero")
    model_name = str(model).lower()
    if model_name not in {"cg408", "cg412"}:
        raise SBPLError("model must be cg408 or cg412")
    return {
        "host": validate_host(str(host)) if host else None,
        "port": validate_port(port),
        "model": model_name,
        "timeout": timeout,
        "config_path": path,
    }


def require_host(resolved: dict[str, object]) -> tuple[str, int]:
    host = resolved["host"]
    if not host:
        raise SBPLError(
            "no printer address. Pass --host, set SATO_HOST, or put host= "
            "in the config file. Port defaults to 9100."
        )
    return str(host), int(resolved["port"])


def _first(*values: object) -> object:
    for value in values:
        if value is not None and value != "":
            return value
    return None
