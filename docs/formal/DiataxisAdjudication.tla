----------------------- MODULE DiataxisAdjudication -----------------------
EXTENDS Integers, FiniteSets

CONSTANTS
    Docs,       \* Set of documentation paths, e.g. {"d1", "d2"}
    Workers,    \* Set of concurrent bundle lock contenders, e.g. {1, 2}
    MaxVer      \* Maximum document/rubric/schema revision number

ASSUME MaxVer \in Nat /\ MaxVer >= 1

Versions == 0..MaxVer
Verdicts == {"pending", "confirmed", "overturned"}

VARIABLES
    docVer,          \* [Docs -> Versions]: live content version (SHA-256 proxy)
    rubricVer,       \* Versions: active rubric qhash proxy
    parserSchema,    \* Versions: active parser schema hash
    cacheVer,        \* [Docs -> Versions \cup {-1}]: cached doc version (-1 = absent)
    cacheSchema,     \* [Docs -> Versions \cup {-1}]: cached parser schema
    lockOwner,       \* 0 (unlocked) or w \in Workers
    inboxOpen,       \* BOOLEAN: whether a durable review inbox exists
    inboxRubric,     \* Versions: rubric frozen into the inbox
    inboxVerdict,    \* [Docs -> Verdicts]: verdict recorded per doc
    inboxCitedVer,   \* [Docs -> Versions \cup {-1}]: source version cited by verdict
    ledgerExported,  \* BOOLEAN: whether an adjudication ledger was exported
    ledgerRubric,    \* Versions: rubric frozen in exported ledger
    ledgerVerdict,   \* [Docs -> Verdicts]: exported verdict per doc
    ledgerCitedVer,  \* [Docs -> Versions \cup {-1}]: exported cited version
    ledgerRevSettled,\* BOOLEAN: review.settled snapshot at export
    grantsAuthority  \* BOOLEAN: MUST ALWAYS BE FALSE

vars == <<docVer, rubricVer, parserSchema, cacheVer, cacheSchema, lockOwner,
          inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer,
          ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
          ledgerRevSettled, grantsAuthority>>

Init ==
    /\ docVer = [d \in Docs |-> 0]
    /\ rubricVer = 0
    /\ parserSchema = 0
    /\ cacheVer = [d \in Docs |-> -1]
    /\ cacheSchema = [d \in Docs |-> -1]
    /\ lockOwner = 0
    /\ inboxOpen = FALSE
    /\ inboxRubric = 0
    /\ inboxVerdict = [d \in Docs |-> "pending"]
    /\ inboxCitedVer = [d \in Docs |-> -1]
    /\ ledgerExported = FALSE
    /\ ledgerRubric = 0
    /\ ledgerVerdict = [d \in Docs |-> "pending"]
    /\ ledgerCitedVer = [d \in Docs |-> -1]
    /\ ledgerRevSettled = FALSE
    /\ grantsAuthority = FALSE

\* ---- File & Environment Mutations ----

EditDoc(d) ==
    /\ docVer[d] < MaxVer
    /\ docVer' = [docVer EXCEPT ![d] = @ + 1]
    /\ UNCHANGED <<rubricVer, parserSchema, cacheVer, cacheSchema, lockOwner,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerRevSettled, grantsAuthority>>

BumpRubric ==
    /\ rubricVer < MaxVer
    /\ rubricVer' = rubricVer + 1
    /\ UNCHANGED <<docVer, parserSchema, cacheVer, cacheSchema, lockOwner,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerRevSettled, grantsAuthority>>

BumpParserSchema ==
    /\ parserSchema < MaxVer
    /\ parserSchema' = parserSchema + 1
    /\ UNCHANGED <<docVer, rubricVer, cacheVer, cacheSchema, lockOwner,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerRevSettled, grantsAuthority>>

\* ---- Verifying-Trace DocCache ----

CacheScanDoc(d) ==
    /\ cacheVer' = [cacheVer EXCEPT ![d] = docVer[d]]
    /\ cacheSchema' = [cacheSchema EXCEPT ![d] = parserSchema]
    /\ UNCHANGED <<docVer, rubricVer, parserSchema, lockOwner,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerRevSettled, grantsAuthority>>

CachePruneDoc(d) ==
    /\ cacheVer[d] # -1
    /\ cacheVer' = [cacheVer EXCEPT ![d] = -1]
    /\ cacheSchema' = [cacheSchema EXCEPT ![d] = -1]
    /\ UNCHANGED <<docVer, rubricVer, parserSchema, lockOwner,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerRevSettled, grantsAuthority>>

\* ---- Cross-Platform Exclusive Bundle Lock ----

AcquireLock(w) ==
    /\ lockOwner = 0
    /\ lockOwner' = w
    /\ UNCHANGED <<docVer, rubricVer, parserSchema, cacheVer, cacheSchema,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerRevSettled, grantsAuthority>>

ReleaseLock(w) ==
    /\ lockOwner = w
    /\ lockOwner' = 0
    /\ UNCHANGED <<docVer, rubricVer, parserSchema, cacheVer, cacheSchema,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerRevSettled, grantsAuthority>>

\* ---- Durable Review Inbox & Adjudication Ledger ----

