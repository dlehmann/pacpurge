"""Command line entry point."""

from __future__ import annotations

import argparse
import sys

from . import __version__


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="pacpurge",
        description="Uninstall programs completely, including leftovers in your home folder.")
    parser.add_argument("--version", action="version", version=f"pacpurge {__version__}")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--uninstall", metavar="DESKTOP_ID", nargs="+",
                       help="open the removal dialog for programs, e.g. firefox.desktop")
    group.add_argument("--scan", metavar="DESKTOP_ID", nargs="+",
                       help="print what would be removed for programs (no changes)")
    group.add_argument("--list", action="store_true", help="list detected programs")
    group.add_argument("--integrate", action="store_true",
                       help="add 'Uninstall completely' to the start menu context menu")
    group.add_argument("--unintegrate", action="store_true",
                       help="remove the start menu integration again")
    group.add_argument("--sync", action="store_true", help=argparse.SUPPRESS)
    group.add_argument("--screenshot", nargs="+", metavar="ARG",
                       help=argparse.SUPPRESS)
    args, qt_args = parser.parse_known_args()
    argv = [sys.argv[0], *qt_args]

    if args.list or args.scan:
        from . import core
        if args.list:
            for app in core.list_apps():
                print(f"{app.desktop_id:50} {app.package:35} {app.source:8} "
                      f"{core.human_size(app.size)}")
            return 0
        apps = []
        for desktop_id in args.scan:
            app = core.find_app(desktop_id)
            if app is None:
                print(f"Program not found: {desktop_id}", file=sys.stderr)
                return 1
            apps.append(app)
        plan = core.build_plan(apps)
        if plan.error:
            print(f"package error: {plan.error}")
        print(f"packages:   {' '.join(plan.packages) or '-'}")
        if plan.dependents:
            print(f"dependents: {' '.join(plan.dependents)}")
        if plan.flatpaks:
            print(f"flatpaks:   {' '.join(a.package for a in plan.flatpaks)}")
        for app in apps:
            print(f"{app.name} ({app.package}, {app.source}) leftovers:")
            for leftover in plan.leftovers[app.desktop_id]:
                flag = "" if leftover.certain else "  (unsure)"
                print(f"    {leftover.display:60} {core.human_size(leftover.size):>10}{flag}")
            if not plan.leftovers[app.desktop_id]:
                print("    -")
        for step in core.removal_steps(plan, True):
            print(f"command:    {' '.join(step.command)}")
        return 0

    if args.integrate or args.unintegrate or args.sync:
        from . import integration
        if args.integrate:
            print(f"Start menu integration enabled for {integration.enable()} programs.")
        elif args.unintegrate:
            integration.disable()
            print("Start menu integration removed.")
        else:
            integration.sync()
        return 0

    from . import gui
    if args.uninstall:
        return gui.run_uninstall(argv, args.uninstall)
    if args.screenshot:
        return gui.take_screenshots(argv, args.screenshot[0], args.screenshot[1:])
    return gui.run_main(argv)


if __name__ == "__main__":
    sys.exit(main())
