DraftMaster JWT patch

Copy the files into your existing project, keeping the folders:
- Replace: main.py, seed.py, database/models.py, database/connection.py, schemas/draft.py
- Create: auth/__init__.py, auth/security.py, auth/dependencies.py, schemas/auth.py
- Keep schemas/__init__.py (it can remain empty).

Dependencies (run inside your project's activated .venv):
  pip install PyJWT "pwdlib[argon2]" python-dotenv email-validator

Create a real .env file in the project root based on .env.example.
Generate a SECRET_KEY with:
  python -c "import secrets; print(secrets.token_urlsafe(32))"
Do not commit .env.

Your .gitignore already includes .env and *.db, so keep those entries.

The database file did not exist when you checked, so the new schema can be
created on first app startup. If project.db has since been created, do not
assume create_all() will add the new password_hash column to an old users
 table; use a migration or recreate the database only if its data is disposable.

Run:
  uvicorn main:app --reload

Optional seed data:
  python seed.py
All seeded Player1..Player10 accounts use the SEED_PASSWORD value from .env.

Auth routes:
  POST /api/v1/auth/register
  POST /api/v1/auth/login
  GET  /api/v1/auth/me

Draft routes require Authorization: Bearer <access_token>.
DraftCreate and DraftUpdate no longer accept user_id; ownership is taken
from the authenticated user.
