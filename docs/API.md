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
  "gifts": []
}
```

For a linked contact, the profile fields come from the friend's account and stay up to date. `gifts` is the short gift form (`id`, `name`, `price`, `status`, `url`, `date`).

### `GET /api/people/`

`{"people": [...]}` sorted by name. The list items omit `gifts`.

### `POST /api/people/`

`name`, `birth_month`, and `birth_day` are required. Optional: `birth_year`, `mbti`, `hobbies`, `additional_info`, `budget`, `relationship`. `201` is the contact.

400 missing name or birthday, invalid birthday, a non-string text field, or `budget must be a number of 0 or more`.

### `GET /api/people/<id>/`

The contact, including gifts. 404 `Contact not found` for another user's contact.

### `PATCH /api/people/<id>/`

Same fields as create. `200` is the contact.

A linked contact only accepts `budget` and `relationship`. Anything else is 400 `This contact's profile comes from your friend's account; only budget and relationship can be changed`.

### `DELETE /api/people/<id>/`

`200` is the contact that was deleted, including its gifts. 400 `This contact is linked to a friend; remove the friend first`.

## Wishlist

Session required. The owner of an item never sees a `claim` key.

An item:

```json
{"id": 1, "name": "Mug", "url": null, "price": 12.0, "note": null}
```

A friend also gets `"claim": null`, `"by_you"`, or `"by_someone"`.

### `GET /api/wishlist/`

`{"items": [...]}` with no claim key.

### `POST /api/wishlist/`

`name` is required. Optional `url`, `price`, `note`. `201` is the item.

### `PATCH /api/wishlist/<id>/`

Edits your item. 403 `This is not your wishlist item`. 404 `Wishlist item not found`.

### `DELETE /api/wishlist/<id>/`

`200` is the deleted item.

### `GET /api/users/<id>/wishlist/`

Friends only.

```json
{"owner": {"id": 2, "name": "Grace"}, "items": []}
```

403 `You can only see your friends' wishlists`.

### `POST /api/wishlist/<id>/claim/`

Claim a friend's item. `200` is the item with `"claim": "by_you"`.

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
  "date": null,
  "person": {"id": 1, "name": "Sam", "birth_month": 3, "birth_day": 4}
}
```

Bought and given gifts also include `person_over_budget` and `over_yearly_budget` booleans.

### `POST /api/people/<id>/gifts/`

`name` is required. Optional `price`, `status` (default `"idea"`), `url`, `date`. `201` is the gift. 404 `Contact not found`.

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

`kind` is `birthday`, `special_day`, `festival`, or `event`. Birthdays and recurring special days use month and day; February 29 is February 28 in a non-leap year. Events are ones you host or have accepted. Sorted by date, soonest first. The window is today through today plus `days`, inclusive. Supply `start=YYYY-MM-DD` to browse a different date window. The response echoes the requested `start` and `days_left` stays relative to today.

### `GET /api/special-days/`

Your special days and the shared festivals.

```json
{"special_days": [{"id": 1, "name": "Christmas", "date": "2026-12-25", "recurring": true, "shared": true}]}
```

`shared` is true when `user_id` is null.

### `POST /api/special-days/`

`name` and `date` (`YYYY-MM-DD`) are required. `recurring` defaults to true and must be a boolean. `201` is the special day. A name of only spaces is 400 `Missing name or date`.

### `DELETE /api/special-days/<id>/`

`200` is the deleted day. Shared festivals, days owned by another user, and missing days all return 404 `Special day not found`.

Shared festivals are loaded with `python scripts/seed_festivals.py`. Fixed dates are one recurring row. Moving dates for 2026 and 2027 are one row per year. Running it twice does not insert duplicates.

## Events

Session required. Event times are local `YYYY-MM-DDTHH:MM:SS`.

A short event is `{"id", "title", "starts_at"}`. A full event adds `location`, `description`, `host` (`{"id", "name"}`), and `invitations`.

An invitation inside an event:

```json
{"id": 1, "receiver": {"id": 2, "name": "Grace"}, "status": "pending"}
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

`title` and `starts_at` are required. Optional `location` and `description`. `201` is the full event. 400 `Missing title or starts_at` or `starts_at must be YYYY-MM-DDTHH:MM:SS`.

### `GET /api/events/<id>/`

The full event. 404 `Event not found`. 403 if you are not the host and you have not been invited, or you declined.

### `PATCH /api/events/<id>/`

Host only. 403 `Only the host can do this`. An empty title is 400 `title cannot be empty`.

### `DELETE /api/events/<id>/`

Host only. Deletes invitations too. `200` is the short event.

### `POST /api/events/<id>/invitations/`

Host only. Body `{"user_id": 2}`. The user must be a friend. `201` is the invitation inside the event.

400 `Missing user_id` or `You are already the host`. 403 `You can only invite your friends`. 404 `User not found`. 409 `This user is already invited`.

Inviting someone who declined sets the same row back to `pending` and returns `200`, not 201.

### `DELETE /api/events/<id>/invitations/<user_id>/`

Host only. Cancels the invitation. `200` is the invitation. 404 `This user is not invited`.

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
Batches are cached per occasion and questionnaire answers. Responses confirm
questionnaire requests with `"questionnaire_applied": true`. A max price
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

Creates a gift with status `idea`. The gift `url` is the Amazon search link. `201` is the gift object. An event suggestion is 400 `This suggestion is not for a contact`.
