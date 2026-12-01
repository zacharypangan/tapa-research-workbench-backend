# Linguistic workflow review improvements

1 December 2026. Follow-up to the owner-supplied Claude review of Phases 1–3.

## Scope and semantics

- Dependency baselines fingerprint source units, relationships and assignments reachable from selected/linked evidence and premise chains. Unrelated unassigned sources and unrelated places do not invalidate analyses or pages. Relevant source descriptions, relationship reviews and environmental observations do. Old local global-hash baselines need one reasoned save to establish the scoped basis; historical approval is never silently migrated.
- Each provisional group has a current rationale and attribution. `group_note` remains a compatibility alias for the primary group; `group_rationales` retains each group's note/by/date. Ambiguous older shared notes are preserved as unallocated `legacy_group_note`, rather than assigned to several groups without evidence.
- Source-attributed island descriptions and elevation live on existing place records. High island does not imply volcanic geology. Elevation retains datum, measurement scope, citation, date wording and uncertainty. Missing values remain unknown; no environmental facts have been bulk-inferred or scientifically approved.
- Place-by-set CSV/manifest export distinguishes working primary, primary plus alternative, and paper grouping bases. It retains place identities, observed/absent/unobserved coverage, senses, source families and unresolved assignments. Counts are not independent observations. This prepares inspection data; Phan's outcome, estimand, adjustment set and model still require his specification.
- Comparison maps distinguish set colours, co-located memberships, alternative group choices and explicit island-type outlines. Generalized Natural Earth coastline context is bundled with provenance and a small-island limitation. Approximate circles require researcher-entered coordinates, extent, basis and uncertainty; they are not inferred territories. Authored pages store their own areas and environmental snapshot.
- Mechanisms now include contact, human migration/dispersal and lexical replacement. The process diagram explains candidate paths and the observation/group/assumption/conditional-interpretation sequence; it is not a causal estimator or an automatic historical classification.
- The user-visible layer label is **Powder production**, corresponding to the stable `powder_production` API value.

## Participation

An operator may create, rotate or revoke a contribution link for one inquiry. A link grants working research edits and separate scientific/presentation review without disclosing the operator token or requiring an account. Names remain self-declared attribution. This is inquiry-scoped team participation, not anonymous editing of the public catalog.

The invitation secret stays in the browser URL fragment and is sent only as `X-Inquiry-Contribution-Key` to the matching inquiry's API. Only its SHA-256 hash is stored; neither public inquiry metadata nor releases expose it. A custom request route keeps the credential in request-local context and resets it afterward. Writes authorize inside the inquiry lock before checking the expected revision; revocation and concurrent edits remain enforced atomically.

Operator-only actions include invitation management, creating inquiries, visibility changes, publishing releases, documented author-confirmation status and external database fetches. Contributors can record manual source comparisons. Existing repository/service/operator routes are unchanged. Public and read-only links do not gain write access unless an operator deliberately enables and shares the separate contribution link.

Routes: `POST /inquiries/{ref}/contribution-link` creates/replaces a link; `DELETE` revokes it. Both require the existing operator credential and accept `If-Match`. The one-time create response contains the secret for sharing. Contribution links have no automatic expiry and should be revoked when team participation ends. No live invitation is enabled by this code change.

## Coordination and release

Claim: `TUR-LING-REVIEW`, in `tmp/turmeric-coordination/claims/`. Work is isolated in `tmp/linguist-phase1/{backend,frontend}`. Historical phase receipts accurately describe their earlier uncommitted state; the review receipt records the final commit and acceptance status. Unrelated GPU-busy/image-display releases and canonical worktree edits are preserved. Deployment uses the turmeric release workflow and requires the owner's deployment instruction.
