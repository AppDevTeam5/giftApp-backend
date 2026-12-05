# Gift App API

Base URL locally: `http://localhost:8000`

The body of every response is JSON. The `Content-Type` header is `text/html`, because the helpers return a JSON string rather than Flask's `jsonify`. Parse the body as JSON anyway.

An error is always:

```json
{"error": "message"}
```

| Status | When |
| --- | --- |
| 400 | Missing or invalid input |
| 401 | Missing, unknown, or expired session (or a bad update token) |
| 403 | Signed in, but not allowed to do this |
| 404 | Unknown URL, or a row you are not allowed to know about |
| 405 | Method the URL does not allow. Body is `{"error": "Method not allowed"}` |
| 409 | The row already exists (duplicate account, friend, claim, invite) |
| 429 | Too many failed logins, or the daily suggestion limit |
| 500 | Unexpected crash (`{"error": "Internal server error"}`), or the database did not answer the health check |
| 503 | The suggestion model is unset, timed out, or returned invalid JSON |

An unknown URL is `{"error": "Not found"}` with status 404.

Protected routes expect:

```
Authorization: Bearer <session_token>
```

`POST /api/session/` is the exception: send the update token as the Bearer token.

Dates are `"YYYY-MM-DD"`. Event times are local `"YYYY-MM-DDTHH:MM:SS"` with no `Z` and no numeric offset. A date-only value or a time with a zone is 400.

Text fields must be JSON strings when they are sent. A number or a list is 400 (`"<field> must be a string"`). JSON `null` means "not sent" for optional text.

Emails are trimmed and stored lowercase. Login does not care about case.

Session and update tokens are `secrets.token_urlsafe(32)` strings. The response contains the raw token. The database stores `sha256` hex of that token. Sending the stored digest as the Bearer token does not log you in.

## Health

### `GET /`

No login. Runs `SELECT 1`.

```json
{"status": "ok"}
```

If the database does not answer: 500 `{"error": "Database unavailable"}`.

## Accounts

### `POST /api/register/`

No login. Body:

```json
{"email": "ada@example.com", "password": "secret123", "name": "Ada", "birth_month": 12, "birth_day": 10, "birth_year": 1998}
```

`birth_year` is optional. `201` returns the user plus tokens:

```json
{
  "user": {
    "id": 1,
    "email": "ada@example.com",
    "name": "Ada",
    "birth_month": 12,
    "birth_day": 10,
    "birth_year": 1998,
    "mbti": null,
    "hobbies": null,
    "additional_info": null,
    "yearly_budget": 0.0
  },
  "session_token": "<raw token>",
  "session_expiration": "2026-12-04T17:00:00.000000",
  "update_token": "<raw token>"
}
```

The user object never includes the password or the token digests. `session_expiration` is one day out and uses Python's `isoformat()` (it can include microseconds).

Errors: 400 missing fields, a non-string field, an email that does not look like an email, or an invalid birthday. 409 `An account with this email already exists`.

### `POST /api/login/`

No login. Body: `{"email", "password"}`. `200` has the same shape as register.

A wrong password, including an unknown email, is 401 `Incorrect email or password`. The first four failures for that normalized email in a 15 minute window are 401. The fifth failure, and every later attempt in that window, is 429 `Too many failed login attempts. Try again later`, even when the password is then correct. A successful login deletes the counter. A missing password or a malformed email is 400 and is not counted. The counter is a `login_attempt` row, so the gunicorn workers share it.

### `POST /api/session/`

Bearer token is the **update** token, not the session token. `200`:

```json
{"session_token": "<new>", "session_expiration": "...", "update_token": "<new>"}
```

Both old tokens stop working. 401 `Missing update token` or `Invalid update token`.

### `POST /api/logout/`

Session required. Sets the session expiration to now. `200` `{"message": "Logged out"}`. The update token can still refresh the session.

## Profile

Session required.

### `GET /api/me/`

The full user object from register.

### `PATCH /api/me/`

Any of `name`, `birth_month`, `birth_day`, `birth_year`, `mbti`, `hobbies`, `additional_info`, `yearly_budget`. Email in the body is ignored. `200` is the full user.

