# Chaos engineering: principles, the runner, game days

## 1. What it is (and is not)

> Chaos engineering is the discipline of experimenting on a system in order to build confidence
> in the system's capability to withstand turbulent conditions in production.
> — principlesofchaos.org

It is **an experiment**, not random breakage. You state what you believe, test it with the
smallest possible fault, and measure. Netflix started it (Chaos Monkey, 2011) after moving to AWS,
where instances disappear.

The point: find weaknesses in a controlled hour on a Tuesday afternoon, instead of at 3 am
during an incident. Every finding in `chaos/reports/README.md` (breaker counting attempts, event
loop blocking, timeout budgets) would otherwise have been found by customers.

## 2. The five principles

1. **Build a hypothesis around steady-state behaviour.** Steady state = measurable output that
   shows the system is healthy: success ratio, p95 latency, orders per minute. Not CPU.
2. **Vary real-world events.** Things that actually happen: instance loss, AZ loss, slow
   dependency, DNS failure, expired certificate, full disk, clock skew, a bad deploy.
3. **Run experiments in production** (eventually). Staging never has the same traffic, data and
   config. Start in a lab, then staging, then production with a tiny blast radius.
4. **Automate experiments to run continuously.** A system that passed last quarter may not pass
   today. Put the important ones in CI/CD or a schedule.
5. **Minimise blast radius.** One route, one pod, 1% of traffic, a short duration, an abort button.

## 3. Anatomy of an experiment

| Step | In `chaos/run_experiment.py` | Example (catalog-slow) |
|---|---|---|
| Steady state | `baseline_s` of probes; must be ≥ `steady_state_min` or the run stops | browse 100%, p95 14 ms |
| Hypothesis | `hypothesis` text + `hypothesis_checks` | checkout ≥ 80%, p95 < 3 s; browse p95 < 300 ms |
| Inject | `inject` actions | 50% of reservations +2.5 s |
| Observe + abort | probes keep running; `abort_if` checked every second | stop if browse < 80% over 5 s |
| Roll back | `rollback` actions in a `finally:` block | clear the fault |
| Verify recovery | `recovery_s` of probes | back to steady state? |
| Report | markdown file in `chaos/reports/` | verdict, table, checks |

**Do the maths before you run.** With a 50% slow rate and 3 attempts, the best possible success is
1 − 0.5³ = 87.5%. Our first hypothesis said ≥ 90% and could never pass (finding F4).

## 4. The runner, line by line

- `Prober`: one thread per probe, fixed rate, records `Sample(phase, probe, status, latency, ok, stale)`.
  `ok_status` decides success: for checkout `[201, 409]` because "sold out" is a correct answer.
- `summarize`/`stats_by`: success ratio, p50, p95, stale count, status code histogram per phase.
- `evaluate`: turns `hypothesis_checks` into pass/fail lines. A check with zero samples fails.
- `run_action`: `fault` (week-4 fault API), `shell` (docker, kubectl, aws), `sleep`.
- Rollback is in `finally:`, and a failing rollback step does not stop the others. Test:
  `test_rollback_runs_even_when_inject_fails`.
- `--dry-run` prints the plan and the report skeleton without touching anything. CI dry-runs every
  experiment file.

Why not just use a tool? You will (Chaos Mesh, FIS, Litmus, Gremlin, Steadybit). Writing a
small runner once teaches you what those tools do, and interviewers ask about the method, not
the tool.

## 5. Choosing experiments

Start from your **architecture and incident history**:

| Question | Experiment |
|---|---|
| What happens if a dependency is slow? | latency injection (fault API, NetworkChaos delay) |
| …errors? | error injection on one route |
| …is gone? | stop the container / scale to 0 / pod kill |
| Do we survive losing a node / an AZ? | FIS terminate instances, cordon+drain, AZ network blackhole |
| Does the DB failover work? | RDS reboot with failover, `docker pause postgres` |
| Does autoscaling work? | CPU stress, load test |
| Do alerts fire and reach on-call? | any of the above: did the page arrive, with the right runbook? |
| Does the runbook work? | game day: on-call follows the runbook without the author |

The last two are often the most valuable: chaos tests **people and process**, not only code.

## 6. Game days

A planned session where the team runs experiments together, usually on a shared system.

**Before:** pick 2–3 scenarios, write hypotheses, agree blast radius and abort criteria, tell
stakeholders (status page note if production), name roles: facilitator, operator (injects),
on-call responders (do not know the scenario), scribe.

**During:** facilitator injects; responders work as in a real incident using dashboards and
runbooks; scribe logs times: injected, detected (alert or human?), diagnosed, mitigated.

**After:** a blameless review like a postmortem (week 7): what did we expect, what happened,
where were we surprised, actions with owners. Measure **time to detect** and **time to mitigate**.

The week-4 mystery drill (`scripts/mystery-drill.sh`) is a one-person game day.

## 7. Safety

- Never start without a steady state; you cannot judge a broken system.
- Have a **stop button** that works even if the tool is broken (`kubectl delete podchaos --all`,
  `aws fis stop-experiment`, `make fault-clear`).
- Use stop conditions tied to real alarms (FIS `stopCondition` = CloudWatch alarm).
- Restrict where faults can go (Chaos Mesh `enableFilterNamespace`, IAM for FIS).
- Avoid experiments during peaks, deploy freezes, or open incidents.
- Tell people. A surprise chaos experiment during someone else's incident is a new incident.

## 8. Maturity path

1. Lab experiments by hand (this week)
2. Scheduled experiments in staging, results in a dashboard
3. Game days with on-call, quarterly
4. Small production experiments with automated abort
5. Continuous chaos in CI/CD ("does this release survive a pod kill?")

## 9. Writing the report

Use `chaos/reports/README.md` as the model: summary table → findings (what, evidence with metric
names and numbers, root cause, fix) → what held up → open actions with owners. A failed experiment
that found a bug is the best thing you can show in an interview: it proves the method works.
