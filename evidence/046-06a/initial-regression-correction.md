# Initial resident-compute regression correction

The first post-hardening full resident-compute run completed 55 tests in 108.799 s and had one error in `PlayerTests.test_player_revision_is_separate_and_output_filtered`. Its test constructed an `Identity` without a runtime incarnation, which the new adapter now correctly refuses with `stale_runtime`. The owner-play fixture was changed to obtain its attributed context from the author adapter. The focused player suite then passed 3/3, and the subsequent full resident-compute suite passed 55/55 in 107.168 s.

The first full console transcript was overwritten when the same evidence path was reused for the corrected run. This note preserves the observed failure, diagnosis and correction; it is not represented as the original raw transcript.
