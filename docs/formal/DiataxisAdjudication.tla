----------------------- MODULE DiataxisAdjudication -----------------------
EXTENDS Integers, FiniteSets

CONSTANTS
    Docs,       \* Set of documentation paths, e.g. {"d1"}
    Workers,    \* Set of concurrent bundle lock contenders, e.g. {1, 2}
    MaxVer,     \* Maximum document/rubric/schema revision number
    MaxClock    \* Maximum coarse filesystem clock tick

ASSUME MaxVer \in Nat /\ MaxVer >= 1 /\ MaxClock \in Nat /\ MaxClock >= 1

Versions == 0..MaxVer
Clocks == 0..MaxClock
Verdicts == {"pending", "confirmed", "overturned", "unresolved"}
DecidedVerdicts == {"confirmed", "overturned"}

VARIABLES
    clock,              \* Clocks: monotonic coarse filesystem clock
    docContentVer,      \* [Docs -> Versions]: live content version (SHA-256 proxy)
    docMtime,           \* [Docs -> Clocks]: coarse filesystem mtime tick
    rubricVer,          \* Versions: active rubric qhash proxy
    parserSchema,       \* Versions: self-tracking bytecode+constant _PARSER_SIG proxy
    cacheContentVer,    \* [Docs -> Versions \cup {-1}]: cached content version (-1 = absent)
    cacheMtime,         \* [Docs -> Clocks \cup {-1}]: cached mtime tick
    cacheTs,            \* [Docs -> Clocks \cup {-1}]: clock tick when entry was cached
    cacheSchema,        \* [Docs -> Versions \cup {-1}]: cached parser schema
    lockOwner,          \* 0 (unlocked) or w \in Workers
    lockFdOpen,         \* BOOLEAN: whether an OS lock descriptor is open
    inboxOpen,          \* BOOLEAN: whether a durable review inbox exists
    inboxRubric,        \* Versions: rubric frozen into the inbox
    inboxVerdict,       \* [Docs -> Verdicts]: verdict recorded per doc
    inboxCitedVer,      \* [Docs -> Versions \cup {-1}]: source version cited by verdict
    inboxDecidedRubric, \* [Docs -> Versions \cup {-1}]: live rubricVer observed at adjudication time
    ledgerExported,     \* BOOLEAN: whether an adjudication ledger was exported
    ledgerRubric,       \* Versions: rubric frozen in exported ledger
    ledgerVerdict,      \* [Docs -> Verdicts]: exported verdict per doc
    ledgerCitedVer,     \* [Docs -> Versions \cup {-1}]: exported cited version
    ledgerExportDocVer, \* [Docs -> Versions]: doc content version at atomic export snapshot
    ledgerRevSettled,   \* BOOLEAN: review.settled snapshot at atomic export
    grantsAuthority     \* BOOLEAN: MUST ALWAYS BE FALSE

vars == <<clock, docContentVer, docMtime, rubricVer, parserSchema,
          cacheContentVer, cacheMtime, cacheTs, cacheSchema,
          lockOwner, lockFdOpen, inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
          ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
          ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

Init ==
    /\ clock = 0
    /\ docContentVer = [d \in Docs |-> 0]
    /\ docMtime = [d \in Docs |-> 0]
    /\ rubricVer = 0
    /\ parserSchema = 0
    /\ cacheContentVer = [d \in Docs |-> -1]
    /\ cacheMtime = [d \in Docs |-> -1]
    /\ cacheTs = [d \in Docs |-> -1]
    /\ cacheSchema = [d \in Docs |-> -1]
    /\ lockOwner = 0
    /\ lockFdOpen = FALSE
    /\ inboxOpen = FALSE
    /\ inboxRubric = 0
    /\ inboxVerdict = [d \in Docs |-> "pending"]
    /\ inboxCitedVer = [d \in Docs |-> -1]
    /\ inboxDecidedRubric = [d \in Docs |-> -1]
    /\ ledgerExported = FALSE
    /\ ledgerRubric = 0
    /\ ledgerVerdict = [d \in Docs |-> "pending"]
    /\ ledgerCitedVer = [d \in Docs |-> -1]
    /\ ledgerExportDocVer = [d \in Docs |-> 0]
    /\ ledgerRevSettled = FALSE
    /\ grantsAuthority = FALSE

