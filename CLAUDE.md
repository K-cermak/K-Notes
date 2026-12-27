# K-Notes

A self-hosted, open-source notes app inspired by Google Keep, in the owner's own visual style: quick notes, checklists, labels, colours and images, usable on phones as an installable PWA with full offline editing. It is the first app of the owner's family, with K-Calendar (events in time) and K-Tasks (datasets and overview pages). The app name lives only in `branding.json`; never hard-code it anywhere else.

Read `docs/SPEC.md` before writing code. It is the product and architecture specification and the source of truth for behaviour, the data model and the sync protocol.

The decisions in the SPEC were made with the project owner. Do not swap out the stack or re-open them (for example SQLite for Postgres, or SSE for WebSocket). If the SPEC is silent, wrong, contradicts itself, or cannot work, stop, say so and propose a change to the SPEC before coding around it, however small the deviation. Anything listed under "Out of scope" stays out, even when it looks easy to add.

## Sibling projects

K-Notes, K-Calendar and K-Tasks are one family of apps by the same owner, built on one shared core. The repositories sit side by side, each with its website next to it:

| Directories | What it is |
| --- | --- |
| `../K-Notes`, `../K-Notes Web` | quick notes, offline with sync; the shared core started here |
| `../K-Calendar`, `../K-Calendar Web` | events in time, changed only when online; reminders, e-mail and the background loop started here |
| `../K-Tasks`, `../K-Tasks Web` | datasets and overview pages, offline with sync; the core of K-Notes with reminders and e-mail from K-Calendar |

All three share accounts, sign-in, two-step verification, OIDC, invites, API tokens, the administration, the captcha, the PWA shell, gestures, the components in `frontend/src/components/ui`, the design files `tokens.css`, `base.css` and `ui.css`, the `just` recipes, CI, the release process and the structure of the README and the website. K-Notes and K-Tasks also share the offline sync engine (outbox, merge, blobs). K-Calendar and K-Tasks also share reminders, Web Push, SMTP, the time zone in the profile, the 13-hue palette and the server-side locale files.

Port, don't reinvent. When you change something shared, keep the behaviour the same in every sibling that has it, unless a SPEC says otherwise: make the change there too when the owner asks for it, and otherwise say which siblings still need it. Each SPEC stays the source of truth for its own app; where one says "as in K-Notes", the K-Notes SPEC is the reference.

The websites are small PHP pages on the Enplated Framework, with their texts in `lang/en.json`; each has its own git repository on `main`.

Local test ports stay apart so the apps can be tested side by side: K-Notes uses 18000 for Playwright and 18200 for screenshots, K-Calendar 18100 and 18200, K-Tasks 18400, 18450 and 18322 for `just test-sync`. K-Notes and K-Calendar share 18200, so do not render their screenshots at the same time.

## Stack

- Backend: Python, FastAPI, SQLAlchemy 2 (sync sessions), Alembic, SQLite in WAL mode. Dependencies managed with `uv`.
- Frontend: Vue 3 with `<script setup>` and TypeScript, Vite, Pinia, vue-router, Tailwind CSS, Reka UI, Dexie (IndexedDB), Tiptap, vue-i18n, vite-plugin-pwa, a typed API client generated with `openapi-typescript` and `openapi-fetch`. Package manager: `pnpm`.
- Distribution: one Docker image that serves both the API and the built frontend.
- Commands run through `just`.

Use the current stable release of each dependency and check its documentation rather than relying on remembered APIs. Pin versions through the lockfiles (`uv.lock`, `pnpm-lock.yaml`).

## Repository layout

```
branding.json        app name, short name, description, theme and launch screen colours
Dockerfile
docker-compose.yml   example deployment
SECURITY.md          how to report a vulnerability
justfile
backend/
  alembic/
  app/
    main.py          FastAPI app factory, static file serving
    config.py        settings from APP_* environment variables
    db.py            engine, session, SQLite pragmas
    models/          SQLAlchemy models
    schemas/         Pydantic request and response models
    api/             routers (auth, oidc, me, sync, blobs, history, notes, admin, public)
    services/        business logic (merge.py is the single write path)
    cli.py           admin commands (reset-password, disable-totp, make-admin, disable-captcha)
  tests/
frontend/
  src/
    api/             generated schema and typed client
    db/              Dexie schema and repositories
    sync/            outbox, sync engine, blob transfer
    editor/          Tiptap extensions of the note body
    images/          image processing before storing, shared object URLs
    captcha/         script of captcha.html and its messages to the form
    stores/          Pinia stores
    composables/     shared component logic: gestures, sheets, drag, selection, masonry
    components/      shell, notes, labels, images, ui
    views/           route pages
    locales/         en.json (source), one JSON file per language, index.ts (the list)
    styles/          tokens.css, base.css, ui.css (plain, reusable CSS); main.css (Tailwind, app-only)
  captcha.html       the page the captcha widget runs in, framed by the sign-in forms
  e2e/               Playwright tests
docs/                SPEC.md
Images/              logo artwork, README and website screenshots, published on the CDN; ignored by git
private/             the owner's local notes; ignored by git, never commit or publish it
```

