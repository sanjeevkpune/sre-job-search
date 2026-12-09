# Week 6 interview questions with model answers

**1. What is a cascading failure and how do you prevent one?**
One component's failure overloads others until they fail too. Typical chain: a dependency slows down, callers hold threads and connections waiting, their queues grow, they time out to their own callers, and those retry, adding load. Prevent it with timeouts on every call, capped retries with backoff and jitter, circuit breakers, bulkheads (separate pools), load shedding, and enough headroom and autoscaling.

**2. Why is a slow dependency often worse than a dead one?**
A dead one fails fast (connection refused) and frees resources immediately. A slow one ties up threads, connections and memory for the whole timeout, so the caller's capacity drains and the failure spreads. Good resilience design converts "slow" into "fast fail": short timeouts, breakers that open on timeouts.

**3. How do you choose a timeout?**
From the dependency's measured latency (p99 or p99.9 plus margin), not a guess. Then check the chain: each caller's timeout must be larger than its callee's total budget including retries, otherwise work continues for a request the user already gave up on. In my lab: frontend 3 s, orders total budget 2.7 s, 0.8 s per attempt.

**4. When should you retry, and when not?**
Retry transient failures (timeouts, connection errors, 502/503/504, 429 with Retry-After) on operations that are safe to repeat: reads, or writes with an idempotency key. Don't retry 4xx validation errors, non-idempotent writes without a key, or when the circuit is open. Retry at one layer only, cap attempts, and use exponential backoff with jitter within a deadline.

**5. Explain exponential backoff with jitter. Why jitter?**
Wait base × 2^attempt between attempts, capped. Without jitter, all clients that failed together retry together, in synchronized waves that hit the recovering service at the same moment (thundering herd). Full jitter picks a random wait between 0 and the exponential value, spreading retries evenly.

**6. What is idempotency and how do you implement it for a POST?**
An operation is idempotent if repeating it has the same effect as doing it once. For a POST, the client generates a unique Idempotency-Key per logical operation and reuses it on every retry; the server stores key to result (ideally in the same transaction as the effect) and returns the stored result for repeats. Keys need a shared store with a TTL, not per-pod memory, or a retry landing on another replica is not deduplicated.

**7. Explain the circuit breaker states.**
Closed: calls go through and results are counted in a sliding window. When the failure ratio crosses a threshold (with a minimum number of calls), it goes Open: calls fail immediately for a reset timeout. Then Half-open: one trial call is allowed; success closes the circuit, failure re-opens it. It protects users (fast errors), the dependency (breathing room) and the caller (no stuck threads).

**8. Should the circuit breaker wrap each retry attempt or the whole retry loop?**
It depends on what you want it to measure, and you should know the trade-off. In my chaos experiment, a breaker that counted every attempt opened at a 30% error rate, because failures cluster in retries, and checkout success dropped to 56% although retries alone would have given about 97%. I moved the breaker around the whole retry loop so it sees user-visible outcomes. The cost: when the dependency is fully down, each call makes its retry attempts before the breaker opens, so the budget and attempt cap matter.

**9. What is a bulkhead?**
Isolation so a failure in one part can't consume resources needed by another: separate thread pools or connection pools per dependency, separate deployments per feature, resource limits, per-tenant quotas. My chaos test found a missing bulkhead: a blocking call inside an async handler froze the whole event loop, so a slow checkout also made browsing slow.

**10. What is graceful degradation? Give an example.**
Serving a reduced but useful response when a dependency fails, instead of an error. My frontend serves the last good product list with an `x-served-stale` header when catalog is down, so users can still browse; only checkout fails. Degraded responses must be visible (metric, header, UI hint) and the fallback must be tested.

**11. How do you handle a failure half-way through a multi-service operation?**
There's no distributed transaction, so use a saga: a sequence of local steps, each with a compensating action. If step 2 fails, run the compensations for completed steps (release reserved stock). Make compensations idempotent and retryable, put them on a durable queue in production, and add a reconciliation job for the ones that still fail.

