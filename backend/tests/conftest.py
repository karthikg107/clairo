"""
Shared test setup.

Settings read backend/.env, so a developer's local values would otherwise
leak into the suite. Pin the ones that change behaviour under test:
- CLERK_ISSUER empty: tests exercise the "Clerk not configured" mode, where
  the JWT middleware is off and X-Clerk-User-Id identifies the user.
  (test_jwt_auth.py builds its own middleware with an explicit issuer.)
- VIRUS_SCAN_ENABLED true: the ClamAV tests assert scanning is on.
Must run before app.core.config is imported, which conftest guarantees.
"""
import os

os.environ["CLERK_ISSUER"] = ""
os.environ["VIRUS_SCAN_ENABLED"] = "true"
