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

# Environment and session context
- Before deployment planning or operational work, read `docs/CURRENT_STATE.md` and `docs/AZURE_RUNBOOK.md`. Treat `docs/UBUNTU_HANDOFF.md` as historical context.
- The user reports an existing Azure Ubuntu VM running frontend, API, worker and Caddy via systemd. Do not assume Azure deployment is absent because local deployment files are absent.
- Separate Windows checkout/test results, GitHub branch contents and the revision/services actually running on Azure. Record evidence, date and unknowns; local process/health checks do not verify Azure.
- GitHub main already contains authentication/authorization. Verify the VM revision before describing its authentication behavior; do not remove or bypass existing auth based on older scope notes.
- Preserve pending UI changes. Check Git branch/divergence before implementation; do not silently merge, switch or reset the checkout to match main.
