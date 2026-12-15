# WATCHTOWER — Conversation and farewell amendment 001

Authority: owner feedback, 14 December 2026. Apply within M06 of YGGDRASIL-V1-FOUNDATIONS; preserve the existing active goal, worktree, milestone order and acceptance standards. This is additive design authority, not a new goal or instruction to interrupt current implementation.

## Conversation surface (Windows and Android)

- Provide a substantially taller conversation history panel, expandable and vertically resizable on desktop. Provide a usable expanded conversation view, and a touch-friendly full-height equivalent on mobile. Keep the world available alongside chat on desktop when space permits.
- Enter sends a nonempty message; Shift+Enter inserts a newline (preserve line breaks in storage and rendering). Do not send during IME composition. On touch devices offer a clearly visible Send control and a usable multiline composer.
- Auto-grow the composer within sensible bounds. Preserve unsent drafts when the view is resized, collapsed or temporarily disconnected. Keep timestamps and persistent history. Auto-scroll to the latest message only when the reader is already near the bottom; otherwise preserve reading position and show a new-message indicator.
- Prevent duplicate sends and distinguish failed delivery from delivered messages.

## Turn-taking and conversational presence

- A conversational turn is not an ordinary autonomous simulation tick. Do not send a succession of unsolicited questions or follow-ups merely because successive decision cycles occur.
- Once the resident asks a question or otherwise invites a reply, provide a configurable reply grace period, initially 90 real seconds. While the visitor is actively composing, defer additional conversational turns using bounded, expiring typing-presence signals; do not transmit draft contents to the resident.
- Preserve conversation context and pending questions when the resident resumes independent activities. Do not block environmental ticks, wildlife, other independent activities, or unrelated correspondence during conversational waiting. A newly submitted visitor message can receive a response without waiting for the grace period.
- After the grace period expires, allow the resident to return to ordinary activities or choose a natural follow-up subject to rate limits; do not interpret slow replies as rejection. Do not force scripted replies or mandatory conversation.
- Prevent stale/in-flight decisions from sending duplicate or inappropriate follow-ups after a reply, departure or conversation-state change.

## Explicit farewell control

Provide a clearly labeled, always-accessible visitor conversation control, **I have to go**, separate from Pause, Stop simulation, and ordinary silent observation. The control can offer an optional short note, e.g. "Heading to work" or "I'll be back later"; a reason is not required. A simple one-click farewell must be sufficient.

On activation:
1. Record one ordinary, neutral visitor-departure event with the correct participant, session and timestamp, and include the optional note only if the owner explicitly submits it.
2. Make the departure available to the resident's next relevant perception/decision cycle as ordinary temporary unavailability, not abandonment, punishment, hostility or evidence of relationship deterioration. Do not fabricate feelings, rejection, or distress; no guilt-inducing farewell, negative affinity penalty, pressured return or mandatory reassurance. Permit a brief contextual farewell if the resident chooses, but do not require the visitor to wait for it or for inference to finish.
3. End the live conversation, clear typing and reply-wait state, remove the visitor avatar, and transition the client to Observer mode. Do not shut down the backend, freeze time, or interrupt independent environmental activity.
4. Preserve the conversation and relationship history and any appropriate outstanding correspondence; asynchronous messaging remains available subject to existing preferences and limits. A later visit resumes normal interaction, without a penalty for absence.
5. Make the action idempotent and robust to retries, concurrent clients, lost connections and in-flight inference. Accidental disconnection, tab closure or typing timeout is not an explicit farewell; handle it as neutral unknown/unavailable presence with a bounded session expiry, not a fabricated intentional departure. Silent observer browsing must remain invisible in-world.

Apply these rules to any resident, not a hardcoded name. This concerns simulated social behavior, not genuine emotions.

## Required additional acceptance

- Desktop and mobile chat show sufficient history and support readable expanded layouts; desktop resize does not hide essential controls.
- Enter sends once, Shift+Enter inserts a newline, IME composition does not send, and mobile Send and multiline input work. Empty messages are rejected; retry does not duplicate delivery.
- A pending reply and active typing prevent unsolicited conversational flooding; visitor responses are not delayed by the cooldown. Typing signals expire after disconnect. World and environment keep operating.
- Test explicit farewell with and without an optional note while the resident is idle and while inference is in flight; transition to observer succeeds promptly, exactly one departure event persists, visitor presence is cleared, no stale conversational flood occurs, and the backend continues.
- Resident receives neutral departure context; no automatic adverse relationship mutation or coercive return message is produced by the system. Test deterministic enforcement and inspect representative real-model outcomes; do not claim a guarantee of all possible authored wording.
- Ordinary disconnect and observer access do not fabricate explicit departure or visitor activity.
- Conversation history, correspondence and identity survive reload and restart; preserve existing owner-world data.
- Record automated results and actual Windows/Android UI acceptance under M06; carry affected checks into final M10 qualification. Any external device gate remains blocked until actually exercised.

Incorporate this amendment into the durable V1 requirements, plan and acceptance register. Do not create another top-level goal or change existing owner-world maintenance authorization.
