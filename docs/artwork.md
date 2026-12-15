# MIDGARD original artwork

Open `/artwork` in the running V1 application to inspect the rendered contact sheet. The editable sprite source and machine-readable manifest are in [art.js](../web/art.js). The preview draws those same functions. All artwork was created for YGGDRASIL. The owner retains control of licensing and reuse. The project includes no third-party image or sprite pack.

| Families and identifiers | Variants | Rendering use |
| --- | --- | --- |
| grass, clover, moss, leaf-litter | 3–5 each | Background details cached in terrain chunks |
| wildflower, fern, mushroom, shrub | 3–5 each | Small flora. Fern variants also texture woodland ground. |
| sapling, deciduous, evergreen, birch, willow | 4 each | Tree and sapling instances with one ground anchor |
| reeds, cattail, lily | 3 each | Banks and shallow water. Reeds also texture the banks. |
| stone, pebbles, log, stump, branch | 3 each | Terrain obstacle and ground decoration families |
| bridge, bench, fence, garden-bed | 2 each | Built and managed environment. The actual crossing uses a full-width Canvas deck matched to terrain. |
| birdhouse, note, gift | One base form each | Placed workshop piece, nearby owner note and supply gift. |
| squirrel, songbird, mouse, butterfly, frog | 3–5 each | Wildlife sprite and supported state mapping in the manifest |
| cat | 3 | Optional companion sprite with walking, following and resting poses |
| trail, river, riverbank, bridge deck | Terrain-driven | Authoritative manifest and chunk geometry drawn by [world.js](../web/world.js) |
| Hearth, Archive, Foundry, Fern Garden, commons, gate, furnishings, resident, visitor | Location-specific | Original Genesis Canvas designs retained and rendered by [world.js](../web/world.js) |

A sprite's anchor is its ground contact point. The renderer takes the simulation position, scale, variant, state and facing. A preview may choose a pose for inspection. The live renderer uses the entity's state for motion. Terrain decoration has no animation or independent actions. Populating the region and binding animal motion to simulation state are M03 work.
