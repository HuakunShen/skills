---
type: decision
id: {{id}}
title: {{title}}
status: {{status}}
decided_by: {{decided_by}}
stop: {{stop}}
basis: {{basis}}
area: {{area}}
feature: {{feature}}
reqs: {{reqs}}
supersedes: {{supersedes}}
review_by: {{review_by}}
asked_where: {{asked_where}}
asked_by: {{asked_by}}
answered_by: {{answered_by}}
date: {{date}}
source_url: {{source_url}}
adr:
---

# {{title}}

Status: proposed | proposed-default (acting on the recommendation; the owner may overturn) | accepted | superseded | revoked.
Decided by: owner | agent. Stop: hard (waits for the owner) | soft (asked, work continues on the recommendation) | delegated (recorded only).
Never edit an accepted decision to change it: write a new DEC with `supersedes:`.

## Question

{{question}}

## Options

{{options}}

## Recommendation

{{recommendation}}

## Decision

{{decision}}

## Rationale and impact

Which designs, requirements, ADRs or code paths change.

{{rationale}}
