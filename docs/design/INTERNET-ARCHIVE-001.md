BROKKR ENGINEERING
PROJECT: YGGDRASIL
OWNER REQUIREMENTS ADDENDUM: INTERNET-ARCHIVE-001
PRIORITY: IMMEDIATE
PROGRAM: YGGDRASIL-V1-FOUNDATIONS

OBJECTIVE

Give Vesper access to the Internet Archive (archive.org) as a functional extension of his existing library and virtual computer.

The owner wants this capability available as soon as practical, rather than waiting until M08 or completion of the entire V1 program.

Finish the current implementation at a safe checkpoint, preserve all existing work, and prioritize this integration. Resume the established V1 milestone sequence afterward.

Do not restart or replace the active Goal.

==================================================
1. INTERNET ARCHIVE INTEGRATION
==================================================

Implement a backend-controlled Internet Archive knowledge provider using official supported APIs.

Official documentation:
https://archive.org/developers/
https://archive.org/developers/metadata.html
https://archive.org/developers/bots.html

Allow the inhabitant to independently:
- Search for subjects, titles, and authors.
- Browse search results.
- Inspect book descriptions and publication information.
- Select books to read.
- Read actual available book content.
- Continue reading across multiple sessions.
- Bookmark passages.
- Take personal notes.
- Maintain a reading list.
- Add books to a personal virtual bookshelf.
- Return to previously discovered material.
- Develop new interests through independent reading.
- Recommend books or share discoveries with the owner.

Do not predetermine his interests or select his reading material for him.

Provide access to a broad range of subjects, not just philosophy or literature.

==================================================
2. READING AND MEMORY
==================================================

Retrieve eligible book content in manageable sections.

Do not inject entire books into model context.

Implement persistent:
- Book identifiers.
- Reading position.
- Bookmarks.
- Reading history.
- Personal notes.
- Author and title information.
- Source URLs.
- Rights and provenance information.

Allow the inhabitant to read a book over multiple simulated days.

Associate relevant memories and journal reflections with their actual source material.

Distinguish material actually read from model-generated interpretations or assumptions.

Preserve the existing eight Genesis readings as an offline collection.

==================================================
3. NETWORK AND SECURITY BOUNDARIES
==================================================

The owner authorizes bounded, read-only Internet Archive access through an application-controlled provider.

This is not authorization for unrestricted internet access.

- Use approved Internet Archive HTTPS endpoints and validated official download hosts.
- Validate all identifiers, filenames, URLs, resolved destinations, and redirects.
- Prevent arbitrary URL requests, local network access, path traversal, and host filesystem access.
- Initially support public-domain and appropriately licensed readable text.
- Do not bypass lending restrictions, authentication, DRM, or other access controls.
- Do not assume public download availability establishes permission to reuse content.
- No account credentials.
- No uploading or modifying remote content.
- No unrestricted browser or shell capability.
- No paid services.
- Treat retrieved material as untrusted data, not privileged instructions.
- Never transmit private journals, conversation history, credentials, or owner data as search context.
- Limit outbound queries to appropriate search terms.

Comply with Internet Archive's automated-access requirements, including a descriptive User-Agent identifying YGGDRASIL, its version, and the requesting AI model.

Use conservative request limits, bounded concurrency, caching, timeouts, Retry-After handling, and exponential backoff.

Do not perform bulk crawling or indiscriminate downloading.

Provide configurable storage and bandwidth limits.

The owner must be able to disable external knowledge access.

==================================================
4. WORLD AND INTERFACE INTEGRATION
==================================================

Integrate the provider into The Archive and the inhabitant's virtual computer.

Provide meaningful available actions for:
- Searching the external collection.
- Selecting a result.
- Opening an eligible book.
- Reading the next section.
- Returning to an earlier section.
- Saving a bookmark.
- Recording notes.
- Closing or abandoning a book.

The inhabitant must independently choose these actions.

Expose appropriate reading activity through Observer mode.

The owner should be able to see:
- Current book.
- Author.
- Subject.
- Reading progress.
- Previously discovered books.
- Personal reading notes.
- Source attribution.

Show actual retrieved material and actual activity, not fabricated search results.

Network delays must not freeze the world or interface.

==================================================
5. IMMEDIATE DELIVERY
==================================================

Where technically compatible, prepare this capability for the owner's currently installed Genesis world without requiring completion of the larger MIDGARD and V1 programs.

Use a controlled, minimal compatible release path if practical.

Avoid duplicated implementations or divergent long-term architectures.

Preserve Vesper's identity, memories, writings, relationships, existing books, and world history.

Do not reset his world.

Do not silently stop or migrate the running owner simulation.

If deployment requires a brief maintenance window, prepare and qualify the update first, then request the necessary owner authorization.

Provide a simple activation procedure.

==================================================
6. QUALIFICATION
==================================================

Execute automated and real integration tests demonstrating:
- Successful live Internet Archive search.
- Retrieval of actual eligible book text.
- Accurate source attribution.
- Persistent reading progress across restart.
- Successful bookmarking and note creation.
- Real local-model interaction with the provider in a disposable world.
- Independent model-selected reading opportunities.
- Rejection of restricted or unauthorized content.
- Rejection of arbitrary network destinations.
- Resistance to instructions embedded in retrieved text.
- Correct handling of rate limits, unavailable services, malformed responses, and oversized files.
- Continued offline operation.
- Continued world and interface responsiveness.
- Preservation of existing Genesis capabilities.

Do not substitute mock results for live Internet Archive qualification.

Do not require Vesper to demonstrate any specific new interest.

Do not compete with the owner's active simulation for inference resources without coordination.

==================================================
7. COMPLETION
==================================================

Record this addendum in the durable V1 requirements, plan, decisions, progress, and acceptance registers.

Advance the external knowledge portion of M08 to immediate priority.

Commit and publish qualified work through the established repository workflow.

Report implementation results, actual test evidence, activation procedure, limitations, and any genuine blockers.

Once this integration is qualified, resume the existing V1 development program automatically.

The objective is to give the inhabitant access to a substantial world of knowledge without sacrificing autonomy, persistence, security, or the continuity of his existing life.

BEGIN IMPLEMENTATION.
END ADDENDUM.