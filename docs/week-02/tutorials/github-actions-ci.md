# Tutorial: GitHub Actions CI/CD with OIDC to AWS

## 1. Vocabulary

| Term | Meaning |
|---|---|
| Workflow | a YAML file in `.github/workflows/` |
| Trigger (`on:`) | push, pull_request, schedule, workflow_dispatch (manual) … with `paths:`/`branches:` filters |
| Job | runs on one fresh runner VM; jobs run in parallel unless linked with `needs:` |
| Step | a shell command (`run:`) or a reusable action (`uses:`) |
| Matrix | one job definition, many copies (`service: [catalog, orders, frontend]`) |
| Runner | the VM: GitHub-hosted (`ubuntu-latest`) or self-hosted |
| `vars` / `secrets` | repo or environment settings; secrets are masked in logs |
| `permissions:` | scopes of the automatic `GITHUB_TOKEN`; default to the minimum |
| Environment | named target (staging, prod) with protection rules: required reviewers, wait timers, branch rules |

## 2. Our pipeline (`.github/workflows/ci.yml`)

```
push/PR ─► test (×3 services: ruff + pytest) ─┐
        └► helm (lint + render + kubeconform) ─┴─► build (×3: docker build [+ push to ECR])
                                                        │  only on push to main/week-* with AWS_ROLE_ARN set
                                                        ▼
                                                  gitops-bump: sed new imageTag into values-lab.yaml,
                                                  commit "[skip ci]", push  ──► Argo CD deploys
```

Design choices worth explaining in an interview:
- **CI never touches the cluster.** It only changes Git. Argo CD (inside the cluster) pulls. No cluster credentials in CI, a full audit trail in Git, and rollback = `git revert`.
- **`concurrency:`** cancels older runs on the same branch, so two pushes don't race to deploy.
- **`paths:`** filter: changing docs doesn't rebuild images.
- **Build cache** (`cache-from/to: type=gha`) speeds up Docker builds.
- **`[skip ci]`** on the bot commit prevents an infinite loop.

## 3. OIDC: AWS access without stored keys

```
GitHub job ──(1) request OIDC token (id-token: write)──► GitHub OIDC provider
     │                                                      token claims: repo, ref, sha, workflow…
     └──(2) AssumeRoleWithWebIdentity(token) ──► AWS STS
                         STS checks: issuer trusted? aud = sts.amazonaws.com? sub matches repo:owner/name:*?
     ◄──(3) temporary credentials (1 h) ──────────
```

Terraform side (`infra/envs/lab/github-oidc.tf`):
- `aws_iam_openid_connect_provider` for `token.actions.githubusercontent.com`.
- Role trust policy conditions on `aud` and `sub`. **The `sub` condition is the security boundary.** Without it, any GitHub repo in the world could assume your role.
- Permission policy: ECR push to our three repos only.

Tighten for production: `sub = repo:owner/name:ref:refs/heads/main` or `repo:owner/name:environment:prod`, separate roles per environment, and required reviewers on the `prod` environment.

Workflow side:
```yaml
permissions:
  id-token: write
  contents: read
steps:
  - uses: aws-actions/configure-aws-credentials@v4
    with:
      role-to-assume: ${{ vars.AWS_ROLE_ARN }}
      aws-region: ap-south-1
```

## 4. Hardening checklist

- [ ] `permissions:` set at workflow level to the minimum; raise per job only where needed
- [ ] Pin third-party actions to a commit SHA in production (`uses: owner/action@<sha>`); Dependabot keeps them updated
- [ ] No long-lived cloud keys; OIDC everywhere
- [ ] `pull_request` from forks gets no secrets (default); never use `pull_request_target` with a checkout of PR code
- [ ] Branch protection: required checks, required reviews, no force push on main
- [ ] Environments with required reviewers for prod deploys
- [ ] Don't `echo` secrets; mask derived values with `::add-mask::`

## 5. Deployment strategies (know them for interviews)

| Strategy | How | Rollback | Cost |
|---|---|---|---|
| Rolling (our default) | replace pods gradually | `git revert` / `rollout undo` | none extra |
| Blue/green | full second copy, switch traffic at once | switch back | 2× during deploy |
| Canary | small % of traffic to new version, watch metrics, increase | shift back | small; needs traffic splitting (Argo Rollouts, service mesh, ALB weights) |
| Feature flags | deploy dark, enable per user | toggle off | flag system |

DORA metrics measure delivery health: deployment frequency, lead time for changes, change failure rate, time to restore service. CI/CD design directly drives all four.

## 6. Debugging failed runs

- Re-run a failed job with **debug logging**: "Re-run jobs → Enable debug logging" (or set `ACTIONS_STEP_DEBUG=true` as a variable).
- `Not authorized to perform sts:AssumeRoleWithWebIdentity` → trust policy `sub`/`aud` mismatch, or missing `id-token: write`. Decode the token claims by printing them in a debug step (never in prod).
- `denied: User ... is not authorized to perform: ecr:InitiateLayerUpload` → role policy doesn't include that repo ARN.
- Bot push rejected → branch protection blocks `github-actions[bot]`; allow it or open a PR instead.
- Workflow didn't trigger → `paths` filter didn't match, or commit message contains `[skip ci]`.

## 7. Useful API calls

```bash
gh api repos/<owner>/<repo>/actions/runs --jq '.workflow_runs[0:5][] | [.name,.head_branch,.conclusion] | @tsv'
gh api repos/<owner>/<repo>/actions/runs/<id>/jobs --jq '.jobs[] | [.name,.conclusion] | @tsv'
```
