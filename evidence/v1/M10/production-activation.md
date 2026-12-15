# V1 Windows production activation

**Status · Active.** The owner authorized the maintenance window and activation of runtime commit e5573b916522353f0f476d2f65b715b0d1522470 with [exact-runtime qualification](checkpoint-secured.md) published at 9e7d69ea69a24fe7737d91169d2ab7e4ee12aa21. The existing Windows desktop shortcut opened the verified V1 server in a dedicated Chrome window.

## Preservation and recovery

The source simulation paused, drained its work and stopped gracefully. A fresh private SQLite backup passed integrity verification. A separate copy migrated from schema 1 to 11. Table fingerprints covered every pre-existing application table, including identity, memory, journals, creations, relationships, configuration, and Archive reading history. The production copy matched the verified migration before activation. The original installation, sealed backup, migration manifest and release-switch journal are retained locally.

Recovery uses the [preservation procedure](../../../docs/program/V1-FOUNDATIONS/PRESERVATION.md). The Windows release-switch journal preserves both shortcut targets. Before reverting selection, save a verified V1 rescue snapshot. The guard keeps both deployments when newer V1 records require reconciliation.

## Operational checks

The restored resident matched the original stable identity. The live app loaded the expanded terrain, wildlife and Personal Archive. World Manager was available. Internet Archive access and the Archive-only catalog preference remained enabled. The approved Foundry starter batch committed once. Replaying it returned the same receipts without adding supplies. Shared Sky displayed a current Open-Meteo reading for the approved local reference. WATCHTOWER and private networking stayed disabled.

After resume, the already installed local Qwen model independently advanced an Archive reading. The application remained online with autonomous decisions enabled.

Physical Android testing, private route deployment, physical listening and extended V1 GPU qualification remain outstanding. This was a local deployment and a brief operational smoke.
