# Tutorial: Helm

## 1. What Helm is

Helm is a package manager and template engine for Kubernetes. A **chart** is a folder of templates plus default **values**. `helm install` renders templates with values into YAML and applies it as a **release** with a numbered revision history.

```
deploy/helm/sre-shop/
├── Chart.yaml           # name, chart version, appVersion
├── values.yaml          # defaults
├── values-lab.yaml      # EKS overrides (CI bumps imageTag here)
├── values-kind.yaml     # local overrides
└── templates/
    ├── _helpers.tpl     # named snippets: labels, image name
    ├── services.yaml    # Deployment + Service for every entry under .Values.services
    ├── ingress.yaml     # ALB ingress (if ingress.enabled)
    └── postgres.yaml    # lab DB: Secret + StatefulSet + Service (if postgres.enabled)
```

Values merge in order: `values.yaml` < `-f values-lab.yaml` < `--set key=value`.

## 2. Template syntax you need

```gotemplate
{{ .Values.global.imageTag }}                     # read a value
{{ .Values.global.imageTag | quote }}             # pipe into a function
{{- range $name, $svc := .Values.services }}      # loop over a map ($ = root context inside loops)
{{- if .Values.ingress.enabled }} ... {{- end }}  # condition
{{- with .Values.ingress.host }}host: {{ . }}{{- end }}   # only if set; . becomes the value
{{- toYaml $svc.resources | nindent 12 }}         # dump a map as YAML, indented
{{ include "sre-shop.labels" $ | nindent 4 }}     # call a named template
```

`{{-` and `-}}` trim whitespace. Most Helm bugs are indentation bugs, so always render before installing.

## 3. Our chart's reliability defaults

Every service Deployment gets:
- `maxUnavailable: 0, maxSurge: 1`: no capacity drop during a rollout
- `startupProbe` on `/healthz`, `livenessProbe` on `/healthz`, `readinessProbe` on `/readyz`
- `preStop: sleep 5`: lets the ALB deregister the pod before it stops accepting connections
- requests and memory limits
- `runAsNonRoot`, `readOnlyRootFilesystem`, all capabilities dropped, seccomp `RuntimeDefault`
- a `version` label from the image tag (used for dashboards in week 3)

## 4. Commands

```bash
helm lint deploy/helm/sre-shop -f deploy/helm/sre-shop/values-lab.yaml
helm template sre-shop deploy/helm/sre-shop -f .../values-lab.yaml | less          # render only
helm upgrade --install sre-shop deploy/helm/sre-shop -n shop --create-namespace -f .../values-lab.yaml --wait --timeout 5m
helm list -A
helm status sre-shop -n shop
helm get values sre-shop -n shop          # values actually used
helm get manifest sre-shop -n shop        # YAML actually applied
helm history sre-shop -n shop
helm rollback sre-shop <revision> -n shop
helm uninstall sre-shop -n shop
helm diff upgrade ...                     # plugin: show changes before upgrading
```

## 5. Helm with Argo CD

Argo CD renders the chart itself (`helm template`) and applies the result. There is no Helm release object, so `helm list` shows nothing. Rollback is done through Git, not `helm rollback`.

## 6. Common problems

| Problem | Fix |
|---|---|
| `UPGRADE FAILED: another operation (install/upgrade/rollback) is in progress` | a previous run crashed: `helm history`, then `helm rollback` to the last good revision |
| `YAML parse error ... line N` | render with `helm template --debug` and look at line N of the output |
| Values ignored | wrong key path or wrong indentation in the values file; check `helm get values` |
| Release "stuck" with `--wait` | a pod never becomes Ready: debug the pod (week 1 skills) |
| Secrets in values committed to Git | use External Secrets / Sealed Secrets / SOPS; the lab Postgres password is lab-only |
