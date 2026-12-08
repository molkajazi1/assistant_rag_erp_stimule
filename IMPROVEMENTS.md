# Improvements backlog

Improvement notes from the project owner, collected while building the POC, to schedule after it (or into a track when it fits). Each entry records the request, what the code does today, a proposed approach, and how its effect gets measured, so every improvement can show up in the before/after report.

Status values: **open** (noted), **planned** (assigned to a track or phase), **done** (merged, with the commit or PR).

---

## IMP-01 · Conversation history: save past sessions

- **Noted:** 2026-12-08, from track C's Streamlit UI.
- **Request:** the "New conversation" button wipes the open conversation and starts a blank one. Conversations should be **recorded**, so past sessions appear in a history list and can be reopened.
- **Today:** the chat lives only in Streamlit's `st.session_state` (`ui/app.py`). "New conversation" sets it to an empty list, so the previous conversation is lost, and a page refresh loses the current one too.
- **Proposed approach:**
  - Store conversations server-side, behind the API: one record per conversation (ID, title from the first question, created and updated times) with its messages (role, text, cited `source_ids`, clarification flag).
  - API endpoints: list conversations, get one, create, append a turn, delete.
  - UI sidebar: the list of past conversations; clicking one reopens it; "New conversation" saves the current one and opens a blank one; a delete action per conversation.
  - Storage: a SQLite file on a Docker volume for the POC; the database container planned in Phase 14 later (one container per part).
- **Measured by:** API tests (create, list, reopen, delete) and a UI check that a conversation survives "New conversation" and a page refresh.
- **Where:** after the POC, in the API + UI part (track C's files); the database container in Phase 14.
- **Status:** open

## IMP-02 · Conversation memory: use the history inside each session

- **Noted:** 2026-12-08, from track C's Streamlit UI.
- **Request:** inside a session, the conversation so far must be kept and passed with every question, so the assistant keeps the context ("and its due date?" after a question about INV-0057).
- **Today:**
  - The UI side is done: `ui/chat_client.py` sends the whole chat log as `history` with every `/query` call, and the API validates it.
  - The answering side isn't: `answer_query()` is still the placeholder and ignores `history`. The history is also lost on a page refresh (see IMP-01).
- **Proposed approach:**
  - **Track D3 (the agent):** use `history` in query understanding, to resolve follow-ups ("it", "that customer", "the second one") into a standalone question before retrieval, and to continue a clarify-first exchange (ARCHITECTURE.md §4c) on the second turn.
  - **Track A (generation):** the answer prompt already receives the history; check it stays grounded on the new evidence, not on earlier answers.
  - **Size limit:** keep the last N turns, or summarise older ones, so long sessions don't flood the context window (risk R5).
- **Measured by:** multi-turn golden entries (a question plus a follow-up whose answer depends on the first turn), each with a verifier, scored with and without history passed: the "before/after" for this feature.
- **Where:** track D3 (agent) and D2 (golden follow-up questions), then IMP-01 for persistence.
- **Status:** open