`name` cannot be empty. `yearly_budget` is a number of 0 or more (a boolean is rejected). An invalid birthday is 400.

### `GET /api/users/<id>/`

- Yourself: the full user object, no `friend_status`.
- A friend: `id`, `name`, birthday fields, `mbti`, `hobbies`, `additional_info`, and `friend_status` `"friends"`. No email and no `yearly_budget`.
- Anyone else: `id`, `name`, and `friend_status` (`"request_sent"`, `"request_received"`, or `null`).

404 `User not found`.

## Friends

Session required.

`friend_status` is `"friends"`, `"request_sent"`, `"request_received"`, or `null`.

### `POST /api/friends/requests/`

Body `{"user_id": 2}`. `201`:

```json
{"id": 1, "requester": {"id": 1, "name": "Ada"}, "addressee": {"id": 2, "name": "Grace"}, "status": "pending"}
```

400 missing `user_id`, or adding yourself. 404 `User not found`. 409 already friends, request already sent, or `This user already sent you a request. Accept it instead.`

### `GET /api/friends/requests/`

```json
{"received": [], "sent": []}
```

Each item is the request object above.

### `POST /api/friends/requests/<id>/accept/`

Only the addressee, and only while it is pending. `200` is the request object with `"status": "accepted"`. Both users get a linked contact. A manual contact with the same name and birth month and day is reused, and its gifts stay.

404 `Friend request not found`. 403 `Only the receiver can answer this request`. 400 `This request was already answered`.

### `POST /api/friends/requests/<id>/decline/`

Deletes the row. `200` `{"message": "Friend request declined"}`. Same 404, 403, and 400 as accept.

### `GET /api/friends/`

```json
{"friends": [{"id": 2, "name": "Grace", "birth_month": 12, "birth_day": 9, "person_id": 1}]}
```

`person_id` is your contact linked to that friend. Sorted by name.

### `DELETE /api/friends/<user_id>/`

`200` `{"message": "Friend removed"}`. Both linked contacts become manual contacts and keep gifts and budgets. Wishlist claims between the two users are released. Pending and accepted invitations in either direction are deleted. A declined invitation stays.

404 `User not found` or `You are not friends with this user`.

### `GET /api/users/search/?q=ada`

Up to 20 users, excluding yourself, matched on name or email.

```json
{"users": [{"id": 2, "name": "Grace", "friend_status": null}]}
```

400 `Missing search text q`.

## Contacts

Session required. A contact is a `Person`: someone you save by hand, or the row created when you become friends.

A contact object:

```json
{
  "id": 1,
  "linked_user_id": null,
  "name": "Sam",
  "birth_month": 3,
  "birth_day": 4,
  "birth_year": null,
  "mbti": null,
  "hobbies": null,
  "additional_info": null,
  "budget": null,
  "relationship": null,
  "color": null,
  "image_url": null,
  "pinned": false,
  "gifts": []
}
```

For a linked contact, the profile fields come from the friend's account and stay up to date. `gifts` is the short gift form (`id`, `name`, `price`, `status`, `url`, `image_url`, `date`). `color` is a hex swatch or null. `image_url` is an `https` URL, an `asset:` name, or null. `pinned` is a boolean.

### `GET /api/people/`

`{"people": [...]}` sorted by name. The list items omit `gifts`.

### `POST /api/people/`

`name`, `birth_month`, and `birth_day` are required. Optional: `birth_year`, `mbti`, `hobbies`, `additional_info`, `budget`, `relationship`, `color`, `image_url`, `pinned`. `201` is the contact.

400 missing name or birthday, invalid birthday, a non-string text field, or `budget must be a number of 0 or more`.

### `GET /api/people/<id>/`

The contact, including gifts. 404 `Contact not found` for another user's contact.

### `PATCH /api/people/<id>/`

Same fields as create. `200` is the contact.

A linked contact rejects profile fields (`name`, birthday, `mbti`, `hobbies`, `additional_info`). `budget`, `relationship`, `color`, `image_url`, and `pinned` can still change. Sending a profile field is 400 `This contact's profile comes from your friend's account; only budget and relationship can be changed`.

