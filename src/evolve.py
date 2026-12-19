"""APEX Evolution Engine command line. Run from the repo root with the project's Python.

    python src/evolve.py run [--manual] [--offline]   run the weekly research cycle now
    python src/evolve.py diagnose                     the self-checks only (prints, writes nothing)
    python src/evolve.py status                       champion, candidates, pending approvals
    python src/evolve.py export                       rebuild the dashboard's evolution.json
    python src/evolve.py verify                       check the ledger's hash chains

The approval desk (only a person runs these; the engine never calls them):
    python src/evolve.py approve <request-id> --by <name>
    python src/evolve.py reject <request-id> --by <name> --reason "<why>"
    python src/evolve.py rollback --by <name> [--to <model-id>]
"""

import json
import sys


def _opt(argv, name, default=None):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else default


def main(argv: list[str]) -> int:
    from evolution import arena
    from evolution.ledger import Ledger
    if not argv:
        print(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    led = Ledger()
    if cmd == "run":
        from evolution import cycle
        return cycle.main(rest)
    if cmd == "verify":
        v = led.verify()
        for s, r in v.items():
            print(f"{s:>12}: {'ok' if r['ok'] else 'BROKEN at line ' + str(r['broken_at'])} ({r['records']} records)")
        return 0 if all(r["ok"] for r in v.values()) else 1
    if cmd == "status":
        pending = [r for r in led.latest("approvals").values() if r.get("type") == "request" and r.get("status") == "pending"]
        print(json.dumps({"champion": arena.current_champion(led),
                          "models": {k: v.get("status") for k, v in led.latest("models").items()},
                          "pending_approvals": [p["id"] for p in pending]}, indent=2))
        return 0
    if cmd == "export":
        from evolution import export
        print(export.export(led))
        return 0
    if cmd == "diagnose":
        from evolution import dataset, diagnostics
        dev = dataset.dev_rows()
        con = dataset.connect_ro() if dataset.DB_PATH.exists() else None
        board = arena.leaderboard(dev, list(__import__("evolution.models", fromlist=["ZOO"]).ZOO))
        for d in diagnostics.run_all(led, dev, con, board["preds"], board["table"], [], arena.current_champion(led)):
            print(f"{d['status'].upper():>7}  {d['name']}: {d['detail']}")
        return 0
    by = _opt(rest, "--by")
    if cmd in ("approve", "reject", "rollback") and not by:
        print("say who is deciding: --by <name>")
        return 2
    if cmd == "approve":
        rec = arena.promote(led, rest[0], by)
        print(f"champion is now {rec['model_id']} (was {rec['previous']})")
        return 0
    if cmd == "reject":
        arena.reject(led, rest[0], by, _opt(rest, "--reason", "no reason given"))
        print("rejected")
        return 0
    if cmd == "rollback":
        rec = arena.rollback(led, by, _opt(rest, "--to"))
        print(f"champion rolled back to {rec['model_id']} (was {rec['previous']})")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
