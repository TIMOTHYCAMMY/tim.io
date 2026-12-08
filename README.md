# Tim KLin — private invitation-only web application

## Features
- Individual email/password accounts.
- Registration requires the private invitation code.
- Administrator account created from `ADMIN_EMAIL` and `ADMIN_PASSWORD`.
- Administrator can deactivate or restore user accounts at `/admin`.
- Users share the same workspace features; each account has its own login.
- Server-side proxy to the existing Watermarks Remover HTTP service.
- Upload inspection, detection and cleaning; 20 MB upload limit.

## Deploy on Render
1. Create a GitHub repository named `tim-klin` and upload these files.
2. Create a **Render PostgreSQL** database. Use its **Internal Database URL** for the web service if both services are in the same Render region.
3. Create a new Render Web Service from the GitHub repository.
4. Build command: `pip install -r requirements.txt`
5. Start command: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --timeout 180`
6. Set these environment variables in the web service:
   - `FLASK_SECRET_KEY`: long random secret
   - `ADMIN_EMAIL`: your administrator email
   - `ADMIN_PASSWORD`: unique strong password (at least 12 characters)
   - `INVITATION_CODE`: a long random code you share privately
   - `DATABASE_URL`: Internal Database URL from Render PostgreSQL
   - `WATERMARKS_SERVICE_URL`: `https://watermarks-remover-m5fu.onrender.com`
   - `WATERMARKS_SERVER_API_KEY`: same secret used by your existing processing service
7. Deploy. Sign in with `ADMIN_EMAIL` and `ADMIN_PASSWORD`. Share the invitation code with selected people; they register at `/register`.
8. Open `/admin` to revoke or restore users.

## Security and operations
- Never commit secrets to GitHub or put them in browser code.
- Keep the PostgreSQL database; the app stores user accounts there. Do not rely on a free web service's local filesystem for account persistence.
- Use HTTPS and a strong unique invitation code. Anyone who has the code can register until you rotate it.
- Changing `INVITATION_CODE` closes off the old code for future registrations; existing accounts remain active.
- For production use, add email verification, rate limiting, CSRF protection, backups, and per-user quotas before inviting a large group.
- AI writing assistance is not yet enabled. It requires a separate OpenAI API key and an AI feature implementation.
- The processing service reports what it actually supports. Cleaning does not prove human authorship or guarantee detector outcomes.