### `DELETE /api/people/<id>/`

`200` is the contact that was deleted, including its gifts. 400 `This contact is linked to a friend; remove the friend first`.

## Wishlist

Session required. The owner of an item never sees a `claim` key.

An item:

```json
{"id": 1, "name": "Mug", "url": "https://www.amazon.com/mug", "price": 12.0, "note": null, "kind": "gift", "image_url": null, "done": false, "source": "amazon.com"}
```

`kind` is `gift` or `activity`. A new item is a gift when `kind` is omitted. `done` is only for activities. `source` is the link's host without a leading `www.`, or null.

A friend also gets `"claim": null`, `"by_you"`, or `"by_someone"`. The owner never gets `claim`, including on Plan Surprise.

### `GET /api/wishlist/`

`{"items": [...]}` with no claim key. Optional `?kind=gift` or `?kind=activity`. A bad kind is 400 `kind must be gift or activity`.

### `POST /api/wishlist/`

`name` is required. Optional `url`, `price`, `note`, `kind`, `image_url`, `done`. `201` is the item. `done: true` on a gift is 400 `done is only for activities`.

### `PATCH /api/wishlist/<id>/`

Edits your item. 403 `This is not your wishlist item`. 404 `Wishlist item not found`.

### `DELETE /api/wishlist/<id>/`

`200` is the deleted item.

### `GET /api/users/<id>/wishlist/`

Friends only. Optional `?kind=gift` or `?kind=activity`, same 400 as your own list.

```json
{"owner": {"id": 2, "name": "Grace"}, "items": []}
```

403 `You can only see your friends' wishlists`.

### `POST /api/wishlist/<id>/claim/`

Claim a friend's gift. An activity is 400 `Activities cannot be claimed`. `200` is the item with `"claim": "by_you"`.

400 `You cannot claim your own wishlist item`. 403 `You can only claim items of your friends`. 409 `You already claimed this item` or `Someone already claimed this item`.

### `DELETE /api/wishlist/<id>/claim/`

Gives the item back. 403 `You have not claimed this item`.

## Gifts and budget

Session required. A gift belongs to one of your contacts. `status` is `"idea"`, `"bought"`, or `"given"`. Only bought and given gifts with a price and a date in that year count as spent. A bought or given gift with no date is dated today. Spending equal to the budget is not over budget.

A gift:

```json
{
  "id": 1,
  "name": "Mug",
  "price": 12.0,
  "status": "idea",
  "url": null,
  "image_url": null,
  "date": null,
  "person": {"id": 1, "name": "Sam", "birth_month": 3, "birth_day": 4}
}
```

Bought and given gifts also include `person_over_budget` and `over_yearly_budget` booleans.

### `POST /api/people/<id>/gifts/`

`name` is required. Optional `price`, `status` (default `"idea"`), `url`, `image_url`, `date`. `201` is the gift. 404 `Contact not found`.

### `PATCH /api/gifts/<id>/`

Any of those fields. 404 `Gift not found` when it is not yours.

### `DELETE /api/gifts/<id>/`

`200` is the deleted gift.

### `GET /api/budget/?year=2026`

`year` is optional and defaults to this year. A non-numeric year is 400 `year must be a number like 2026`.

```json
{
  "year": 2026,
  "yearly_budget": 0.0,
  "spent": 0.0,
  "remaining": 0.0,
  "over_budget": false,
  "people": []
}
```

`people` lists contacts that have a budget or spending that year, highest spent first. Each has `person` (short contact), `budget`, `spent`, `remaining`, and `over_budget`. A contact with no budget and no spending is left out.

## Dates

Session required.

### `GET /api/upcoming/?days=30`

`days` defaults to 30 and must be an integer from 0 to 366. `abc`, `3.5`, or an empty value is 400 `days must be a number from 0 to 366` (it does not fall back to 30).

```json
{"upcoming": [{"kind": "birthday", "name": "Sam's birthday", "date": "2026-12-20", "days_left": 17, "person_id": 1}]}
```