\* ---- Clock, File & Environment Mutations ----

AdvanceClock ==
    /\ clock < MaxClock
    /\ clock' = clock + 1
    /\ UNCHANGED <<docContentVer, docMtime, rubricVer, parserSchema,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema,
                   lockOwner, lockFdOpen, inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

EditDocSameTick(d) ==
    /\ docContentVer[d] < MaxVer
    /\ docMtime[d] = clock
    /\ docContentVer' = [docContentVer EXCEPT ![d] = @ + 1]
    /\ UNCHANGED <<clock, docMtime, rubricVer, parserSchema,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema,
                   lockOwner, lockFdOpen, inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

EditDocNewTick(d) ==
    /\ docContentVer[d] < MaxVer
    /\ docMtime[d] < clock
    /\ docContentVer' = [docContentVer EXCEPT ![d] = @ + 1]
    /\ docMtime' = [docMtime EXCEPT ![d] = clock]
    /\ UNCHANGED <<clock, rubricVer, parserSchema,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema,
                   lockOwner, lockFdOpen, inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

BumpRubric ==
    /\ rubricVer < MaxVer
    /\ rubricVer' = rubricVer + 1
    /\ UNCHANGED <<clock, docContentVer, docMtime, parserSchema,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema,
                   lockOwner, lockFdOpen, inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

BumpParserSchema ==
    /\ parserSchema < MaxVer
    /\ parserSchema' = parserSchema + 1
    /\ UNCHANGED <<clock, docContentVer, docMtime, rubricVer,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema,
                   lockOwner, lockFdOpen, inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

\* ---- Verifying-Trace DocCache with Git Racy-Git Guard ----

CacheScanDoc(d) ==
    /\ cacheContentVer' = [cacheContentVer EXCEPT ![d] = docContentVer[d]]
    /\ cacheMtime' = [cacheMtime EXCEPT ![d] = docMtime[d]]
    /\ cacheTs' = [cacheTs EXCEPT ![d] = clock]
    /\ cacheSchema' = [cacheSchema EXCEPT ![d] = parserSchema]
    /\ UNCHANGED <<clock, docContentVer, docMtime, rubricVer, parserSchema,
                   lockOwner, lockFdOpen, inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

CachePruneDoc(d) ==
    /\ cacheContentVer[d] # -1
    /\ cacheContentVer' = [cacheContentVer EXCEPT ![d] = -1]
    /\ cacheMtime' = [cacheMtime EXCEPT ![d] = -1]
    /\ cacheTs' = [cacheTs EXCEPT ![d] = -1]
    /\ cacheSchema' = [cacheSchema EXCEPT ![d] = -1]
    /\ UNCHANGED <<clock, docContentVer, docMtime, rubricVer, parserSchema,
                   lockOwner, lockFdOpen, inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

\* ---- Cross-Platform Exclusive Bundle Lock with Failed-Acquire Rollback ----

AcquireLock(w) ==
    /\ lockOwner = 0
    /\ ~lockFdOpen
    /\ lockOwner' = w
    /\ lockFdOpen' = TRUE
    /\ UNCHANGED <<clock, docContentVer, docMtime, rubricVer, parserSchema,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

AcquireLockFailed(w) ==
    /\ lockOwner = 0
    /\ ~lockFdOpen
    /\ lockOwner' = 0
    /\ lockFdOpen' = FALSE
    /\ UNCHANGED <<clock, docContentVer, docMtime, rubricVer, parserSchema,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

ReleaseLock(w) ==
    /\ lockOwner = w
    /\ lockFdOpen
    /\ lockOwner' = 0
    /\ lockFdOpen' = FALSE
    /\ UNCHANGED <<clock, docContentVer, docMtime, rubricVer, parserSchema,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

