"""Project and scene lists on the console, by title, without empty slots."""

from __future__ import annotations

import logging

from aiostudiolive import StudioLiveError

from .hub import StudioLiveHub

_LOGGER = logging.getLogger(__name__)

PROJECT_PATH = "presets/loaded_project_name"
SCENE_PATH = "presets/loaded_scene_name"


def is_placeholder(title: str, name: str) -> bool:
    """Empty preset slots are listed as '* Empty Location *'."""
    return "empty location" in f"{title} {name}".strip("* ").lower()


async def list_presets(hub: StudioLiveHub, path: str) -> dict[str, str] | None:
    """Return {title: file name} for a preset folder, without empty slots.

    None when the console couldn't be asked (callers keep what they have).
    """
    try:
        files = await hub.client.list_files(path)
    except StudioLiveError, TimeoutError, ValueError, OSError:
        _LOGGER.debug("Could not list %s", path)
        return None
    out: dict[str, str] = {}
    for f in files:
        name = str(f.get("name", ""))
        title = str(f.get("title") or name)
        if name and not is_placeholder(title, name):
            out[title] = name
    return out


def project_folder(project: object) -> str | None:
    """The loaded project's file name (as listed in presets/proj), or None.

    Consoles report it as "proj/01.Name.proj", "01.Name.proj" or just a name.
    """
    if not project:
        return None
    name = str(project).removeprefix("proj/")
    return name if name.endswith(".proj") else f"{name}.proj"


async def list_projects(hub: StudioLiveHub) -> dict[str, str] | None:
    return await list_presets(hub, "presets/proj")


async def list_scenes(hub: StudioLiveHub, folder: str) -> dict[str, str] | None:
    """Scenes only: a project folder also holds other files (e.g. its .cnfg)."""
    files = await list_presets(hub, f"presets/proj/{folder}")
    if files is None:
        return None
    return {title: name for title, name in files.items() if name.lower().endswith(".scn")}


def find(choices: dict[str, str], wanted: str) -> str | None:
    """A file name by title or file name, ignoring case and the file extension."""
    w = wanted.strip().lower()
    for title, name in choices.items():
        if w in (title.lower(), name.lower(), name.rsplit(".", 1)[0].lower()):
            return name
    return None