`kind` is `birthday`, `special_day`, `festival`, or `event`. Every item includes `person_id` (null when the card is not tied to one of your contacts). Birthdays and recurring special days use month and day; February 29 is February 28 in a non-leap year. Events are ones you host or have accepted. Sorted by date, soonest first. The window is today through today plus `days`, inclusive. Supply `start=YYYY-MM-DD` to browse a different date window. The response echoes the requested `start` and `days_left` stays relative to today.

### `GET /api/special-days/`

Your special days and the shared festivals.

```json
{
  "special_days": [{
    "id": 1,
    "name": "Christmas",
    "date": "2026-12-25",
    "recurring": true,
    "shared": true,
    "count_type": "yearly",
    "color": "#F28B82",
    "image_url": null,
    "reminder_days_before": null,
    "pinned": false,
    "person_id": null,
    "event_id": null
  }]
}
```

`shared` is true when `user_id` is null. `recurring` is true only when `count_type` is `yearly`. Older rows with no `count_type` read as `yearly` when `recurring` was true, and `countdown` otherwise.

`color` is one of `#F28B82`, `#FBBC04`, `#81C995`, `#78D9EC`, `#A7C0F2`, `#C5B4E3`. The first is the default. `image_url` is an `https` URL, `asset:` plus 1–64 letters, digits, `_` or `-`, or null. `http` is rejected. `reminder_days_before` is an integer from 0 to 30, or null.

### `POST /api/special-days/`

`name` and `date` (`YYYY-MM-DD`) are required. `recurring` defaults to true and must be a boolean. `count_type` is `countdown`, `countup`, or `yearly`. Sending both and disagreeing is 400 `recurring must match count_type`. Optional `color`, `image_url`, `pinned`, `reminder_days_before`, `person_id`, `event_id`. `person_id` must be your contact (404 `Contact not found`). `event_id` must be an event you host or have accepted (404 `Event not found`). `201` is the special day. A name of only spaces is 400 `Missing name or date`.

### `DELETE /api/special-days/<id>/`

`200` is the deleted day. Shared festivals, days owned by another user, and missing days all return 404 `Special day not found`.

Shared festivals are loaded with `python scripts/seed_festivals.py`. Fixed dates are one recurring row. Moving dates for 2026 and 2027 are one row per year. Running it twice does not insert duplicates.

## Events

Session required. Event times are local `YYYY-MM-DDTHH:MM:SS`.

A short event is `{"id", "title", "starts_at"}`. A full event adds `location`, `description`, `host` (`{"id", "name"}`), `invitations`, `color` (default `#81C995`), `image_url`, `pinned`, `honoree` (`{"id", "name"}` or null), and `crew`.

`crew` is the host (`"role": "host"`) plus every accepted guest (`"role": "guest"` or `"cohost"`). The host's pin is what guests see. `join_code` is not on the normal event. It is returned by the share-link route and on the plan payload for the host and co-hosts.

An invitation inside an event:

```json
{"id": 1, "receiver": {"id": 2, "name": "Grace"}, "status": "pending", "role": "guest"}
```

An invitation in your list:

```json
{"id": 1, "event": {"id": 3, "title": "Dinner", "starts_at": "2027-09-01T19:00:00"}, "status": "pending"}
```

`status` is `pending`, `accepted`, or `declined`.

The host can always see the event. A pending or accepted guest can see it. A declined guest gets 403 `You are not part of this event`.

### `GET /api/events/`

```json
{"hosting": [], "going": []}
```

Short events, soonest first. `going` is events whose invitation you accepted.

### `POST /api/events/`

`title` and `starts_at` are required. Optional `location`, `description`, `color`, `image_url`, `pinned`, and `honoree_user_id`. The honoree must be a friend (400 `The honoree must be a friend`, 404 `User not found`). `201` is the full event. 400 `Missing title or starts_at` or `starts_at must be YYYY-MM-DDTHH:MM:SS`.

### `GET /api/events/<id>/`

The full event. 404 `Event not found`. 403 if you are not the host and you have not been invited, or you declined.

### `PATCH /api/events/<id>/`

