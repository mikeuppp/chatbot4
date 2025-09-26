Add new intents: append to INTENTS with patterns and a handler.

Slot filling: if a request needs details (e.g., “book a table”), store a dialog_state dict and ask for missing slots (date/time/people).

FAQ file: load a small faq.json (question → answer) and do keyword matching to pick the best entry.

Persistence: dump memory to a json file on exit; reload on start.

Eval: keep a small transcript (user, bot) for later review.