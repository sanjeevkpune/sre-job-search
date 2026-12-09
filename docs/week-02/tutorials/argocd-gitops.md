# Tutorial: GitOps with Argo CD

## 1. GitOps in four rules (OpenGitOps principles)

1. **Declarative:** the whole desired state is described as data (YAML/Helm).
2. **Versioned and immutable:** it lives in Git; every change is a commit.
3. **Pulled automatically:** an agent in the cluster pulls from Git; CI does not push to the cluster.
4. **Continuously reconciled:** the agent keeps correcting drift.

Why SREs like it: every production change is a reviewed commit (audit trail, blame, revert), clusters can be rebuilt from Git, and credentials to production never leave the cluster.

## 2. Argo CD components

| Component | Job |
|---|---|
| `argocd-server` | UI and API |
| `argocd-repo-server` | clones Git, renders Helm/Kustomize into plain YAML |
| `argocd-application-controller` | compares rendered YAML with live cluster state, syncs, reports health |
| `argocd-redis` | cache |
| `Application` CRD | "this Git path at this revision → this cluster/namespace" |
| `AppProject` CRD | guardrails: allowed repos, clusters, namespaces, resource kinds |

## 3. Our Application (`deploy/argocd/sre-shop-app.yaml`)

- `source.path: deploy/helm/sre-shop` with `values.yaml` + `values-lab.yaml`
- `targetRevision`: the branch (in a real company usually `main`, or a tag per environment)
- `syncPolicy.automated.prune: true`: delete what was removed from Git
- `selfHeal: true`: undo manual `kubectl` edits
- `CreateNamespace=true`, retries with back-off
- finalizer: deleting the Application deletes its resources (and therefore the ALB)

## 4. Status words

| Sync status | Meaning |
|---|---|
| Synced | live = Git |
| OutOfSync | they differ (new commit, or drift) |

| Health status | Meaning |
|---|---|
| Healthy | all resources healthy (Deployments rolled out, pods Ready) |
| Progressing | rollout in progress |
| Degraded | something failed (CrashLoopBackOff, failed rollout) |
| Missing | resource in Git but not in cluster |

**Synced + Degraded** is a classic interview scenario: Argo applied exactly what Git says, and what Git says is broken. The fix is a new commit (revert), not an Argo button.

## 5. CLI

```bash
argocd login localhost:8081 --username admin --password <pw> --insecure
argocd app list
argocd app get sre-shop
argocd app diff sre-shop            # what would change
argocd app sync sre-shop            # sync now instead of waiting for the poll
argocd app history sre-shop
argocd app rollback sre-shop <id>   # only when auto-sync is off; otherwise Git wins again
kubectl -n argocd get applications
```

Without the CLI: `kubectl -n argocd get application sre-shop -o jsonpath='{.status.sync.status} {.status.health.status}'`.

## 6. Patterns you'll hear about

- **App of apps / ApplicationSet:** one Application generates many (per cluster, per env, per folder).
- **Sync waves and hooks:** order resources (DB migration Job before the Deployment).
- **Image Updater:** Argo watches the registry and writes tags to Git (alternative to our `gitops-bump` job).
- **Argo Rollouts:** canary and blue/green with automatic analysis of Prometheus metrics.
- **Separate config repo:** app code and deployment config in different repos, so app developers' commits don't trigger deployments of unrelated changes.

## 7. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ComparisonError: ... unable to resolve 'week-02'` | branch doesn't exist on the remote | push the branch / fix `targetRevision` |
| App stays OutOfSync after sync | a field mutated by a controller (HPA replicas, webhook defaults) | `ignoreDifferences` for that field |
| Sync fails `the server could not find the requested resource` | CRD not installed yet | install CRDs first (sync waves) |
| Manual hotfix disappears | `selfHeal` reverted it | put the hotfix in Git |
| Changes take minutes to appear | poll interval | `argocd app sync`, or a Git webhook to Argo CD |
| Deleting the app leaves resources | no finalizer | add `resources-finalizer.argocd.argoproj.io` |
