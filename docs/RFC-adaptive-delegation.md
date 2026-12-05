# RFC: Adaptive Delegation with Verified Outcomes

Status: Draft

Scope: Design proposal only; no runtime behavior changes

Audience: HARP maintainers, Hermes delegation maintainers, and routing evaluators

## Summary

HARP currently maps a delegated goal to a saved work type and returns that work type's fixed provider, model, and effort. Local matching is the dependable baseline; Jev may classify the goal and falls back to Local when unavailable. The main router separately estimates difficulty, accounts for quota, records feedback, and can reuse a verified route for a narrow class of equivalent requests.

This RFC proposes a staged extension that makes delegation adaptive without making it unbounded or opaque. A delegation decision would combine semantic work-type matching, calibrated confidence, task risk, provider health and quota, and evidence from previously verified outcomes. HARP would verify the result against explicit checks, retry only within a small budget, and learn from outcomes rather than from successful API responses alone.

The proposal preserves three important boundaries:

1. Hermes remains responsible for creating and running subagents.
2. HARP recommends a route; provider fallbacks and retries remain explicit and auditable.
3. No route is treated as successful until a task-specific verifier supplies evidence.

## Motivation

Fixed work-type routes are predictable, but they cannot answer several questions that arise in real delegated work:

- Is the match strong enough to override the Hermes default?
- Is an inexpensive route appropriate for a high-impact task?
- Did the delegated result actually satisfy the request?
- If it failed, should HARP increase effort, change model, change provider, or stop?
- Did a route work reliably for semantically similar Thai and English goals?
- Can recent evidence improve routing without allowing stale or noisy history to dominate?

The main router already establishes useful principles: uncertain local decisions are handled conservatively, quota affects provider choice, user verification is stronger evidence than an unreviewed classification, and an API response is not proof of task success. Adaptive delegation should extend those principles rather than create an independent routing policy.

## Goals

- Abstain when a work-type match or route choice is not sufficiently reliable.
- Increase caution with the consequence and reversibility of the task.
- Verify outcomes with explicit, task-appropriate evidence.
- Permit a small, deterministic sequence of recovery attempts.
- Reuse recent verified performance while limiting bias, staleness, and data growth.
- Match semantically equivalent Thai, English, and mixed-language goals.
- Choose provider, model, and effort per delegated goal while respecting user configuration, availability, quota, and cost focus.
- Produce logs and offline benchmarks that explain every decision.

## Non-goals

- Changing runtime code in this RFC.
- Asking HARP to decompose a parent task or manage the subagent lifecycle.
- Training or changing provider model weights.
- Treating model self-ratings, HTTP success, or fluent prose as outcome verification.
- Retrying indefinitely or silently widening permissions.
- Sending stored user content to an external classifier or encoder without explicit configuration.
- Replacing Hermes' provider fallback chain.

## Proposed decision pipeline

```text
delegated goal
    -> semantic work-type candidates
    -> confidence gate (match confidence + ambiguity)
    -> risk assessment
    -> eligible route set (configuration, capability, health, quota)
    -> adaptive route score (quality, latency, cost, uncertainty)
    -> run one attempt
    -> outcome verification
       -> pass: record verified outcome
       -> inconclusive: return for review or use one bounded recovery
       -> fail: use one bounded recovery if policy permits
    -> stop with an auditable terminal state
```

Each stage emits its inputs, decision, and reason code. A failure to obtain a feature or score must degrade to a documented baseline, not silently invent certainty.

## Confidence gating

Work-type selection should return the top candidates, normalized scores, the margin between the best two candidates, and the classifier source. A route is eligible for automatic delegation only when all configured gates pass.

Suggested initial gates, to be calibrated rather than adopted as permanent constants:

| Gate | Initial policy |
| --- | --- |
| Minimum top score | At least 0.70 |
| Minimum top-two margin | At least 0.15 |
| Out-of-distribution check | Goal must be within a calibrated distance of reviewed examples |
| Evidence floor | At least one reviewed seed or an explicitly selected work type |

The thresholds should be evaluated independently for Local, Jev, and any future semantic encoder. Scores from different classifiers are not assumed to be interchangeable.

When a gate fails, HARP should use one of three explicit outcomes:

- `default`: preserve the Hermes route and record an abstention;
- `manual`: require an explicitly selected `harp_work` value;
- `conservative`: use a configured safe baseline only when the user has opted into that policy.

High confidence must not bypass risk policy, capability requirements, or provider health.

## Risk-aware fallback

Confidence measures prediction uncertainty; risk measures the cost of being wrong. They should remain separate fields.

An initial risk profile can be derived from saved work-type metadata and request signals:

| Risk | Examples | Default behavior |
| --- | --- | --- |
| Low | summarization, classification, draft text | Cheapest eligible verified route; one lateral retry allowed |
| Medium | code changes with tests, analysis used for a decision | Require a verifier; retry may increase effort or model tier |
| High | destructive operations, security-sensitive review, production changes, irreversible external actions | No automatic cross-provider retry; require explicit route or review; fail closed when verification is absent |

