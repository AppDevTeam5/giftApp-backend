# Gift App API

Base URL locally: `http://localhost:8000`

The body of every response is JSON. `Content-Type` is `application/json`.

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

Dates are `"YYYY-MM-DD"`. Event times are UTC `"YYYY-MM-DDTHH:MM:SSZ"`. A time without `Z`, a numeric offset, or a date-only value is 400.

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

- Yourself: the full user object.
- A friend: the same full card, including `email` and `yearly_budget`.
- Anyone else: `{"id", "name"}` only. There is no `friend_status`.

404 `User not found`.

## Friends

Session required.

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

Deletes the row. `200` `{"message": "Declined"}`. Same 404, 403, and 400 as accept.

### `GET /api/friends/`

```json
{"friends": [{"id": 2, "name": "Grace", "birth_month": 12, "birth_day": 9}]}
```

Sorted by name. The linked contact is on `GET /api/people/`, not on this list.

### `DELETE /api/friends/<user_id>/`

`200` `{"message": "Removed"}`. Both linked contacts become manual contacts and keep gifts and budgets. Wishlist claims between the two users are released. Pending, going, and maybe invitations in either direction are deleted. A declined invitation stays.

404 `User not found` or `You are not friends with this user`.

### `GET /api/users/search/?q=ada`

Up to 20 users, excluding yourself, matched on name or email.

```json
{"users": [{"id": 2, "name": "Grace"}]}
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

Friends only. `{"items": []}`. 403 `You can only see your friends' wishlists`.

### `POST /api/wishlist/<id>/claim/`

Claim a friend's item. `200` is the item with `"claim": "by_you"`. The claim also adds a gift on your contact for that friend: status `bought`, today's date, and the item's name, url, and price, so it counts in the budget.

400 `You cannot claim your own wishlist item`. 403 `You can only claim items of your friends`. 409 `You already claimed this item` or `Someone already claimed this item`.

### `DELETE /api/wishlist/<id>/claim/`

Gives the item back. The bought gift created by the claim stays. 403 `You have not claimed this item`.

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

