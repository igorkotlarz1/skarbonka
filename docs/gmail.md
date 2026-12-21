# Gmail draft setup (M11)

Skarbonka creates a **draft** in your Gmail with the settlement PDF and Excel attached. It never sends anything: you open the draft in Gmail, check it and press Send yourself.

The app asks for one scope, `gmail.compose`. Skarbonka's code uses it for a single call, creating the draft; it never calls Gmail's send. The scope itself is broader: whoever holds it can create, read, update and delete drafts **and send mail**. (It does not allow reading your mailbox.) So the token file is as sensitive as a password: anyone with a copy can send mail from your account until you revoke access.

One-time setup takes about 10 minutes.

## 1. Google Cloud project and OAuth client

1. Open <https://console.cloud.google.com/>, sign in with the Gmail account that should hold the drafts, and create a project (e.g. `skarbonka`).
2. **APIs & Services → Library**: search for **Gmail API** and click **Enable**.
3. **Google Auth Platform → Branding** (older consoles: *OAuth consent screen*): app name `Skarbonka`, your email as the support and developer contact. Audience: **External**.
4. **Audience → Test users**: add your own Gmail address.
5. **Data access → Add or remove scopes**: add `https://www.googleapis.com/auth/gmail.compose`.
6. **Clients → Create client**: type **Desktop app**, name `skarbonka-cli`. Download the JSON.
7. Move it to the Gmail folder, outside the repository:

   ```bash
   mkdir -p ~/.config/skarbonka && chmod 700 ~/.config/skarbonka
   mv ~/Downloads/client_secret_*.json ~/.config/skarbonka/gmail-client.json
   chmod 600 ~/.config/skarbonka/gmail-client.json
   ```

   From WSL, Windows downloads are under `/mnt/c/Users/<you>/Downloads/`.

## 2. Recipients and template

In the repo's `.env`:

```bash
SKARBONKA_EMAIL_TO=mama@example.com, tata@example.com
# Optional: your own template instead of backend/src/skarbonka/reports/templates/email.txt
# SKARBONKA_EMAIL_TEMPLATE=/home/you/.config/skarbonka/email.txt
```

The template's first line is `Temat: ...`, then a blank line, then the body. Available fields: `{{ period }}` (1.06–30.06.2026), `{{ total }}` (292,40 zł), `{{ items }}` ("4 pozycje"), `{{ count }}` (just the number), `{{ previous }}` (the previous settlement's total, empty for the first one).

## 3. Sign in once

```bash
cd backend && uv run skarbonka gmail-auth
```

A browser opens (or the terminal prints a link: open it in your Windows browser). Choose your account and allow the access (the scope covers drafts and sending, as described at the top of this page). Google redirects to `http://localhost:<port>`; WSL2 forwards localhost to WSL by default. If the page cannot connect, check that `%UserProfile%\.wslconfig` does not set `localhostForwarding=false`.

The token is saved to `~/.config/skarbonka/gmail-token.json` with mode 0600. It is written in one step (a private temporary file renamed over the old one), so a crash never leaves a half-written token behind. It is never logged and the app refuses a Gmail folder inside the repository (`SKARBONKA_GMAIL_DIR` changes the folder).

## 4. Use it

Mark a settlement as sent, then click **Szkic w Gmailu** on its page. The draft appears under Drafts in Gmail.

When the call fails, the page shows one of these answers:

| Answer | What it means | What to do |
|---|---|---|
| 409, "Gmail is not authorized: run `uv run skarbonka gmail-auth`" | There is no token, it has expired (see the 7-day note below) or Google rejected it | Run `uv run skarbonka gmail-auth` and click again |
| 502, "Gmail answered HTTP 500" (or another code) | Google answered with an error | Try again later; if it stays, check that the Gmail API is still enabled in the project |
| 502, "No connection to Gmail" | The server could not reach Google | Check the server's internet connection and click again |
| 502, "Gmail returned an unreadable answer" | Google answered, but not with a draft the app can read | Try again later |

A failed call leaves the settlement unchanged, so clicking again is safe. After "No connection to Gmail", look at Drafts in Gmail first: the request may have arrived before the connection dropped. The answer never includes Google's own error text, because that text can echo the token.

## The 7-day token in "Testing" mode

While the app's publishing status is **Testing**, Google lets refresh tokens expire after **7 days**, so the button then answers "Gmail is not authorized" and you run `gmail-auth` again.

To avoid that, set **Audience → Publishing status → In production**. For an app only you use, verification is not required: Google shows an "unverified app" warning on sign-in (click *Advanced → Go to Skarbonka*). After that the token lasts until you revoke it, leave it unused for 6 months, or change your Google password (Gmail scopes are revoked on a password change). Check Google's current rules in the console before you publish; they change from time to time.

## Revoking access

<https://myaccount.google.com/permissions> → Skarbonka → Remove access, then delete `~/.config/skarbonka/gmail-token.json`.

Do the same at once if the token file ever leaks (a copied backup, a lost laptop). Because the scope allows sending mail, whoever holds a copy can send mail from your account. Remove access first: the leaked copy then can no longer renew itself. Then run `gmail-auth` again for a fresh token.