\* ---- Durable Review Inbox & Single-Lock Atomic Adjudication Ledger ----

OpenInbox(w) ==
    /\ lockOwner = w
    /\ ~inboxOpen
    /\ inboxOpen' = TRUE
    /\ inboxRubric' = rubricVer
    /\ inboxVerdict' = [d \in Docs |-> "pending"]
    /\ inboxCitedVer' = [d \in Docs |-> -1]
    /\ inboxDecidedRubric' = [d \in Docs |-> -1]
    /\ UNCHANGED <<clock, docContentVer, docMtime, rubricVer, parserSchema,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema, lockOwner, lockFdOpen,
                   ledgerExported, ledgerRubric, ledgerVerdict, ledgerCitedVer,
                   ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

AdjudicateDoc(w, d, v) ==
    /\ lockOwner = w
    /\ inboxOpen
    /\ inboxRubric = rubricVer
    /\ v \in {"confirmed", "overturned", "unresolved"}
    /\ inboxVerdict' = [inboxVerdict EXCEPT ![d] = v]
    /\ inboxCitedVer' = [inboxCitedVer EXCEPT ![d] = IF v = "unresolved" THEN -1 ELSE docContentVer[d]]
    /\ inboxDecidedRubric' = [inboxDecidedRubric EXCEPT ![d] = rubricVer]
    /\ UNCHANGED <<clock, docContentVer, docMtime, rubricVer, parserSchema,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema, lockOwner, lockFdOpen,
                   inboxOpen, inboxRubric, ledgerExported, ledgerRubric,
                   ledgerVerdict, ledgerCitedVer, ledgerExportDocVer, ledgerRevSettled, grantsAuthority>>

ExportLedger(w) ==
    /\ lockOwner = w
    /\ inboxOpen
    /\ inboxRubric = rubricVer
    /\ \E d \in Docs : inboxVerdict[d] # "pending"
    /\ ledgerExported' = TRUE
    /\ ledgerRubric' = inboxRubric
    /\ ledgerVerdict' = inboxVerdict
    /\ ledgerCitedVer' = inboxCitedVer
    /\ ledgerExportDocVer' = docContentVer
    /\ ledgerRevSettled' = (\A d \in Docs :
                               inboxVerdict[d] \in DecidedVerdicts
                            /\ inboxCitedVer[d] = docContentVer[d])
    /\ UNCHANGED <<clock, docContentVer, docMtime, rubricVer, parserSchema,
                   cacheContentVer, cacheMtime, cacheTs, cacheSchema, lockOwner, lockFdOpen,
                   inboxOpen, inboxRubric, inboxVerdict, inboxCitedVer, inboxDecidedRubric, grantsAuthority>>

Next ==
    \/ AdvanceClock
    \/ \E d \in Docs : EditDocSameTick(d) \/ EditDocNewTick(d) \/ CacheScanDoc(d) \/ CachePruneDoc(d)
    \/ BumpRubric \/ BumpParserSchema
    \/ \E w \in Workers : AcquireLock(w) \/ AcquireLockFailed(w) \/ ReleaseLock(w) \/ OpenInbox(w) \/ ExportLedger(w)
    \/ \E w \in Workers, d \in Docs, v \in {"confirmed", "overturned", "unresolved"} : AdjudicateDoc(w, d, v)

Spec == Init /\ [][Next]_vars

\* ---- Derived Predicates (matching DocCache racy-git guard & adjudications_status) ----

StatOnlyHit(d) ==
    /\ cacheSchema[d] = parserSchema
    /\ cacheMtime[d] = docMtime[d]
    /\ cacheMtime[d] < cacheTs[d]

ContentVerifiedHit(d) ==
    /\ cacheSchema[d] = parserSchema
    /\ cacheContentVer[d] = docContentVer[d]