## Conventions

- Everything in the repository is in English: code, comments, commit messages, docs, and the source UI strings in `en.json`. The other locale files are the only exception.
- Every user-visible string goes through vue-i18n. `en.json` is the source; every language listed in `src/locales/index.ts` ships, and a new or changed string must be translated into all of them in the same change.
- The app name appears only in `branding.json`. The backend, the frontend and the web manifest read it from there.
- Comments explain why, a workaround or a gotcha. Do not write comments that restate what the code or a name already says. Prefer fewer comments.
- All note data changes on the server go through `services/merge.py`. The sync endpoint, the REST API for tokens, restoring a version from the history and the trash purge all call it; nothing else writes the note tables.
- All note data changes in the client go through the repository functions in `src/db/`, which write the local row and the outbox entry in one Dexie transaction. Components never call the network for note data.
- Every database query for user data is scoped to the current user. A resource that belongs to someone else returns 404, not 403. Every new endpoint gets a test where user B tries to reach user A's data.
- Backend layering: routers in `app/api` stay thin, logic lives in `app/services`, routers do not query the database directly.
- Migrations: every schema change is a new Alembic migration. A released migration is never edited.
- The frontend never hand-writes API types. They come from `just api-types`.
- API errors have one shape: a machine-readable code and a message.
- Shared interface elements are the `.ui-*` classes in `frontend/src/styles/ui.css`, on the tokens in `tokens.css`; these files stay plain CSS and are kept in step with K-Calendar and K-Tasks. Use them before styling an element by hand, and add an element there when more than one place needs it.
- The look is specified in SPEC section 9 "Visual design" and built into `tokens.css` and `ui.css`. Colours come from the design tokens and the note palette only, corners are square, and surfaces are separated by hairlines rather than shadows.
- Backend: `ruff` for lint and format, `pyright` for types. Frontend: `eslint`, `prettier`, `vue-tsc`.
- Commits: small, one logical change each, in the form `type: Message.` with a capital letter after the colon and a full stop at the end, e.g. `feat: Add the board layout.` Types: `feat`, `fix`, `test`, `docs`, `chore`, `ci`. Commit to the active branch, including `main`, unless told otherwise.

## Commands

Keep this section accurate when the commands change.

```
just setup            # install backend (uv) and frontend (pnpm) dependencies
just dev              # backend with reload + Vite dev server (proxies /api); data in backend/.data
just check            # everything CI runs: lint, types, unit tests for both sides
just fmt              # format and autofix both sides
just test-e2e         # build the image and run Playwright against it
just e2e              # Playwright against an already built image (used by CI)
just api-types        # regenerate frontend/src/api/schema.d.ts from the OpenAPI schema
just api-types-check  # fail if the generated API types are out of date (runs in CI)
just docker           # build the production image locally
just icons            # render the PWA icons in frontend/public from icon.svg
just screenshots      # render the README and website screenshots into Images/ from the built image
```

Toolchain: Python 3.15 (`backend/.python-version`), Node 26 (`.node-version`), pnpm 12, TypeScript 6. TypeScript stays on 6.0 until typescript-eslint supports 7. The Node version matters: jsdom, used by Vitest, needs Node 22.22+ or newer. Playwright needs `pnpm exec playwright install chromium` once. The environment gotchas and notes are in `private/Notes.md`.

## Releases

The release steps are in `CONTRIBUTING.md` under "Releasing" and in `private/Notes.md`. GitHub releases are written by hand and always take this form:

Title: `K-Notes {version}`

Description:

````markdown
Contains K-Notes {version}.

https://k-notes.karlosoft.com/

## Changelog (differences compared to {previous_version}):
- Updated

**Full Changelog**: https://github.com/K-cermak/K-Notes/compare/v{previous_version}...v{version}
````

`{version}` and `{previous_version}` are bare version numbers such as `1.1.0` and `1.0.0`; the compare link adds the `v` of the tag. The changelog lists the changes as bullets.

## Testing

The sync and merge logic is the riskiest part of the project and must be covered before UI is built on it: pytest for the merge rules and API, Vitest for the client outbox and sync engine, Playwright for two-client and offline scenarios. A change is not done until its tests pass and you have run the app and exercised the feature yourself.
