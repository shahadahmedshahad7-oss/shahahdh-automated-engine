# S.A.G.E. AI

S.A.G.E. is a general-purpose web search, AI chat, image, and research-notebook assistant for anyone to use.

## Web search

Web search retrieves general web pages (not only news) using Bing's RSS search results. It works independently of the AI providers below; live results require an internet connection.

## Search engine indexing

Set `SAGE_SITE_URL` in the hosting service to the public HTTPS origin for this site, without a trailing slash (for example, `https://your-domain.example`). S.A.G.E. then publishes a canonical homepage URL, `/robots.txt`, and `/sitemap.xml`. The robots file permits public pages and excludes API routes from crawling. The homepage already includes the Google Search Console HTML-tag verification token; choose the **HTML tag** verification method after the site is deployed. The **Domain name provider** method instead requires a DNS TXT record and will not use the HTML token. After deployment, open both indexing URLs to confirm they load, then submit `https://your-domain.example/sitemap.xml` in Google Search Console. Google decides whether and when to index the site; submitting it does not guarantee inclusion or ranking.

## Configure AI providers

1. Create API keys with the providers you want to use: OpenAI, Anthropic, and/or Gemini.
2. In your hosting service's environment settings, add the matching secret variables:
   - `OPENAI_API_KEY`
   - `ANTHROPIC_API_KEY`
   - `GEMINI_API_KEY`
3. Optionally select a different model by setting `OPENAI_MODEL`, `ANTHROPIC_MODEL`, or `GEMINI_MODEL`.
4. Restart or redeploy S.A.G.E. The AI menu lists configured providers without exposing their keys.

Each provider bills its own API usage; check its current pricing and limits before enabling it. Never put API keys in the browser, notebook, source control, or chat messages.

Image creation is separate and uses `POLLINATIONS_API_KEY`. It may also consume provider credits.

## Research notebook

Guests' notebook titles, notes, and extracted document text are saved in the current browser. Create an account to sync notebooks to a private account workspace; if that account has no notebooks yet, the current browser's notebooks are copied on sign-in. Passwords are stored as salted PBKDF2 hashes and sessions use HTTP-only, same-site cookies. PDF uploads are sent to S.A.G.E. temporarily for text extraction. Notebook text is sent to the selected AI provider only when you ask a question or request a report. Use material you are allowed to upload, and avoid sending sensitive documents to an AI provider unless its data policy is acceptable to you.

Supported notebook files are PDF, TXT, Markdown, and CSV. PDF extraction is limited to 10 MB, 100 pages, and 15,000 extracted characters per file.

## Accounts and deployment

The first multi-user release provides email/password registration, sign-in/out, and per-account notebook storage. It does not yet include email verification, password recovery, or signup-abuse controls; add those before broadly opening registration.

Account and notebook data are stored in SQLite. By default the database is `data/sage.sqlite3` next to the app. Set `SAGE_DATA_DIR` to a writable data directory or `SAGE_DATABASE_PATH` to an explicit database file. Deployments with an ephemeral filesystem (including Render without a persistent disk) will lose accounts and notebooks on restart or redeploy; configure durable storage before inviting users. Protect the database and backups because notebook content is stored there in readable form.

## Run locally

```powershell
python -m pip install -r requirements.txt
$env:OPENAI_API_KEY = "your-key"
$env:SAGE_DATA_DIR = ".\data"
python sage.py
```

Open `http://127.0.0.1:8765/`. Keys are read from the process environment and are never returned by S.A.G.E.'s API.

Run the API tests with:

```powershell
python -m unittest -v test_sage.py
```