Risk metadata should include consequence, reversibility, privacy, required capabilities, and whether external side effects are allowed. Runtime signals may raise risk but must not lower an explicitly configured risk level.

Fallback order should be deterministic:

1. Same provider and model with higher effort, if supported.
2. Same provider with the next eligible model tier.
3. Alternate healthy provider with an equivalent capability, if policy allows it.
4. Hermes default or human review.

Quota exhaustion, provider outage, safety refusal, context overflow, verifier failure, and malformed output are distinct failure classes. Each class should map to an allowed next action; for example, increasing effort is unlikely to repair an outage, while changing provider solely because a test failed may obscure a reproducible defect.

## Outcome verification

Verification is a contract associated with the work type, not a generic model judgment. A verifier returns `pass`, `fail`, or `inconclusive`, plus machine-readable evidence and a reason code.

Examples:

- Code implementation: selected tests, build or type check, and an allowed-file diff policy.
- Code review: required findings schema, cited locations that exist, and optional agreement with reviewed findings.
- Data transformation: schema validation, row-count invariants, and sampled value checks.
- Summary or extraction: coverage of required fields and citations into the supplied material.
- Translation: placeholder preservation, language detection, and reviewed semantic samples.

Verifier commands and file access must be supplied by the caller or work-type configuration. Generated output must never be able to invent or expand its own verifier permissions.

A successful API response is recorded as `completed_unverified` until a verifier passes. Model self-critique can be retained as diagnostic evidence but cannot change that state to verified.

## Bounded retries

An attempt budget is attached to the delegated task. The proposed default is one initial attempt plus at most two recovery attempts, with stricter limits for high-risk tasks.

Every retry must satisfy all of the following:

- It addresses a classified failure with a policy-approved change.
- The new route has not already produced the same failure for this task.
- The remaining token, latency, and cost budgets permit it.
- It does not broaden side effects, credentials, or filesystem/network authority.
- It preserves the original goal and verifier contract.

Stop immediately on verification success, exhausted budget, repeated equivalent failure, policy denial, or an unrecoverable verifier result. The terminal record should distinguish `verified`, `failed`, `inconclusive`, `abstained`, and `budget_exhausted`.

## Performance memory

HARP should maintain a bounded record of route outcomes keyed by a privacy-preserving task signature, work type, risk band, route, verifier version, and coarse task features. Raw goal text should follow the existing local-data policy and should not be required for long-term memory.

Useful aggregates include:

- verified success and failure counts;
- recency-weighted success probability with uncertainty;
- latency and token/cost quantiles;
- failure class distribution;
- number of attempts required;
- language and capability tags.

Route quality should use a prior and confidence interval so that a route with one success does not outrank a route with substantial evidence. Recent reviewed outcomes receive greater weight; unverified completions do not count as successes. Suggested retention is a fixed number of events plus time-decayed aggregates, with user-visible reset and export controls.

Memory must be scoped. Evidence for a low-risk English summary should not automatically transfer to a high-risk Thai code migration. Changes to the verifier contract, model identity, or important capability tags should invalidate or sharply discount old evidence.

## Multilingual semantic encoder

Character n-gram TF-IDF remains a valuable offline baseline, especially for Thai. The proposed semantic matcher adds an optional multilingual sentence encoder for Thai, English, and mixed-language goals.

Requirements:

- runs locally by default or is explicitly configured as an external service;
- has a pinned model and embedding version;
- normalizes Unicode without erasing code, identifiers, numbers, or Thai boundaries;
- embeds the goal and reviewed work-type examples, not provider/model names;
- supports nearest-neighbor scores plus an out-of-distribution signal;
- falls back to the current Local matcher when unavailable;
- never treats cosine similarity as calibrated confidence without validation.

A hybrid score may combine semantic similarity, character n-gram evidence, explicit keywords, and prior reviewed examples. Calibration should be reported separately for Thai, English, and mixed-language inputs to prevent aggregate results from hiding a weak language segment.

## Adaptive route selection

For a matched work type, construct eligible routes from the saved route, ladder rungs, installed models, required capabilities, provider health, user focus, and quota limits. Hard constraints are applied before scoring.

One possible score is:

```text
utility(route) =
    P(verified success | features, route) * value_of_success
    - expected_cost
    - latency_penalty
    - uncertainty_penalty
    - quota_pressure_penalty
```

The exact weights are policy settings, not learned implicitly. The selection record must expose the candidate routes and score components. With insufficient performance evidence, the configured work-type route remains the prior. An adaptive choice must never exceed the focus tier or violate an explicit provider/model pin.

Exploration should be off by default. If enabled, it is limited to low- or medium-risk tasks, healthy routes, and a small configurable fraction of traffic. High-risk tasks always exploit the best policy-approved evidence or abstain.

## Proposed data contracts

Illustrative fields, subject to a separate implementation review:

