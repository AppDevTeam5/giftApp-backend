# Evanescent Backend

Backend for a social platform for gift giving and celebrations. Users fill in a
questionnaire to create their own profile (a "friend card"), connect with friends,
keep wishlists, save profiles for friends who are not on the app, get birthday and
festival reminders, stay within a yearly gift budget, organize group celebrations,
and get personalized gift and event ideas from an LLM.

Built with Flask, SQLAlchemy (SQLite), Gunicorn and Docker.

[iPhone app](https://github.com/AppDevTeam5/frontend) · [API reference](docs/API.md) · [Deployment guide](DEPLOY.md)

The [hosted demo API](https://evanescent.34-173-227-17.sslip.io/) runs on Cornell Google Cloud. The iPhone app uses it for the month calendar, gift questionnaire, and exact wishlist matches. The public health route is `GET /`.

## Project structure

```
src/
  app.py            creates the app, applies migrations, logs requests
  db.py             User, Person, Relationship, Gift, WishlistItem,
                    SpecialDay, Event, Invitation, Suggestion, LoginAttempt
  llm.py            Google Gemini client using google-genai
  utils.py          JSON responses, request body, current user, email checks
  routes/           one blueprint per file
scripts/
  seed_festivals.py shared festival dates for 2026 and 2027
migrations/         Flask-Migrate revisions (this is how tables are created)
docs/
  API.md            every route
  postman_collection.json
DEPLOY.md           Google Cloud VM, Docker Compose, backups
```

## Who owns what

Ziyu: `auth.py`, `profile.py`, `friends.py`, `people.py`, `wishlist.py`, `budget.py`.

Alya: special dates, events, and invitation fixes.

Ziyu: Gemini suggestion routes and model integration.

## Run it locally

```
python -m venv venv
```

Windows: `venv\Scripts\activate`, then `copy .env.example .env`.

macOS or Linux: `source venv/bin/activate`, then `cp .env.example .env`.

```
pip install -r requirements.txt
cd src
python app.py
```

Open http://localhost:8000/ and you should see `{"status": "ok"}`.

Starting the app applies the database migrations. To apply them on their own,
from the `src` folder:

```
set FLASK_APP=app
flask db upgrade
```

On macOS or Linux, use `export FLASK_APP=app` instead of `set`. See `DEPLOY.md`
for a Google Cloud VM.

If you already have a `giftapp.db` from before these migrations, delete it.
That file has the tables but no migration history, so `flask db upgrade`
will refuse to recreate them. After a model change, add a migration with
`flask db migrate` and commit the new file under `migrations/versions/`.

Copy `.env.example` to `.env` for `DATABASE_FILE`, `LLM_API_KEY`, and
`LLM_MODEL`. Do not commit `.env`.

## Gemini setup

Set a team Gemini credential in `LLM_API_KEY` and the deployed model name in `LLM_MODEL`. Keep the credential outside Git. The automated tests simulate model responses.

## Run the tests

From the project folder, with the virtualenv active:

```
pip install -r requirements-dev.txt
pytest
```

Pytest uses an in-memory database, so it does not touch your `giftapp.db`.
GitHub Actions runs the same tests on Python 3.12 for every push and pull request.

## Shared festivals

From the project folder, after the app can see the database:

```
python scripts/seed_festivals.py
```

This adds New Year, Lunar New Year, Valentine's Day, Mother's Day, Father's Day,
Dragon Boat Festival, Mid-Autumn Festival, Halloween, Thanksgiving, Juneteenth,
Hanukkah, Christmas, and Kwanzaa for 2026 and 2027. Fixed dates are one repeating
row. Moving dates are one row per year. Running the script again does not create
duplicates. Lunar New Year is the Chinese New Year row and shows on `GET /api/days/`.

## Calling the API

`docs/API.md` is the API, including the home feed, Plan Surprise, and Plan Together.
`docs/Gift_App_API.pdf` was built by a one-off script that is not in this repo, so it
still describes the API from before those screens. `docs/postman_collection.json`
walks the main story: register, login, profile, friend request, accept, wishlist,
claim, contact, gift, budget, special day, event, invite, accept, a count-up day,
plan together, a task, a vote, a moment, then suggestions.

In Postman, import that file, set `base_url` if you are not on port 8000, and
run the requests from top to bottom. The session token goes in
Authorization → Bearer Token.

## Conventions

- Dates are `"YYYY-MM-DD"`. Event times are local `"YYYY-MM-DDTHH:MM:SS"` with no zone.
- Errors look like `{"error": "message"}` with status 400, 401, 403, 404, 409, 429, or 503.
- The response body is JSON. The `Content-Type` header is `text/html`.
- Every protected route starts with `user = get_current_user()` and returns 401 if that is `None`.
- Session and update tokens are returned once. The database stores only their sha256 digest.
- Five failed logins for the same email within 15 minutes return 429.

## Team Git workflow

1. Before starting: switch to `main` and pull.
2. Create a branch for your feature, e.g. `liz/people-routes`.
3. Commit small steps with clear messages.
4. Push the branch and open a pull request into `main`.
5. Your partner reviews and merges it.

Never commit `.env`, `venv/`, or `.db` files (they are in `.gitignore`).
