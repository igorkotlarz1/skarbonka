# Gmail draft setup (M11)

Skarbonka creates a **draft** in your Gmail with the settlement PDF and Excel attached. It never sends anything: you open the draft in Gmail, check it and press Send yourself. The app asks only for the `gmail.compose` scope (create drafts), so it cannot read your mailbox.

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

A browser opens (or the terminal prints a link: open it in your Windows browser). Choose your account and allow "create drafts". Google redirects to `http://localhost:<port>`; WSL2 forwards localhost to WSL by default. If the page cannot connect, check that `%UserProfile%\.wslconfig` does not set `localhostForwarding=false`.

The token is saved to `~/.config/skarbonka/gmail-token.json` with mode 0600. It is never logged and the app refuses a Gmail folder inside the repository (`SKARBONKA_GMAIL_DIR` changes the folder).

## 4. Use it

Mark a settlement as sent, then click **Szkic w Gmailu** on its page. The draft appears under Drafts in Gmail.

## The 7-day token in "Testing" mode

While the app's publishing status is **Testing**, Google lets refresh tokens expire after **7 days**, so the button then answers "Gmail is not authorized" and you run `gmail-auth` again.

To avoid that, set **Audience → Publishing status → In production**. For an app only you use, verification is not required: Google shows an "unverified app" warning on sign-in (click *Advanced → Go to Skarbonka*). After that the token lasts until you revoke it, leave it unused for 6 months, or change your Google password (Gmail scopes are revoked on a password change). Check Google's current rules in the console before you publish; they change from time to time.

## Revoking access

<https://myaccount.google.com/permissions> → Skarbonka → Remove access, then delete `~/.config/skarbonka/gmail-token.json`.
