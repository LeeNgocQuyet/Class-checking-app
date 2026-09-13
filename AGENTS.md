# Project rules
- Stack: Next.js / TypeScript / Tailwind; FastAPI / Pydantic / SQLite.
- Routes perform transport validation only; services own workflows and business rules.
- External AI and learning platforms must implement domain interfaces in infrastructure.
- Never substitute mock output for real uploaded content silently. Demo fixtures are explicit.
- Enforce quiz approval, revision checks, source IDs and publication rules in backend.
- Keep API keys server-side, never commit .env, uploaded media or databases.
- Test important state transitions, source validation, publication retry and failure cases.
- Deadline scope: Chrome tab capture and upload, transcript, MCQ review, mock portal.
- No real university integration, authentication or production deployment without new scope.