Host or co-host. A guest still gets 403 `Only the host can do this`. An empty title is 400 `title cannot be empty`. Same optional fields as create.

### `DELETE /api/events/<id>/`

Host only. Deletes invitations too. `200` is the short event.

### `POST /api/events/<id>/invitations/`

Host or co-host. Body `{"user_id": 2}`. The user must be a friend. `201` is the invitation inside the event. A new invitation has `"role": "guest"`.

400 `Missing user_id` or `You are already the host`. 403 `You can only invite your friends`. 404 `User not found`. 409 `This user is already invited`.

Inviting someone who declined sets the same row back to `pending` and returns `200`, not 201.

### `DELETE /api/events/<id>/invitations/<user_id>/`

Host or co-host. Cancels the invitation. `200` is the invitation. 404 `This user is not invited`.

### `PATCH /api/events/<id>/invitations/<user_id>/`

Host only. Body `{"role": "guest"}` or `{"role": "cohost"}`. The guest must already have accepted. `200` is the invitation. 400 `role must be guest or cohost` or `Only an accepted guest can have a role`. A co-host cannot change roles.

### `GET /api/invitations/?status=pending`

Invitations you received, soonest event first. `status` is optional. A bad status is 400 `status must be pending, accepted or declined`.

```json
{"invitations": []}
```

### `POST /api/invitations/<id>/accept/`

Only a pending invitation can be accepted. An invitation already answered returns 409.

You become a guest. `200` is the invitation in list form. 404 `Invitation not found`. 403 `Only the receiver can answer this invitation`.

### `POST /api/invitations/<id>/decline/`

A repeated decline returns 409. An accepted invitation can still be declined to leave the event.

Also used to leave after accepting. Same errors as accept.

Removing a friend deletes pending and accepted invitations between you. Declined rows stay, and that person can no longer open the event.

## Home feed

Session required. This is the full list, not the upcoming window. `GET /api/upcoming/` is unchanged apart from `person_id` on every item.

### `GET /api/days/?filter=all`

`filter` is `all` (default), `pinned`, `birthdays`, `events`, `countdown`, or `countup`. Anything else is 400.

```json
{
  "days": [{
    "kind": "special_day",
    "id": 4,
    "name": "Together",
    "date": "2024-03-23",
    "count_type": "countup",
    "direction": "since",
    "days": 987,
    "color": "#F28B82",
    "image_url": null,
    "pinned": false,
    "person_id": 2,
    "event_id": null,
    "next_milestone": {"day": 1000, "date": "2027-01-03", "days_left": 13},
    "gift_status": "none",
    "people": [{"id": 2, "name": "Grace"}]
  }]
}
```

`kind` is `special_day`, `festival`, `birthday`, or `event`. `direction` is `until` or `since`. `days` is never negative. A count-up's `date` is the start date and `days` is how many days have passed. Everything else counts down to the next date (`days` is 0 on the day). February 29 uses February 28 in a non-leap year.

Pinned cards come first. Inside that, countdowns, yearly dates, birthdays, and events are soonest first. Count-ups are the longest stretch first.

`gift_status` is null when no contact is linked. Otherwise `reserved` if you hold a claim on that friend's gift, else `bought` if a bought or given gift is dated on or after the previous occurrence, else `idea`, else `none`. A future one-off countdown or event has no previous occurrence, so a bought gift does not match until the date has arrived. For an event, the contact is your Person linked to `honoree_user_id`.

`people` is the linked contact for a special day or birthday. For an event it is the host and accepted guests, and those `id`s are user ids. Festivals have `[]`. Festivals use color `#78D9EC` and image `asset:festival` when they have none stored. Birthdays default to `#FBBC04` and `asset:birthday`. Events default to `#81C995` and `asset:event`.

### `GET /api/special-days/<id>/`

One of your days, plus `milestones`, `next_milestone`, and `people`. A festival or someone else's day is 404 `Special day not found`.

Count-up milestones include 100, 365, 500, every 1000, and each yearly anniversary (February 29 lands on February 28). The list is reached milestones newest first, then the next three. `next_milestone` is null unless `count_type` is `countup`.

