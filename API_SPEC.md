# Gift App API Reference

Base URL: `http://localhost:8000`

Protected routes require `Authorization: Bearer <session_token>`. For `POST /api/session/`, use the update token instead. Response bodies contain JSON; the current Flask response header may identify the body as `text/html`, so clients should parse the body as JSON.

Errors produced by the API use this shape:

```json
{"error": "message"}
```

Common status codes are 200 (success), 201 (created), 400 (invalid input), 401 (authentication required or invalid), 403 (not permitted), 404 (not found or not owned by the caller), 409 (duplicate or conflicting row), 429 (suggestion limit reached), and 503 (suggestion generation unavailable). Flask's default 404 and 405 pages are HTML.

## Accounts and profiles

| Method | Route | Access |
| --- | --- | --- |
| POST | `/api/register/` | Public |
| POST | `/api/login/` | Public |
| POST | `/api/session/` | Update token |
| POST | `/api/logout/` | Session |
| GET | `/api/me/` | Session |
| PATCH | `/api/me/` | Session |
| GET | `/api/users/<id>/` | Session |

Registration requires email, password, name, birth month, and birth day; birth year is optional. Register and login responses include the user profile and session/update tokens. Profile updates support name, birthday, MBTI, hobbies, additional information, and yearly budget. User profile visibility depends on whether the caller is the user, a friend, or neither.

## Friends and contacts

| Method | Route | Access |
| --- | --- | --- |
| POST | `/api/friends/requests/` | Session |
| GET | `/api/friends/requests/` | Session |
| POST | `/api/friends/requests/<id>/accept/` | Session; recipient |
| POST | `/api/friends/requests/<id>/decline/` | Session; recipient |
| GET | `/api/friends/` | Session |
| DELETE | `/api/friends/<user_id>/` | Session; friend |
| GET | `/api/users/search/?q=<text>` | Session |
| GET | `/api/people/` | Session |
| POST | `/api/people/` | Session |
| GET | `/api/people/<id>/` | Session; contact owner |
| PATCH | `/api/people/<id>/` | Session; contact owner |
| DELETE | `/api/people/<id>/` | Session; contact owner |

Accepting a friend request links a contact to the friend's account. Manually saved contacts can have profile details, a relationship, and a per-person budget. Linked contacts use the friend's current profile; the owner can update their budget and relationship.

## Wishlists

| Method | Route | Access |
| --- | --- | --- |
| GET | `/api/wishlist/` | Session; own items |
| POST | `/api/wishlist/` | Session |
| PATCH | `/api/wishlist/<id>/` | Session; item owner |
| DELETE | `/api/wishlist/<id>/` | Session; item owner |
| GET | `/api/users/<id>/wishlist/` | Session; friends only |
| POST | `/api/wishlist/<id>/claim/` | Session; friend's item |
| DELETE | `/api/wishlist/<id>/claim/` | Session; claim owner |

Wishlist owners do not see claim information. Friends see whether an item is unclaimed, claimed by them, or claimed by someone else.

## Gifts and budgets

| Method | Route | Access |
| --- | --- | --- |
| POST | `/api/people/<id>/gifts/` | Session; contact owner |
| PATCH | `/api/gifts/<id>/` | Session; gift owner |
| DELETE | `/api/gifts/<id>/` | Session; gift owner |
| GET | `/api/budget/?year=<year>` | Session |

Gift status is `idea`, `bought`, or `given`. Bought and given gifts with a price count toward spending in the selected year.

## Dates and events

| Method | Route | Access |
| --- | --- | --- |
| GET | `/api/upcoming/?days=<0-366>` | Session |
| GET | `/api/special-days/` | Session |
| POST | `/api/special-days/` | Session |
| DELETE | `/api/special-days/<id>/` | Session; owner |
| GET | `/api/events/` | Session |
| POST | `/api/events/` | Session; becomes host |
| GET | `/api/events/<id>/` | Host or invited user |
| PATCH | `/api/events/<id>/` | Host |
| DELETE | `/api/events/<id>/` | Host |
| POST | `/api/events/<id>/invitations/` | Host |
| DELETE | `/api/events/<id>/invitations/<user_id>/` | Host |
| GET | `/api/invitations/?status=<status>` | Session; received invitations |
| POST | `/api/invitations/<id>/accept/` | Invitation recipient |
| POST | `/api/invitations/<id>/decline/` | Invitation recipient |

Events have a title, local start time, optional location and description, a host, and invitations with `pending`, `accepted`, or `declined` status. The `GET /api/upcoming/` response can include contact birthdays, personal special days, and events the user hosts or has accepted.

## AI suggestions

The backend calls Google Gemini using the `google-genai` SDK. Set `LLM_API_KEY` in `.env`; optionally set `LLM_MODEL` (default: `gemini-3.5-flash-lite`). The model receives only information available to the requesting user. The backend validates model output and creates shopping links itself.

| Method | Route | Access |
| --- | --- | --- |
| POST | `/api/people/<id>/suggestions/` | Session; contact owner |
| GET | `/api/people/<id>/suggestions/` | Session; contact owner |
| POST | `/api/events/<id>/suggestions/` | Session; event host |
| GET | `/api/events/<id>/suggestions/` | Session; event host |
| PATCH | `/api/suggestions/<id>/` | Session; suggestion owner |
| POST | `/api/suggestions/<id>/to-gift/` | Session; gift suggestion owner |

Contact suggestion requests accept optional `occasion` and `refresh` values; event requests accept optional `refresh`. A generated batch contains 1–5 validated ideas. Gift suggestions include a title, estimated USD price or `null`, a reason, and Amazon, Target, and Google Shopping search links. Event suggestions include a title and reason.

Without `refresh: true`, matching `new` or `saved` suggestions created in the previous 24 hours are returned from cache. A new batch returns 201; cached results return 200. The daily limit is 10 Gemini calls per user. Invalid model JSON is retried once; model errors, timeouts, or invalid output after retry return 503.

Suggestions have status `new`, `saved`, or `dismissed`. Gift suggestions can be converted into a gift with status `idea` and an Amazon search URL.

## Health

| Method | Route | Access |
| --- | --- | --- |
| GET | `/` | Public |

Returns `{"status":"ok"}` when the application responds.
