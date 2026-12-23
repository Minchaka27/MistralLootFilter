# MistralLootFilter

Générateur de loot filters pour Path of Exile 2, piloté par LLM (Mistral Studio).
AI-powered loot filter generator for Path of Exile 2, built on Mistral Studio.

- Build input (URL or zip export) → adapted `.filter` file
- Automatic price and patch watch (poe.ninja, GGG patch notes)
- Hard invariant: high-value items are always shown

## Local development

The app lives in `mistral-loot-filter/` (a Mistral Apps workspace: Bun + uv under one Nx graph).

```bash
cd mistral-loot-filter
bun run install-all        # install both workspaces, generate the typed API client
bun run check              # build + every project's checks
mistral dev                # run the whole app behind the local gateway
```

### MISTRAL_API_KEY

`mistral dev` and the workflow worker need a Mistral API key in the app-root
`.env` (`mistral-loot-filter/.env`, gitignored — never commit it):

1. Create a key in the Mistral console (API keys section) for the **same
   organization and workspace** the app is bound to (see `mistral context show`).
2. Set it in `mistral-loot-filter/.env`:

   ```
   MISTRAL_API_KEY=your-key-here
   ```

   or export it in your shell before `mistral dev` (the shell wins over the file).
3. The key must be allowed to reach the Workflows API: a key that only works
   for inference gets a 401 when the worker registers its workflow specs.

Without a valid key the web UI and the API still run, but generation runs
cannot start and the worker cannot register. Running `mistral dev` also needs
Docker for the local Postgres (the app warns and continues without a database;
the current routes do not use it yet).

### Deploying

Managed apps require a **pay-as-you-go or Enterprise** plan (Pro without PAYG
is refused with a 403). Deploy from a pushed commit with `mistral deploy`.

### PoE account sync (optional)

The sync routes answer 501 until a developer application is registered with
Grinding Gear Games (https://www.pathofexile.com/developer/docs) and these are
set in `.env` or as workspace secrets:

```
GGG_CLIENT_ID=
GGG_CLIENT_SECRET=
GGG_REDIRECT_URI=   # HTTPS URI on a domain you control; GGG refuses localhost
```

Token storage is currently in-memory (development only); a Postgres-backed
store is the next increment before sync is offered to players.