**12. What is chaos engineering?**
Experimenting on a system to build confidence it can withstand turbulent conditions. You define steady state with user-facing metrics, form a hypothesis, inject a realistic fault with a small blast radius and an abort condition, compare against steady state, roll back, and learn. It's a scientific method, not random breakage.

**13. Walk me through a chaos experiment you ran.**
Use your own report. Example: "Hypothesis: if half of catalog reservations take 2.5 s, checkout stays above 80% with p95 under 3 s and browsing is unaffected. Baseline was 100% with p95 14 ms. The first run failed: browsing p95 jumped to 3 s, and 30% of checkouts failed. Two root causes: a blocking call in an async handler froze the event loop, and orders' retries (2 s × 3) outlived the frontend's 3 s timeout. I moved the blocking call to the thread pool and added a 2.7 s deadline budget. Re-run: browsing p95 11 ms, checkout 90% with p95 2.6 s. I also learned my hypothesis was impossible: 3 attempts at 50% slow can't exceed 87.5%."

**14. How do you limit the blast radius of a chaos experiment?**
Smallest scope that answers the question (one route, one pod, a percentage of traffic), short duration, a steady state check before injecting, automatic abort conditions tied to user-facing metrics or alarms, guaranteed rollback, namespace/IAM restrictions on the tooling, and running first in lab and staging, outside peaks and freezes, with people informed.

**15. Chaos Mesh vs AWS FIS vs Litmus vs Gremlin?**
Chaos Mesh and Litmus are open-source Kubernetes-native tools using CRDs for pod, network, IO, time and stress faults. AWS FIS is managed and targets AWS resources (EC2, EKS node groups, RDS, network, API throttling, Spot interruptions) with IAM and CloudWatch stop conditions. Gremlin and Steadybit are commercial SaaS with safety controls and UI. I'd combine FIS for infrastructure failures with Chaos Mesh for in-cluster faults.

**16. What does a PodDisruptionBudget protect against, and what not?**
Voluntary disruptions through the Eviction API: drains, node upgrades, autoscaler consolidation. Not involuntary ones: node crashes, OOM kills, direct pod deletes. Trap: minAvailable equal to the replica count blocks drains forever.

**17. How does the HPA work and what are common pitfalls?**
It periodically computes desired = ceil(current × metric / target) from metrics-server (or custom metrics) and scales the Deployment within min/max, with behavior policies for speed and stabilization. Pitfalls: no CPU requests (utilization unknown), metrics-server missing, `replicas` set in the manifest so GitOps fights the HPA, CPU being the wrong signal for I/O-bound services, and node capacity lagging behind (needs Cluster Autoscaler or Karpenter).

**18. How do you make sure replicas survive a node or AZ failure?**
At least 2 replicas (3 for critical services), topologySpreadConstraints across zones and hostnames, subnets and node groups in multiple AZs, PDBs, enough spare capacity to reschedule (N+1), and test it: FIS node termination or an AZ network disruption.

**19. What is a game day?**
A planned exercise where the team runs failure scenarios on a real system and responds as in an incident: facilitator injects, on-call responders diagnose with dashboards and runbooks, a scribe records detect and mitigate times. Followed by a blameless review with actions. It tests people, alerts and runbooks, not only code.

**20. What is load shedding and how is it different from rate limiting?**
Rate limiting caps what a client may send (per key, per IP) regardless of server state. Load shedding rejects work based on the server's own state (concurrency, queue length, latency) when it is overloaded, so the accepted requests still succeed. Shed low-priority work first.

**21. A retry policy improved success rate in tests but the dependency team is upset. Why?**
Retries multiply load: 3 attempts can triple traffic exactly when the dependency is struggling, delaying its recovery, and retries hide the problem from error-rate alerts. Fixes: retry budgets (retries at most about 10% of traffic), breaker, jitter, and alerting on the retry rate.

**22. How would you add chaos engineering to a team that has never done it?**
Start with a lab or staging and one high-value question from recent incidents. Run it as a small game day with clear hypothesis, abort and rollback. Share the report, especially what failed. Fix findings, re-run, then make a few experiments recurring (scheduled or in CI) and expand towards production with automated stop conditions. Measure time to detect and recover.
