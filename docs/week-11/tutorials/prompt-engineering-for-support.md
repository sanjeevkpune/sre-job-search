# Prompt engineering for support work

A good operational prompt reads like a good handover to a capable colleague who has never seen
your systems: who the reader is, what to produce, what to use, what never to do, and what "done"
looks like.

## The anatomy used in aiops/prompts/

| Part | Example (incident-summary) | Why |
|---|---|---|
| **Role and audience** (system) | "experienced SRE writing for other engineers during a live incident" | sets vocabulary and depth |
| **Grounding rule** (system) | "use only what is in the input; if unknown, say unknown" | the main defence against invented facts |
| **Hard rules** (system) | "never speculate about blame" | non-negotiables, short and explicit |
| **Data in delimiters** (template) | `<timeline>...</timeline>` | separates instructions from untrusted text |
| **The task** (template) | "fill every field; impact in user terms" | what to produce, with the tricky bits spelled out |
| **Output schema** | status enum, arrays for timeline and next steps | machine-readable, consistent, bounded |
| **Guardrails** (metadata) | "a human posts it" | how it's used safely, outside the model |
| **Evaluation checklist** (metadata) | "every fact appears in the input" | how a reviewer judges an output |
| **Example** (metadata) | a real-looking incident | testable, demonstrable, teaches the next person |

## Techniques that matter most

1. **Be specific about the reader.** "Customers read them on a phone while annoyed. At most 60
   words." beats "write a status update".
2. **Say what to do when information is missing.** "unknown", "TODO: verify", "[AGENT: check ...]".
   Without this, models fill gaps with plausible fiction.
3. **Constrain with structure, not pleading.** An enum of 12 categories is stronger than "please only
   use these categories".
4. **Give the rules your experts use.** The priority definitions, the escalation criteria, the KB
   format. The model can't know your P2 from someone else's.
5. **Separate stable from variable.** The system prompt is the same every time (and cacheable);
   the template holds this case's data.
6. **Prefer examples of the format, not of the answer**, and vary them, or every output will copy
   the example's details.
7. **Don't over-instruct.** Current models follow instructions closely; ten capital-letter MUSTs make
   outputs stiff and can conflict. Say each rule once, clearly.
8. **Match effort to the job.** Routing at low effort; postmortems and risk reviews at high.

## Customer-facing vs internal vs automation

| | Internal (summary, handover) | Customer-facing (status page, reply) | Automation (classification) |
|---|---|---|---|
| Tone | dense, technical | plain, calm, short | n/a |
| Internal names | yes | **never** | n/a |
| Output | text or JSON | text | **JSON with enums** |
| Review | reader checks facts | **approval before sending** | **measured on an eval set**, low-confidence to humans |
| Failure cost | confusion | trust, legal | misrouted work |

## Common failure modes

- Invented commands in runbooks → restrict to commands in the input, mark others TODO, test in a drill.
- Confident root causes → require evidence fields; "likely_cause" with "unknown" allowed.
- Blame creeping into postmortems → explicit blameless rule plus an evaluation check for blame words.
- Status updates leaking internals → rule in the prompt *and* a grep for service names before publishing.
- Drift after edits → the eval set and `make ai-test` on every change.

## Prompt library hygiene

- Version prompts in Git like code; review changes in PRs.
- One owner per prompt (the team that owns the process).
- Record the model and effort used with each output you keep (for audits and comparisons).
- Retire prompts nobody uses; they rot.