When a bought or given gift with a date pushes spending past the person's budget or the yearly budget, the gift also includes `"over_budget": true`. The key is left out when spending is at or under both budgets. Equal to a budget is not over.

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
  "people": []
}
```

`people` lists contacts that have a budget or spending that year, highest spent first. Each has `person` (`{"id", "name"}`), `budget`, `spent`, and `remaining`. There is no `over_budget` on the summary. A contact with no budget and no spending is left out.

## Dates

Session required.

### `GET /api/upcoming/?days=30`

`days` defaults to 30 and must be an integer from 0 to 366. `abc`, `3.5`, or an empty value is 400 `days must be a number from 0 to 366` (it does not fall back to 30).

```json
{"entries": [{"type": "birthday", "title": "Sam's birthday", "date": "2026-12-20", "days_left": 17, "person_id": 1, "turning": 28}]}
```

`type` is `birthday`, `special_day`, `festival`, or `event`. A birthday includes `person_id` and `turning` (null when there is no birth year). A special day or festival includes `special_day_id`. An event includes `event_id` and `starts_at` (UTC with `Z`). `days_left` is only on this route. Birthdays and yearly special days use month and day; February 29 is February 28 in a non-leap year. Events are ones you host or have RSVPed `going` or `maybe`. A surprise honoree does not see that event. Sorted by date, then title. The window is today through today plus `days`, inclusive.

### `GET /api/calendar/?start=YYYY-MM-DD&end=YYYY-MM-DD`

The same entries for an inclusive date range, without `days_left`. Yearly birthdays and special days are expanded for each year in the range. A one-off special day is included only when its date is inside the range. An event is included when its start date is inside the range.

400 `Missing start or end`, `start and end must be YYYY-MM-DD`, or `start must be on or before end`.

### `GET /api/special-days/`

Your special days and the shared festivals.

```json
{"special_days": [{"id": 1, "name": "Christmas", "date": "2026-12-25", "repeats_yearly": true, "is_festival": true}]}
```

`is_festival` is true when the row has no owner. The database column is still `recurring`; the JSON name is `repeats_yearly`.

### `POST /api/special-days/`

`name` and `date` (`YYYY-MM-DD`) are required. `repeats_yearly` defaults to true and must be a boolean. `201` is the special day. A name of only spaces is 400 `Missing name or date`. A non-boolean is 400 `repeats_yearly must be true or false`.

### `DELETE /api/special-days/<id>/`

`200` is the deleted day. Shared festivals are 403 `You can only delete your own special days`. Another user's day is 404 `Special day not found`.

Shared festivals are loaded with `python scripts/seed_festivals.py`. Fixed dates are one recurring row. Moving dates for 2026 and 2027 are one row per year. Running it twice does not insert duplicates.

## Events

Session required. Event times are UTC `YYYY-MM-DDTHH:MM:SSZ`.

A full event:

```json
{
  "id": 1,
  "title": "Dinner",
  "starts_at": "2027-09-01T19:00:00Z",
  "ends_at": null,
  "location": "Ada's",
  "description": null,
  "host": {"id": 1, "name": "Ada"},
  "honoree": {"id": 4, "name": "Grace"},
  "invitations": [{"user": {"id": 2, "name": "Lin"}, "status": "pending"}]
}
```

`honoree` is only on the host's copy. Everyone else does not get the key. `status` is `pending`, `going`, `maybe`, or `declined`.

The host can always see the event. A guest with `pending`, `going`, or `maybe` can see it. A declined guest gets 403 `You are not part of this event`. If the honoree contact is linked to an app user, that user gets 404 `Event not found` on the event and on RSVP, and the event is left out of their lists.

### `GET /api/events/`

```json
{"hosting": [], "invited": []}
```

Both lists are full events, soonest first. `hosting` is every event you host. `invited` is events where your status is `pending`, `going`, or `maybe`, and you are not the hidden honoree.

### `POST /api/events/`

`title` and `starts_at` are required. Optional `ends_at`, `location`, `description`, and `honoree_person_id`. `201` is the full event. 400 `Missing title or starts_at`, `starts_at must be YYYY-MM-DDTHH:MM:SSZ`, or `ends_at must be YYYY-MM-DDTHH:MM:SSZ`. A honoree that is not your contact is 404 `Contact not found`. A non-integer id is 400 `honoree_person_id must be a contact id`.

### `GET /api/events/<id>/`

The full event. 404 `Event not found` when it is missing or you are the surprise honoree. 403 when you are not the host and you are not a pending, going, or maybe guest.

### `PATCH /api/events/<id>/`

Host only. 403 `Only the host can do this`. An empty title is 400 `title cannot be empty`. `ends_at: null` clears the end time. `honoree_person_id: null` clears the honoree.

### `DELETE /api/events/<id>/`

Host only. Deletes invitations too. `200` is the full event.

### `POST /api/events/<id>/invitations/`

Host only. Body `{"user_ids": [2, 3]}`. The list is required, non-empty, and every id must be an integer. The whole list is checked before anything is written. Each user must be a friend. `201` is the full event.

400 `Missing user_ids`, `user_ids must be a list of user ids`, `You are already the host`, or `You can only invite your friends`. 404 `User not found`. 409 `This user is already invited`.

Inviting someone who declined sets that row back to `pending` and still returns `201`.

### `DELETE /api/events/<id>/invitations/<user_id>/`

Host only. Cancels the invitation. `200` is the full event. 404 `This user is not invited`.

### `POST /api/events/<id>/rsvp/`

Body `{"status": "going"}`, `"maybe"`, or `"declined"`. `200`:

```json
{"user": {"id": 2, "name": "Grace"}, "status": "going"}
```

400 `status must be going, maybe or declined`. 403 `You are not invited to this event`. 404 when the event is missing or you are the surprise honoree.

Removing a friend deletes pending, going, and maybe invitations between you. Declined rows stay.

## Suggestions

Session required. Owner of these routes: Alya. The model is OpenAI (`LLM_API_KEY`, `LLM_MODEL`). Profile text is sent as data, not as instructions. Shopping links are built by the server. The model is not the source of URLs.

A suggestion, for a gift or an event:

```json
{"id": 1, "type": "gift", "title": "Tea sampler", "price": 24.5, "reason": "A small treat", "status": "new"}
```

`status` is `new`, `saved`, or `dismissed`. Shopping links are not in this object. Turning a gift suggestion into a gift still stores the Amazon search URL on the gift.

Without `"refresh": true`, a call returns your unexpired `new` or `saved` ideas from the last 7 days and does not call the model (`200`). `refresh: true`, or no saved ideas, calls the model and returns 3 to 5 new ideas (`200`). Cache hits do not count toward the limit. The cache is a 7 day window of those rows. It is not a check that the profile text is unchanged.

Ten model calls per user per local day. One call is one batch. The 11th is 429 `Daily suggestion limit reached`. A timeout is 503 `The suggestion service timed out` and is not retried. Any other model failure, including JSON that is still invalid after one retry, is 503 `The suggestion service is unavailable`.

### `POST /api/people/<id>/suggestions/`

Gift ideas for your contact. Optional body `{"occasion": "birthday", "refresh": false}`. `occasion` must be a string. `refresh` must be a boolean.

The model is given the contact profile, a linked friend's wishlist (name, price, note only, never the claim), past gifts, dismissed titles, and the remaining per-person budget for this year. 404 `Contact not found` for someone else's contact.

### `POST /api/events/<id>/suggestions/`

Theme, food, and activity ideas from the event and the guests whose status is `going` or `maybe`. Host only. 403 `Only the host can do this`. 404 `Event not found`.

### `PATCH /api/suggestions/<id>/`

Body `{"status": "saved"}` or `{"status": "dismissed"}`. `200` is the suggestion. 400 `status must be saved or dismissed`. 404 `Suggestion not found` for another user's row.

### `POST /api/suggestions/<id>/to-gift/`

Creates a gift with status `idea`. The gift `url` is the Amazon search link. `201` is the gift object. An event suggestion is 400 `This suggestion is not for a contact`.