### `PATCH /api/special-days/<id>/`

Same fields as create. Only the keys you send change. 404 for a festival or someone else's day.

### `POST /api/special-days/<id>/milestones/`

Body `{"day_number": 42}`. `201` is `{"day_number": 42, "custom": true, "done": false}`. A default number, or one that already exists, is 409 `That milestone is already on this day`.

### `PATCH /api/special-days/<id>/milestones/<day_number>/`

Body `{"done": true}`. Works for a default milestone too. `200` is `{day_number, done, custom}`. 404 `Milestone not found` when the number is neither a default nor one you added. `done` must be a boolean.

### `DELETE /api/special-days/<id>/milestones/<day_number>/`

Deletes a custom milestone. A default one is 404 `Milestone not found`.

### `POST /api/special-days/<id>/plan-together/`

Body `{"user_ids": [2, 3]}`. All of them must be friends, and none of them you. One failure rejects the whole list and creates nothing. 409 `This day already has a plan` when `event_id` is already set. `201` is the full event. The title is the day name. `starts_at` is the next occurrence at 18:00 local, or the next count-up milestone at 18:00. Color and image are copied. The invited users are pending guests.

## Plan Surprise

Session required. Private to the caller.

### `GET /api/plans/surprise/?special_day_id=1`

Set exactly one of `special_day_id`, `person_id`, or `event_id`. Otherwise 400 `Set exactly one of special_day_id, person_id or event_id`.

```json
{"person": {"id": 2, "name": "Grace", "birth_month": 5, "birth_day": 17}, "gifts": [], "moments": [], "checklist": []}
```

`gifts` mixes the friend's gift-kind wishlist items (same shape as the wishlist, with `claim` only when you are not the owner) and your own Gift rows for that contact (the gift shape, including `person`). `moments` is the friend's activity items. A contact who is not a friend on the app contributes only your Gift rows. The day, contact, or event must be yours (or an event you host or accepted). Otherwise 404.

### `POST /api/checklist/`

```json
{"text": "Buy cake", "target": {"special_day_id": 1}}
```

`target` has exactly one of `special_day_id`, `person_id`, or `event_id`. `201` is `{id, text, done, special_day_id, person_id, event_id}`. `text` is required and at most 500 characters.

### `PATCH /api/checklist/<id>/`

`text` and `done`. Owner only. 404 `Checklist item not found`.

### `DELETE /api/checklist/<id>/`

`200` is the deleted row. Owner only.

## Plan Together

Session required. The crew is the host and accepted guests. A pending guest is 403 `Only the crew can do this`. A missing event is 404.

### `GET /api/events/<id>/plan/`

```json
{"event": {}, "crew": [], "tasks": [], "votes": [], "moments": []}
```

Host and co-host also get `join_code` (null until a link is minted).

### `GET /api/events/<id>/tasks/` and `POST /api/events/<id>/tasks/`

Any crew member. Post body `{"title": "Cake", "assignee_id": 2}`. `assignee_id` is optional and must be the host or an accepted guest. `201` is the task: `{id, title, done, assignee, created_by}`. `assignee` is `{id, name}` or null.

### `PATCH /api/tasks/<id>/` and `DELETE /api/tasks/<id>/`

Any crew member can change `title`, `done`, or `assignee_id` (`null` clears it). Only the creator, host, or co-host can delete. A guest who did not create it gets 403 `Only the creator, host, or co-host can delete this`.

### `GET /api/events/<id>/votes/` and `POST /api/events/<id>/votes/`

Post body `{"text": "Saturday"}`. `201` is `{id, text, votes, voted_by_me}`. The list is `{"options": [...]}`. Each option adds `created_by`.

### `POST /api/vote-options/<id>/vote/`

One vote per user per event. Voting a different option moves the vote. Voting the current option removes it. `200` is `{"options": [...]}`.

### `DELETE /api/vote-options/<id>/`

Creator, host, or co-host. `200` is `{"id": 1}`.

### `GET /api/events/<id>/moments/` and `POST /api/events/<id>/moments/`