```json
{
  "decision": {
    "work_type": "Review PR",
    "classifier": "semantic-local",
    "confidence": 0.82,
    "margin": 0.24,
    "risk": "medium",
    "route": {"provider": "openai-codex", "model": "gpt-6-sol", "effort": "high"},
    "reason": "best_verified_utility",
    "policy_version": 1
  },
  "outcome": {
    "state": "verified",
    "attempts": 1,
    "verifier": "tests-and-diff/v1",
    "evidence": {"checks_passed": 42, "checks_failed": 0}
  }
}
```

Logs should not contain credentials, full prompts by default, or verifier output beyond bounded summaries and references to local evidence.

## Benchmarks

Evaluation should use frozen, versioned datasets and report bootstrap confidence intervals. Synthetic prompts are useful for coverage, but at least one reviewed real-world set is required before enabling adaptive routing by default.

### Work-type matching

- Thai, English, and mixed-language goals.
- Paraphrases unseen during training.
- Ambiguous goals and goals that match no configured work type.
- Macro F1, top-1 accuracy, abstention rate, selective accuracy at coverage levels, calibration error, and out-of-distribution AUROC.

### Route selection

- Verified success rate on a fixed task suite.
- First-attempt success and success after recovery.
- Cost, tokens, and latency per verified result.
- Regret versus the best eligible route known from repeated trials.
- Results by work type, language, risk, provider, and capability.

### Recovery policy

- Failures injected for provider outage, quota exhaustion, malformed output, failed checks, and timeouts.
- Retry amplification, repeated-failure rate, budget compliance, and correct terminal state.
- Proof that high-risk tasks never take a disallowed fallback.

### Memory

- Cold-start versus warm-memory performance.
- Resistance to one-off successes and mislabeled outcomes.
- Adaptation after a route regresses.
- No transfer across incompatible verifier versions or risk bands.

### Baselines and ablations

Compare against the current fixed saved route, current Local matching, Jev classification where configured, ladder-only routing, and fixed strong-model routes. Ablate semantic encoding, confidence gating, risk penalty, performance memory, and retry recovery independently.

## Acceptance criteria

Before an experimental runtime implementation is enabled for opt-in testing:

- No runtime files are changed by this RFC PR.
- Offline schema migration and rollback plans are documented.
- Every automatic decision has a reason code and candidate-score trace.
- Retry count, token budget, cost budget, and elapsed-time budget are enforced in tests.
- High-risk policy tests show zero unauthorized fallback or permission expansion.
- Failed or missing verifiers never produce a `verified` outcome.
- Classifier evaluation reaches at least 90% selective accuracy at 70% or greater coverage on each of Thai and English reviewed sets; mixed-language results are reported separately.
- Expected calibration error is at most 0.08 on each primary language set.
- Out-of-distribution evaluation demonstrates at least 90% recall at a threshold selected only from validation data.
- On the fixed route benchmark, verified success is non-inferior to the current saved-route baseline (lower bound of the 95% confidence interval no worse than -2 percentage points).
- Median cost per verified result does not increase by more than 10% unless verified success improves by at least 5 percentage points.
- The recovery suite never exceeds the configured attempt budget and reduces unresolved transient failures without increasing repeated deterministic failures.
- Removing or resetting performance memory returns selection to the documented cold-start behavior.
- Logs pass privacy review and remain bounded in size.

Default enablement should require stronger evidence: reviewed production-like tasks, a documented observation period in Shadow mode, stable calibration, and an explicit maintainer decision.

## Rollout plan

1. **Offline only:** add schemas, benchmark fixtures, and evaluation reports without changing delegation decisions.
2. **Shadow decisions:** compute confidence, risk, and adaptive candidates while returning the current saved route.
3. **Opt-in verification:** record verifier outcomes for current routes; no automatic retry.
4. **Opt-in bounded recovery:** enable policy-approved retries for low-risk tasks.
5. **Opt-in adaptive selection:** use performance memory for low- and medium-risk tasks with full traces.
6. **Default consideration:** decide only after the acceptance criteria and observation period are satisfied.

Each phase needs a kill switch and must remain compatible with existing `harp-delegation.json` configurations. New fields should be optional, with current Local/jev and fixed-route behavior as the compatibility path.

## Open questions

- Which component owns verifier execution: Hermes, HARP, or the caller that created the delegated task?
- What is the minimum portable capability vocabulary shared by providers and models?
- Which multilingual encoder meets quality, size, license, and offline-startup constraints?
- How should cost be normalized across subscription quota and metered APIs?
- Should outcome memory be per profile, per repository, or both, and what is the safe default?
- Which work types are safe enough for controlled exploration?
- How should parent-task success update the evidence for individual delegated goals?

## Security and privacy considerations

Adaptive delegation increases the value of local history and therefore its sensitivity. Stored features and outcomes should be minimized, bounded, locally inspectable, and deletable. External classification or embedding must remain explicit and must disclose what text is sent. Route changes and retries cannot grant additional tools, credentials, network access, or side-effect authority. Verifiers must use trusted configuration, constrain outputs, and treat task-generated commands as untrusted input.

The safest failure mode is abstention: when HARP cannot establish a reliable match, eligible route, or valid verification path, it should preserve the Hermes default or request review rather than manufacture confidence.
