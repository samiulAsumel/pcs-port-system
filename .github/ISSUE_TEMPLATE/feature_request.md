---
name: Feature Request
about: Propose a new feature or enhancement for PCS
title: "feat(<scope>): <short description>"
labels: ["enhancement", "needs-triage"]
assignees: []
---

## Summary

<!-- One sentence: what should PCS be able to do that it cannot do today? -->

## Port Operations Context

<!-- Why does this matter operationally? Which stakeholder group benefits?
     Shipping lines / freight forwarders / customs officers / port operators / trucking companies -->

**Stakeholder:** ___  
**Frequency of need:** Daily / Weekly / Ad-hoc  
**Current workaround:** ___

## Proposed Solution

<!-- Describe the feature. Include API endpoint design if applicable. -->

**Example request:**
```json
POST /api/v1/...
{
  "...": "..."
}
```

**Example response:**
```json
{
  "...": "..."
}
```

## Alternatives Considered

<!-- What other approaches did you consider? Why is this the best option? -->

## Regulatory / Compliance Context

<!-- Does this feature relate to MAWANI regulations, ZATCA requirements,
     Saudi PDPL data protection, or IMO standards? -->

- [ ] Required by MAWANI regulation
- [ ] Required by ZATCA customs law
- [ ] Required by Saudi PDPL (data residency / privacy)
- [ ] Required by IMO/SOLAS safety requirements
- [ ] Operational improvement (no regulatory driver)

## Acceptance Criteria

- [ ] ___
- [ ] ___
- [ ] Tests cover the new functionality (≥ 80% coverage maintained)
- [ ] API documentation updated