OpenInbox(w) ==
    /\ lockOwner = w
    /\ ~inboxOpen
    /\ inboxOpen' = TRUE
    /\ inboxRubric' = rubricVer
    /\ inboxVerdict' = [d \in Docs |-> "pending"]
    /\ inboxCitedVer' = [d \in Docs |-> -1]
    /\ UNCHANGED <<docVer, rubricVer, parserSchema, cacheVer, cacheSchema, lockOwner,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerRevSettled, grantsAuthority>>

AdjudicateDoc(w, d, v) ==
    /\ lockOwner = w
    /\ inboxOpen
    /\ inboxRubric = rubricVer
    /\ v \in {"confirmed", "overturned"}
    /\ inboxVerdict' = [inboxVerdict EXCEPT ![d] = v]
    /\ inboxCitedVer' = [inboxCitedVer EXCEPT ![d] = docVer[d]]
    /\ UNCHANGED <<docVer, rubricVer, parserSchema, cacheVer, cacheSchema, lockOwner,
                   inboxOpen, inboxRubric, ledgerExported, ledgerRubric,
                   ledgerVerdict, ledgerCitedVer, ledgerRevSettled, grantsAuthority>>

ExportLedger(w) ==
    /\ lockOwner = w
    /\ inboxOpen
    /\ inboxRubric = rubricVer                           \* CE-D9: refuse export on rubric drift
    /\ \E d \in Docs : inboxVerdict[d] # "pending"       \* Refuse export before any decision
    /\ ledgerExported' = TRUE
    /\ ledgerRubric' = inboxRubric
    /\ ledgerVerdict' = inboxVerdict
    /\ ledgerCitedVer' = inboxCitedVer
    /\ ledgerRevSettled' = (\A d \in Docs :
                               inboxVerdict[d] \in {"confirmed", "overturned"}
                            /\ inboxCitedVer[d] = docVer[d])
    /\ UNCHANGED <<docVer, rubricVer, parserSchema, cacheVer, cacheSchema, lockOwner,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, grantsAuthority>>

Next ==
    \/ \E d \in Docs : EditDoc(d) \/ CacheScanDoc(d) \/ CachePruneDoc(d)
    \/ BumpRubric \/ BumpParserSchema
    \/ \E w \in Workers : AcquireLock(w) \/ ReleaseLock(w) \/ OpenInbox(w) \/ ExportLedger(w)
    \/ \E w \in Workers, d \in Docs, v \in {"confirmed", "overturned"} : AdjudicateDoc(w, d, v)

Spec == Init /\ [][Next]_vars

\* ---- Derived Status Predicates (matching adjudications_status & DocCache.get) ----

CacheHit(d) ==
    /\ cacheVer[d] = docVer[d]
    /\ cacheSchema[d] = parserSchema

EntryCurrent(d) ==
    /\ ledgerExported
    /\ ledgerRubric = rubricVer
    /\ ledgerVerdict[d] # "pending"
    /\ ledgerCitedVer[d] = docVer[d]

StatusSettled ==
    /\ ledgerExported
    /\ ledgerRevSettled
    /\ ledgerRubric = rubricVer
    /\ \A d \in Docs : EntryCurrent(d)

\* ---- Safety Invariants ----

TypeOK ==
    /\ docVer \in [Docs -> Versions]
    /\ rubricVer \in Versions
    /\ parserSchema \in Versions
    /\ cacheVer \in [Docs -> Versions \cup {-1}]
    /\ cacheSchema \in [Docs -> Versions \cup {-1}]
    /\ lockOwner \in ({0} \cup Workers)
    /\ inboxOpen \in BOOLEAN
    /\ inboxRubric \in Versions
    /\ inboxVerdict \in [Docs -> Verdicts]
    /\ inboxCitedVer \in [Docs -> Versions \cup {-1}]
    /\ ledgerExported \in BOOLEAN
    /\ ledgerRubric \in Versions
    /\ ledgerVerdict \in [Docs -> Verdicts]
    /\ ledgerCitedVer \in [Docs -> Versions \cup {-1}]
    /\ ledgerRevSettled \in BOOLEAN
    /\ grantsAuthority \in BOOLEAN

InvAuthorityNeverGranted ==
    grantsAuthority = FALSE

InvCacheVerifyingTrace ==
    \A d \in Docs : CacheHit(d) => (cacheVer[d] = docVer[d] /\ cacheSchema[d] = parserSchema)

InvDecidedAlwaysCited ==
    /\ \A d \in Docs : inboxVerdict[d] # "pending" => inboxCitedVer[d] \in Versions
    /\ ledgerExported => \A d \in Docs : ledgerVerdict[d] # "pending" => ledgerCitedVer[d] \in Versions

InvExportHasDecision ==
    ledgerExported => \E d \in Docs : ledgerVerdict[d] # "pending"

InvSettledRequiresLiveAlignment ==
    StatusSettled =>
        /\ ledgerRubric = rubricVer
        /\ \A d \in Docs : ledgerCitedVer[d] = docVer[d] /\ ledgerVerdict[d] \in {"confirmed", "overturned"}

InvRubricDriftUnsettles ==
    (ledgerExported /\ ledgerRubric # rubricVer) => ~StatusSettled

InvSourceEditUnsettles ==
    (ledgerExported /\ \E d \in Docs : ledgerCitedVer[d] # docVer[d]) => ~StatusSettled

InvLockExclusive ==
    lockOwner \in ({0} \cup Workers)

=============================================================================
