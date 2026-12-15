# Foundry delivery recovery after process termination

Windows qualification on runtime `f0b8e1e56d1c38dd69949bac5db5de380af55749` exercised the normal authenticated Foundry endpoint on a disposable world. A deterministic provider supplied the fixture’s awakening and material request. The two interruptions were deliberate Windows process terminations inside the disposable backend. [Structured results](foundry-crash-qualification.json).

| Interruption | After reopening SQLite | Result of submitting the same delivery again |
| --- | --- | --- |
| All delivery writes made inside SQLite, before commit | Original 3 copper, pending material request, and no new receipt, event or note | The delivery committed once. Stock became 8 copper and the request was fulfilled with its note. |
| SQLite commit complete, before the HTTP response | 15 copper and one committed receipt, owner event and note for the delivery whose response was lost | The API returned the original receipt and marked it as a duplicate. Stock stayed at 15 copper. |

The final database contained three receipts, three owner delivery events and two delivery notes, including the original material request thread link. SQLite integrity and foreign keys passed. The installed Genesis process and world continued to report ready. This check used the desktop API; paired browser and scope checks are recorded separately. [WATCHTOWER and Foundry results](foundry-and-watchtower.json).
