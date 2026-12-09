#!/usr/bin/env python3
"""Command line for the incident bot (standard library only). Default bot: http://localhost:8090

  inc.py oncall
  inc.py list [--open]
  inc.py declare "Checkout errors reported by support" --sev SEV2 --service orders --by you
  inc.py show 1
  inc.py ack 1 --by you
  inc.py note 1 "Rolled back catalog to the previous image" --by you [--kind comms|action]
  inc.py commander 1 ben --by you
  inc.py mitigate 1 --by you --note "error rate back to baseline"
  inc.py resolve 1 --by you
  inc.py status-update 1 [--state Identified]
  inc.py postmortem 1 > incident/postmortems/2026-12-09-INC-0001.md
  inc.py remediations                  # what the runbook automation did / proposes (week 8)
  inc.py approve 3f9a2c1b --by you     # run a remediation that needs approval

INCIDENT_BOT_URL overrides the address (e.g. a kubectl port-forward).
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.getenv("INCIDENT_BOT_URL", "http://localhost:8090")


def call(method: str, path: str, body: dict | None = None, raw: bool = False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"content-type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            text = resp.read().decode()
    except urllib.error.HTTPError as exc:
        sys.exit(f"error {exc.code}: {exc.read().decode()}")
    except urllib.error.URLError as exc:
        sys.exit(f"cannot reach the incident bot at {BASE}: {exc.reason}. Declare by hand (playbook) and fix the bot.")
    return text if raw else json.loads(text)


def mins(seconds):
    return "-" if seconds is None else f"{seconds / 60:.0f}m"


def print_incident(i: dict) -> None:
    print(f"{i['ref']}  [{i['severity']}]  {i['status'].upper()}  {i['title']}")
    print(f"  service={i['service'] or '-'}  commander={i['commander'] or '-'}  source={i['source']}")
    print(f"  TTA={mins(i['time_to_acknowledge_s'])}  TTM={mins(i['time_to_mitigate_s'])}  TTR={mins(i['time_to_resolve_s'])}")
    if i.get("escalate_to"):
        print(f"  NOT ACKNOWLEDGED - engage now: {i['escalate_to']}")
    for a in i.get("alerts", []):
        print(f"  alert {a['alertname']}: {a.get('runbook_url') or ''}")
    for e in i.get("timeline", []):
        print(f"  {e['at'][11:19]}  {e['author']:<14} {e['kind']:<7} {e['text']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("oncall")
    sub.add_parser("remediations")
    p = sub.add_parser("approve")
    p.add_argument("attempt_id")
    p = sub.add_parser("list")
    p.add_argument("--open", action="store_true")
    p = sub.add_parser("declare")
    p.add_argument("title")
    p.add_argument("--sev", required=True, choices=["SEV1", "SEV2", "SEV3", "SEV4"])
    p.add_argument("--service")
    p.add_argument("--commander")
    for name in ("show", "ack", "mitigate", "resolve", "status-update", "postmortem", "note", "commander"):
        p = sub.add_parser(name)
        p.add_argument("id", type=int)
        if name == "note":
            p.add_argument("text")
            p.add_argument("--kind", default="note", choices=["note", "comms", "action"])
        if name == "commander":
            p.add_argument("new_commander")
        if name in ("ack", "mitigate", "resolve"):
            p.add_argument("--note")
        if name == "status-update":
            p.add_argument("--state", choices=["Investigating", "Identified", "Monitoring", "Resolved"])
    for p in sub.choices.values():
        p.add_argument("--by", default=os.getenv("USER") or getpass.getuser())
    a = ap.parse_args()

    if a.cmd == "oncall":
        oc = call("GET", "/oncall")
        print(f"{oc['rotation']}: primary {oc['primary']}, secondary {oc['secondary']} (shift ends {oc['shift_ends']})")
    elif a.cmd == "list":
        for i in call("GET", "/incidents" + ("?status=open" if a.open else "")):
            print(f"{i['ref']}  {i['severity']}  {i['status']:<12} {i['commander'] or '-':<10} {i['title']}")
    elif a.cmd == "declare":
        print_incident(call("POST", "/incidents", {"title": a.title, "severity": a.sev, "service": a.service,
                                                   "by": a.by, "commander": a.commander}))
    elif a.cmd == "show":
        print_incident(call("GET", f"/incidents/{a.id}"))
    elif a.cmd in ("ack", "mitigate", "resolve"):
        print_incident(call("POST", f"/incidents/{a.id}/{a.cmd}", {"by": a.by, "note": a.note}))
    elif a.cmd == "note":
        call("POST", f"/incidents/{a.id}/notes", {"by": a.by, "text": a.text, "kind": a.kind})
        print("noted")
    elif a.cmd == "commander":
        print_incident(call("POST", f"/incidents/{a.id}/commander", {"by": a.by, "commander": a.new_commander}))
    elif a.cmd == "status-update":
        u = call("GET", f"/incidents/{a.id}/status-update" + (f"?state={a.state}" if a.state else ""))
        print(f"[{u['state']}] {u['text']}" + ("" if u["public"] else "   (internal only: SEV3/4)"))
    elif a.cmd == "remediations":
        for r in call("GET", "/remediations"):
            who = f" by {r['approved_by']}" if r["approved_by"] else ""
            print(f"{r['at'][11:19]}  {r['id']}  {r['result']:<14} {r['rule']:<24} {r['target']}{who}  {r['detail']}")
    elif a.cmd == "approve":
        r = call("POST", f"/remediations/{a.attempt_id}/approve", {"by": a.by})
        print(f"{r['rule']}: {r['result']} - {r['detail']}")
    elif a.cmd == "postmortem":
        print(call("GET", f"/incidents/{a.id}/postmortem", raw=True))


if __name__ == "__main__":
    main()
