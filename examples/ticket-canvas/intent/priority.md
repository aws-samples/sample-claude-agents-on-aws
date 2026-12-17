# Priority and status

P1 is an outage, P4 is a question. A ticket moves NEW, TRIAGED, IN_PROGRESS, WAITING, RESOLVED, CLOSED. The allowed next
statuses come from `nextStatuses` in the rules. A missing first response is shown as "not recorded", never as 0,
because 0 would read as an instant response.
