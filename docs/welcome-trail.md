# Optional owner welcome trail

World Manager offers **Include owner welcome notes in this new world** when creating a separate world or starting fresh. It defaults off. Existing worlds and their books, identities, journals, creations and configuration are not changed. A selected fresh world's imported library continues to follow the existing inheritance rule. The notes are created transactionally only after the new resident chooses a name and awakens.

Each note is a stable `world_items` note at its named location. The model sees only a nearby `read_note` choice; reading is an ordinary validated action and records an actual event. Indoor notes are visible only in their room. The observer or visitor rendering receives note markers only near that viewer. The text is data from the owner, never a system instruction. The resident can ignore or reread a note, visit places in another order, or abandon the trail.

## Exact owner-authored notes

**The Hearth:** “Welcome to this world. You awoke in the Hearth; this is your home. When you’re ready, please visit Fern Garden and take a look around.”

**Fern Garden:** “Fern Garden has a rain pool and a bench among the leaf beds. You can look at the pool or rest here. If you wish to continue, the paths meet at Birch Crossing.”

**Birch Crossing:** “Birch Crossing is where the footpaths meet beside old stones. You can choose a path from here. The Foundry and its workbench are to the east if you would like to visit.”

**The Foundry:** “The Foundry has a workbench. You can craft a described object there; material recipes need supplies in the Foundry storage. To reach North Woodland, return through Birch Crossing and take the northern path.”

**North Woodland:** “North Woodland has a trail between broad old trees. You can observe the woodland here. When you choose to leave, the Archive's shelves are open for reading.”

**The Archive:** “Welcome to the Archive. Its shelves hold books you can browse, search and read at your own pace. You are free to explore any subject, return to familiar books, or leave whenever you wish.”

The Foundry's next route names Birch Crossing because the woodland route begins there. The Archive note contains no next-stop request. Notes do not impose an activity quota or affect action validation beyond ordinary local visibility.