EntryCurrent(d) ==
    /\ ledgerExported
    /\ ledgerRubric = rubricVer
    /\ ledgerVerdict[d] \in DecidedVerdicts
    /\ ledgerCitedVer[d] = docContentVer[d]

StatusSettled ==
    /\ ledgerExported
    /\ ledgerRevSettled
    /\ ledgerRubric = rubricVer
    /\ \A d \in Docs : EntryCurrent(d)

\* ---- Safety Invariants ----

TypeOK ==
    /\ clock \in Clocks
    /\ docContentVer \in [Docs -> Versions]
    /\ docMtime \in [Docs -> Clocks]
    /\ rubricVer \in Versions
    /\ parserSchema \in Versions
    /\ cacheContentVer \in [Docs -> Versions \cup {-1}]
    /\ cacheMtime \in [Docs -> Clocks \cup {-1}]
    /\ cacheTs \in [Docs -> Clocks \cup {-1}]
    /\ cacheSchema \in [Docs -> Versions \cup {-1}]
    /\ lockOwner \in ({0} \cup Workers)
    /\ lockFdOpen \in BOOLEAN
    /\ inboxOpen \in BOOLEAN
    /\ inboxRubric \in Versions
    /\ inboxVerdict \in [Docs -> Verdicts]
    /\ inboxCitedVer \in [Docs -> Versions \cup {-1}]
    /\ inboxDecidedRubric \in [Docs -> Versions \cup {-1}]
    /\ ledgerExported \in BOOLEAN
    /\ ledgerRubric \in Versions
    /\ ledgerVerdict \in [Docs -> Verdicts]
    /\ ledgerCitedVer \in [Docs -> Versions \cup {-1}]
    /\ ledgerExportDocVer \in [Docs -> Versions]
    /\ ledgerRevSettled \in BOOLEAN
    /\ grantsAuthority \in BOOLEAN

InvAuthorityNeverGranted ==
    grantsAuthority = FALSE

InvCacheVerifyingTrace ==
    \A d \in Docs : (StatOnlyHit(d) \/ ContentVerifiedHit(d)) =>
        (cacheContentVer[d] = docContentVer[d] /\ cacheSchema[d] = parserSchema)

InvNoLeakedLock ==
    lockFdOpen <=> (lockOwner # 0)

InvDecidedAlwaysCited ==
    /\ \A d \in Docs : inboxVerdict[d] \in DecidedVerdicts => inboxCitedVer[d] \in Versions
    /\ ledgerExported => \A d \in Docs : ledgerVerdict[d] \in DecidedVerdicts => ledgerCitedVer[d] \in Versions

InvDecisionMatchesFrozenRubric ==
    \A d \in Docs : inboxVerdict[d] # "pending" => inboxDecidedRubric[d] = inboxRubric
InvUnresolvedNeverSettled ==
    (ledgerExported /\ \E d \in Docs : ledgerVerdict[d] = "unresolved") => ~StatusSettled

InvAtomicExportSnapshot ==
    ledgerExported => (ledgerRevSettled <=> (\A d \in Docs : ledgerVerdict[d] \in DecidedVerdicts /\ ledgerCitedVer[d] = ledgerExportDocVer[d]))

InvExportHasDecision ==
    ledgerExported => \E d \in Docs : ledgerVerdict[d] # "pending"

InvSettledRequiresLiveAlignment ==
    StatusSettled =>
        /\ ledgerRubric = rubricVer
        /\ \A d \in Docs : ledgerCitedVer[d] = docContentVer[d] /\ ledgerVerdict[d] \in DecidedVerdicts

InvRubricDriftUnsettles ==
    (ledgerExported /\ ledgerRubric # rubricVer) => ~StatusSettled

InvSourceEditUnsettles ==
    (ledgerExported /\ \E d \in Docs : ledgerVerdict[d] \in DecidedVerdicts /\ ledgerCitedVer[d] # docContentVer[d]) => ~StatusSettled

InvLockExclusive ==
    lockOwner \in ({0} \cup Workers)

=============================================================================
