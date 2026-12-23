"""Search and install Arduino libraries without invoking a compiler."""

import argparse
import json
from pathlib import Path

from app.avionics.libraries import LibraryStore
from app.schemas.libraries import ArduinoInstall, DriverInstall, GithubInstall


def main() -> None:
    parser = argparse.ArgumentParser(prog="uarc --libraries", description=__doc__)
    parser.add_argument(
        "--directory", type=Path, help="Override the private library store"
    )
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    actions.add_parser("drivers", help="Install the locked PC driver set")
    actions.add_parser("radiolib", help="Install the locked SPI bridge test driver")
    search = actions.add_parser("search")
    search.add_argument("query", help="Name fragment or name@version")
    search.add_argument("--refresh", action="store_true")
    actions.add_parser("install").add_argument(
        "spec", help="Exact Arduino library name or name@version"
    )
    git = actions.add_parser("github")
    git.add_argument("repository")
    git.add_argument("ref", help="GitHub tag, branch or commit")
    git.add_argument("--sha256")
    actions.add_parser("zip").add_argument("path", type=Path)
    args = parser.parse_args()
    store = LibraryStore(args.directory)
    try:
        if args.action == "list":
            print(store.inventory().model_dump_json(indent=2))
            return
        if args.action == "search":
            releases = store.search(args.query, refresh=args.refresh)
        elif args.action in ("drivers", "radiolib"):
            releases = store.install(DriverInstall(source=args.action))
        elif args.action == "github":
            releases = store.install(
                GithubInstall(
                    source="github",
                    repository=args.repository,
                    ref=args.ref,
                    sha256=args.sha256,
                )
            )
        elif args.action == "zip":
            releases = [store.local(args.path)]
        else:
            releases = store.search(args.spec)
            if (
                not releases
                or releases[0].name.casefold()
                != args.spec.strip().partition("@")[0].casefold()
            ):
                parser.error(
                    "No exact match. Use search to check the library name and version."
                )
            release = releases[0]
            releases = store.install(
                ArduinoInstall(
                    source="arduino",
                    name=release.name,
                    version=release.version,
                    sha256=release.sha256,
                )
            )
        result = []
        for item in releases:
            entry = item.model_dump()
            if args.action != "search":
                entry["directory"] = str(store.packages / item.sha256 / "source")
            result.append(entry)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
