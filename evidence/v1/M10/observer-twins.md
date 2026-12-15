# Silent observation on the M10 candidate

Two disposable copies started byte-for-byte from the same SQLite file on Windows. They shared a fixed clock and a deterministic provider. One copy advanced without any viewers. Two separate Observer sessions accessed the other copy while it was inside its decision cycle. They made 96 authenticated Personal Archive requests across the five sections and eight normal state reads. [Structured evidence](observer-twins.json).

Each copy committed four decisions in the same sequence and received identical system messages, observations, output schemas and configuration. Every read burst preserved all logical SQLite rows and the connection's change counter. At the end both copies had the same logical SQLite contents and change count after replacing the randomly generated decision IDs in commit order. The active owner installation remained ready.

The observed copy returned the complete multiline synthetic journal entry. Access changed when the first viewer switched to Visitor. The old Observer session stopped working. Visitor search, private detail requests, direct creation links and event history denied access. The Visitor still received a shared creation, and private responses had caching disabled.
