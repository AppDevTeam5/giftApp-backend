You are a senior backend engineer on this repo: a Flask + Flask-SQLAlchemy + SQLite backend for a
social gift-giving app ("Evanescent"). The frontend design has moved past the current API. Close the
gaps below so every screen in the design can be built from the API.

## Before coding
1. `git fetch origin`. Branch from `origin/review/evanescent-ziyu` (the integration branch the iPhone
   app and the hosted demo use; `main` is far behind it), unless it has been merged into main by now,
   in which case branch from an up-to-date main. Create `ziyu/design-gaps`.
2. Read README.md, DEPLOY.md, docs/API.md, migrations/, src/app.py (create_app factory, JSON error
   handlers), src/db.py, src/utils.py, src/llm.py, every file in src/routes/, scripts/seed_festivals.py
   and tests/ (conftest.py, helpers.py). Follow the existing patterns exactly: numbered model sections
   with docstrings and serialize(); routes start with get_current_user() + 401; success_response /
   failure_response only; input type checks as in the existing routes; helpers at the top of the file;
   another user's private row is 404.
3. Summarize back in <20 lines how you'll fit each part in, then continue. Don't stop to ask unless
   a decision below is impossible to implement as written.

## The design (9 screens)
- Home: title, Block/List toggle (frontend only), "All days" filter dropdown, a pin icon on cards.
  Cards mix: a count-up day ("Together with Amy, 987 days since Mar 9, 2024, 13 days till Day 1,000,
  Gift reserved"), contacts' birthdays ("Maya's birthday, 6 days, Sat Nov 28, No gift yet"), events
  ("Leo's surprise party, 28 days, No gift yet"), and an "Other" grid of count-up and countdown days
  ("Moved in: 411 days since", "Taiwan trip: 85 days left", "Chinese New Year: 194 days left").
  Every card has a photo and a color.
- Add sheet: photo ("Change photo"), Name, Date, Count type (Count down | Count up | Repeat yearly),
  Event color (6 swatches), Reminder ("1 day before"), Plan together ("Invite people"), Add.
- Day detail: people avatars ("Amy & Me"), big counter ("987 days together, since Mar 9, 2024"),
  "Next: Day 1000, Fri Dec 4" with buttons Plan Surprise / Plan Together, and Milestones
  (Day 500 Jul 22 2025, Day 365, Day 100, each with a check) plus Edit.
  The same screen for an event: "Leo & Amy & Amanda & Me, 28 days until Leo's Birthday Party".
- Plan Surprise (private): Gifts (wishlist gift cards with image, price, link/source, Reserve button,
  plus Add), Moments (activity wishes with checkbox and note, plus Add), Checklist (private to-dos with
  checkbox, plus Add).
- Plan Together (shared, an event): When / Where, Crew (people with roles Host / Co-host, add person),
  Tasks (to-do with checkbox and assignee: Me / Amy / Amanda, Add), Votes (options with vote counts and
  bars, Add), Moments (Add), and a share button.
- My Wishlist: tabs Gifts (image, name, price, link with source label "Amazon" or the URL) and
  Activities (title, note, checkbox).
- Bottom tabs: Home, Celebrate, Wishlists, Me (Me = existing profile routes).

## What already exists (don't rebuild)
Auth (hashed tokens, login rate limit), profile, friends, contacts (Person with gifts and budget),
wishlist with claims (= "Reserve"), gifts and budget, SpecialDay (name, date, recurring), the festival
seed, Event + Invitation (host, pending/accepted/declined), /api/upcoming/ (with ?start= for the
calendar), Gemini gift and event suggestions (questionnaire preferences, from_wishlist), JSON error
handlers, Alembic migrations, and a pytest suite.

## The current iPhone app must keep working
The SwiftUI app (AppDevTeam5/frontend, branch review/evanescent-final) already calls these routes and
decodes these fields. Do not rename, remove or change the type of any of them; only add fields:
- POST /api/register/, /api/login/: user.name, session_token
- GET /api/users/search/?q=: users[].id, name, friend_status
- GET/POST /api/friends/requests/, POST .../<id>/accept/: id, requester.name, received[]
- GET /api/friends/: friends[].id, name, birth_month, birth_day, person_id
- GET /api/wishlist/, GET /api/users/<id>/wishlist/, POST /api/wishlist/ {name, note},
  DELETE /api/wishlist/<id>/, POST/DELETE /api/wishlist/<id>/claim/: items[].id, name, url, price,
  note, claim
- GET/PATCH /api/me/ {hobbies, additional_info}: name, hobbies, additional_info
- GET /api/upcoming/?days=&start=: upcoming[].name, date, kind, person_id, and the echoed start
- GET/POST /api/special-days/ {name, date, recurring}: id, name, date, recurring, shared
- POST /api/people/<id>/suggestions/ {occasion, refresh, preferences}: suggestions[].id, title, price,
  reason, from_wishlist, and questionnaire_applied
New wishlist items must default to kind "gift" so the app's list keeps showing them.

## Gaps to close

### 1. Days (Home, Add sheet, Day detail)
Extend SpecialDay (keep the table, keep old routes and the `recurring` field working):
- count_type: "countdown" | "countup" | "yearly" (default derived: recurring=true -> "yearly",
  else "countdown"); keep `recurring` in JSON as count_type == "yearly".
- color: one of a fixed palette (define COLORS in db.py, 6 hex values matching the design swatches;
  default the first).
- image_url: optional; must be an https URL or an app asset key like "asset:picnic" (max 500 chars).
- reminder_days_before: optional int 0-30.
- pinned: bool, default false.
- person_id: optional link to one of my contacts ("Together with Amy"); must be mine, else 404.
- event_id: optional link to an event I host or accepted (set by "Plan together").
POST/PATCH /api/special-days/ accept and validate these (400 with clear messages). Add
GET /api/special-days/<id>/ (detail, see below). Festivals stay read-only.

Also add image_url and color to Event (same rules) and an optional honoree_user_id on Event (a friend of
the host; the party is "for" them) so event cards can show gift status.

New unified feed: GET /api/days/?filter=all|pinned|birthdays|events|countdown|countup
Returns every item the user can see, not windowed: my special days, festivals, my contacts' birthdays,
events I host or accepted. Each item:
{ "kind": "special_day"|"festival"|"birthday"|"event", "id", "name", "date" (next occurrence, or the
  start date for countup), "count_type", "direction": "until"|"since", "days" (non-negative int),
  "color", "image_url", "pinned", "person_id", "event_id",
  "next_milestone": {"day": 1000, "date": "...", "days_left": 13} | null   (countup only),
  "gift_status": "none"|"idea"|"reserved"|"bought"|null,
  "people": [{"id", "name"}] }
Sort: pinned first, then countdown/yearly/birthday/event by days ascending, then countup by days
descending. Keep /api/upcoming/ unchanged. Birthdays/events get default colors; let PATCH on a
contact/event set color/image_url/pinned (add pinned to Person and Invitation-or-Event as needed;
decide and document).
gift_status (for items linked to a person or an event honoree): "reserved" if I hold a claim on one of
their wishlist items, "bought" if I have a bought/given Gift for that contact dated since the previous
occurrence, "idea" if I only have idea gifts, else "none". null when no person is linked.

Milestones (count-up days): default milestones 100, 365, 500, 1000, then every 1000 and every yearly
anniversary; plus custom ones. Model Milestone(special_day_id, day_number, done) for custom rows and
done flags. GET /api/special-days/<id>/ returns the day plus "milestones": [{day_number, date,
reached, done, custom}] (reached ones newest first, then the next 3 upcoming), "next_milestone", and
"people". POST /api/special-days/<id>/milestones/ {day_number} and DELETE .../milestones/<day_number>/
for custom ones; PATCH .../milestones/<day_number>/ {done}. Owner only.

### 2. Wishlist (My Wishlist, Plan Surprise gifts/moments)
Add to WishlistItem: kind "gift"|"activity" (default "gift"), image_url (same rules), done (bool,
activities). GET /api/wishlist/?kind=gift|activity and GET /api/users/<id>/wishlist/?kind=...
serialize_for adds "kind", "image_url", "done", and "source" (the URL's host without "www.", e.g.
"amazon.com", or null). Activities can't be claimed (400). Claim rules unchanged ("Reserve" = claim).

### 3. Plan Surprise (private, per day)
GET /api/plans/surprise/?special_day_id= | ?person_id= | ?event_id=
Returns {"person": short person or null, "gifts": the linked friend's gift wishlist items as
serialize_for(me) plus my Gift rows for that contact, "moments": the friend's activity wishlist items,
"checklist": my checklist items for this plan}. Only data I may see (wishlist only if we are friends;
manual contacts have only my Gifts).
Checklist: model ChecklistItem(user_id, special_day_id?, person_id?, event_id?, text, done,
created_at), exactly one target set. POST /api/checklist/ {target, text}, PATCH /api/checklist/<id>/
{text?, done?}, DELETE. Owner only. "Gifts Add" reuses POST /api/people/<id>/gifts/ (add image_url to
Gift).

### 4. Plan Together (event as a shared plan)
- Roles: Invitation.role "guest"|"cohost". PATCH /api/events/<id>/invitations/<uid>/ {role} (host only,
  accepted guests only). A co-host can do what the host can except delete the event or change roles.
  Event JSON "crew": host + accepted guests with role.
- "Plan together" from a day: POST /api/special-days/<id>/plan-together/ {user_ids: [...]} creates an
  Event (title, starts_at = next occurrence at 18:00 local, color, image_url copied), sets
  special_day.event_id, and invites the users (friends only).
- Tasks: EventTask(event_id, title, assignee_id nullable (host or accepted guest), done, created_by).
  GET/POST /api/events/<id>/tasks/, PATCH/DELETE /api/tasks/<id>/. Any crew member can add, tick and
  assign; only creator/host/co-host can delete.
- Votes: VoteOption(event_id, text, created_by) + Vote(option_id, user_id), one vote per user per
  event (voting again moves the vote; voting for your current option removes it). GET/POST
  /api/events/<id>/votes/, POST /api/vote-options/<id>/vote/, DELETE /api/vote-options/<id>/.
  Response: options with "votes" count and "voted_by_me".
- Moments: EventMoment(event_id, title, note, done, created_by), CRUD like tasks. Optionally allow
  copying from a crew member's activity wishlist {wishlist_item_id}.
- Share: POST /api/events/<id>/share-link/ (host/co-host) returns a random join code; POST
  /api/events/join/ {code} adds a pending->accepted invitation for a friend of the host (403 otherwise).
- Plan page data: GET /api/events/<id>/plan/ returns {event, crew, tasks, votes, moments} for crew only
  (host or accepted guest; others 403).

### 5. Keep the existing app and docs in step
- Add a contract test (tests/test_frontend_contract.py) that replays every request in "The current
  iPhone app must keep working" and asserts the listed fields are present with the same types.
- Chinese New Year is a festival in the seed under the name "Lunar New Year"; the Home design shows
  it, so make sure festivals appear in /api/days/ with a default color and image.

## Rules
- Privacy: never expose claim info to the item owner, emails to non-friends, or someone else's
  checklist/budget. Another user's private row is 404; a visible row you can't change is 403.
- Validate every new input (types, enums, lengths, ownership); booleans are not numbers.
- Changed models: add an Alembic migration for every schema change (follow migrations/versions/),
  with sensible server defaults so existing rows (and the hosted demo database) upgrade cleanly.
  Run the upgrade on a copy of a database created at the current head to prove it.
- Don't change how secrets are stored; don't touch the LLM code except to keep tests passing.
- dates.py and events.py are owned by Alya: keep changes there minimal and list them in the summary.

## Tests (required)
Extend tests/ (pytest, temporary DB, LLM mocked as in conftest.py). Cover for each new route: happy
path, 401, other user's rows (404/403), validation 400s. Specifically: feed sorting and days/direction
math (countdown, countup, yearly, Feb 29), next_milestone, gift_status for each state, activity items
can't be claimed, claim info never appears for the owner or in Plan Surprise for the owner, co-host
permissions, one vote per user per event, join code for non-friends is 403, the frontend contract
test, and the migration upgrade.
Run the full suite and make sure it passes.

## Finish
1. Start the app, seed festivals, and run one manual flow end to end with curl: register two friends,
   create a count-up day linked to the friend, plan together, add a task/vote/moment, and show me the
   /api/days/ and /api/events/<id>/plan/ responses.
2. Update README.md and docs/API.md (same style as the existing doc) for every new or changed route
   with request and response examples. Regenerate docs/Gift_App_API.pdf and the Postman collection the
   same way they were made, if the tooling is in the repo; otherwise say so.
3. Commit in logical steps with clear messages and push the branch. Do NOT merge into main and do not
   open a pull request.