Post `{"title": "Toast", "note": null}` or `{"wishlist_item_id": 9}`. The wishlist item must be an activity owned by a crew member you can see (yourself or a friend). Otherwise 404 `Wishlist item not found`. `201` is `{id, title, note, done, created_by}`.

### `PATCH /api/moments/<id>/` and `DELETE /api/moments/<id>/`

Same edit and delete rules as tasks.

### `POST /api/events/<id>/share-link/`

Host or co-host. Stores a new code and replaces the old one.

```json
{"code": "a1b2c3d4"}
```

### `POST /api/events/join/`

Body `{"code": "a1b2c3d4"}`. Unknown code is 404 `Event not found`. You must be friends with the host, or 403 `You can only join a friend's event`. The host gets the event back. Anyone else ends accepted (a pending invite is flipped to accepted). `200` is the full event.

## Suggestions

Session required. The model is Google Gemini (`LLM_API_KEY`, `LLM_MODEL`). Profile text is sent as data, not as instructions. Shopping links are built by the server. The model is not the source of URLs.

A gift suggestion:

```json
{
  "id": 1,
  "type": "gift",
  "title": "Tea sampler",
  "status": "new",
  "person_id": 1,
  "event_id": null,
  "price": 24.5,
  "reason": "A small treat",
  "created_at": "2026-12-03T12:00:00",
  "shopping_links": {
    "amazon": "https://www.amazon.com/s?k=Tea+sampler",
    "target": "https://www.target.com/s?searchTerm=Tea+sampler",
    "google_shopping": "https://www.google.com/search?tbm=shop&q=Tea+sampler"
  }
}
```

An event suggestion has `"type": "event"`, an `event_id`, and no `shopping_links`. `status` is `new`, `saved`, or `dismissed`. `created_at` is local `YYYY-MM-DDTHH:MM:SS`.

Without a refresh, a call reuses suggestions from the last 24 hours for the same occasion. Cached responses return 200. A fresh request returns 201. Cache hits do not count toward the daily limit.

Ten model calls per user per local day. A new request over that limit returns 429. Model failures and answers that still fail validation after a retry return 503.

### `POST /api/people/<id>/suggestions/`

Gift ideas for your contact. Optional body `{"occasion": "birthday", "refresh": false}`. `occasion` must be a string. `refresh` must be a boolean.

The optional `preferences` object accepts the questionnaire selections `style`,
`kind`, `activity`, `size`, and `appeal`, plus a `memory` of up to 300
characters and a numeric `max_price` in USD. For example,
`{"preferences": {"style": "Sentimental", "activity": "Build it", "max_price": 25}}`.
Batches are cached per occasion and questionnaire answers. Every response includes `questionnaire_applied`. It is true when this call sent `preferences` or `max_price`. A max price
excludes ideas without a price estimate and ideas above the effective limit.

The model is given the contact profile, a linked friend's wishlist item names, past gifts, dismissed titles, and the remaining per-person budget for this year. Gift idea responses set `from_wishlist` when the title matches a current wishlist item, ignoring capitalization and repeated whitespace. 404 `Contact not found` for someone else's contact.

### `GET /api/people/<id>/suggestions/`

Returns saved suggestions and the latest active batch for a contact you own. This does not call Gemini.

### `POST /api/events/<id>/suggestions/`

Theme, food, and activity ideas from the event and the accepted guests' profiles. Host only. 403 `Only the host can do this`. 404 `Event not found`.

### `GET /api/events/<id>/suggestions/`

Returns saved suggestions and the latest active batch for an event you host. This does not call Gemini.

### `PATCH /api/suggestions/<id>/`

Body `{"status": "saved"}` or `{"status": "dismissed"}`. `200` is the suggestion. 400 `status must be saved or dismissed`. 404 `Suggestion not found` for another user's row.

### `POST /api/suggestions/<id>/to-gift/`

Creates a gift with status `idea`. The gift `url` is the Amazon search link. A new conversion returns `201`. Repeating it returns the existing gift with `200`. Gift suggestions with a converted gift expose the `planned_gift_id`. An event suggestion is 400 `This suggestion is not for a contact`.
