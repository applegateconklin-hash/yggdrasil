# M10 standalone migration and restore rehearsal

The candidate at `f0b8e1e56d1c38dd69949bac5db5de380af55749` used the previously sealed private Genesis backup containing Archive data. The original file matched its sealed manifest before and after the rehearsal. A new working baseline recorded all original tables, and separate copies produced a schema-11 upgrade and a schema-1 restore.

Both outputs preserved all original application rows, the same resident identity and the last event. Each SQLite file was copied alone into a clean directory and independently checked through an immutable read-only connection. All row checks, full integrity and foreign-key checks passed without needing either a WAL or a shared-memory file. [Sanitized result](standalone-preservation.json).

The rehearsal used private copies without starting their simulations. The active owner installation and shortcut remained outside the test paths.
