# Foundry deliveries

On Windows, open **Administrator → Foundry**. Choose a material and a positive quantity, add a note if useful, and confirm **Give materials**. The view shows available virtual stock, the receipt and recent history. A recipient discovers stock through normal Foundry activity and inspection. An explicit note is sent through correspondence.

On an already approved private WATCHTOWER deployment, the Windows administrator can pair a mobile device with the **Give Foundry materials** grant. Its **Foundry** view uses the same world and stock. The grant permits delivery and stock inspection. World restart, restore, fresh awakening, shutdown, host access and other administrator routes remain local.

The app validates resident ownership, world ID, material, quantity, note, pairing and request ID. A delivery is limited to 250 units, with 999 units per material in stock. An interrupted submission can reuse its request identifier. Stock, history, receipt, linked request and optional correspondence commit together. Previously authored journals and possessions are preserved.

The owner's [starting stock specification](design/FOUNDRY-STOCK-001.md) uses the listed quantities and one virtual assortment lot each for pigments and electronic components. Preview it with `python -m tools.foundry_stock`. When the intended world is deployed and separately verified, `python -m tools.foundry_stock --world <verified-world-id> --apply` delivers it through the existing local Administrator API. Repeating the command confirms earlier receipts and continues any missing deliveries without adding their quantities twice.

The qualified mobile-browser workflow uses loopback HTTPS with a disposable device grant. Actual remote Android operation requires authorized private connectivity.
