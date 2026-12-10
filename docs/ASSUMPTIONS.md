# Specification decisions

| Topic | Source and decision |
| --- | --- |
| Source authority | The organizer's Problem Statement, Rule Language and fixture define the API. The supplied project directive selects the implementation and deliverables. The separate Participant Guidelines mentioned in Problem Statement page 4 were absent from the supplied ZIP. The general rulebook was supplied separately. |
| Multiple matches | Rule Language §§1.2 and 1.3 specify ordering and stopping. Problem Statement §§8.2 and 10.2 specify ordered match/reason output and freeze eligibility. The documents do not select a decision when matches disagree. Use the first matching rule's decision in priority/ID order and report each evaluated match and its reason in that order. |
| Multiple gaps | Problem Statement §§2 and 6.2 require a 1,500 ms wait in official nights. The lowest valid pending sequence proceeds once its delivery has waited the configured gap interval. Each skip records a range without fabricating history. |
| Payload identity | Compare recognized event fields structurally using sorted object keys. Ignore extensions and treat an absent optional memo like a null memo. Preserve string values, timestamps, array order and rule text. |
| Time | Problem Statement §7.2 names exactly the whole-second `+06:00` timestamp syntax. The service validates that syntax and uses event times for bank semantics, monotonic time for waits. |
| Validation after the end | Problem Statement §6 identifies SESSION_END as the last event, with no dedicated closed-session status. A previously seen event can be replayed; a new delivery after the end receives `STALE_SEQ`. |
| Verdicts | A valid future reference is an ACK with no effect. A later FRAUD on a processed transfer confirms the payee even if the hold was resolved already. A second resolution has no financial effect. |
| Eligibility and availability | The statement specifies a 48-hour evaluation window through December 12, 10:00 p.m. The general rulebook requires unchanged operation through December 14, 10:00 p.m. Follow the latter date. The release cutoff is December 10, 10:00 p.m. Bangladesh time. |
| Unknown English | The compiler must distinguish a recognizable comparison against an undefined fact from unsupported syntax. The former evaluates with a missing fact. The latter receives 422 under Rule Language §1.8. |
