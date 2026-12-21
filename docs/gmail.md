# Gmail drafts: Google Cloud setup

Status: written 2026-12-21 for one personal Google account, before the owner's first real authorization (M11). Google renames its console pages often: the names below are those of that date, and where the console says something else, follow the console. Points marked "check" rest on Google's rules as understood on that date and were not re-verified against Google's documentation.

## What Skarbonka does with Gmail

Skarbonka puts the settlement mail in **your** Gmail as a draft and never sends mail: its code calls one Gmail operation, `drafts.create`, and you read the draft and send it yourself. The scope it asks for is wider than that. Google lists `https://www.googleapis.com/auth/gmail.compose` among its restricted scopes and describes it as "Manage drafts and send emails": an app that holds it can create, read, update and delete drafts and messages, and send them. Only Skarbonka's code keeps to creating the draft, so the token file has to be guarded as described under "Files and what they hold".

Only the finished PDF and Excel go to Google, inside that one mail, together with the parents' addresses, the subject (`Rozliczenie 1.6-30.6.2026`) and a short body with the period and the total. No bank export and nothing else from the database leaves the network.

## The draft flow

1. **Rozliczenia**: save a settlement for the period ("Zapisz szkic") and check its lines.
2. "Oznacz jako wysłane" freezes the total and locks its transactions. Nothing is sent at this point: the status "Wysłane" only means the settlement is final.
3. "Utwórz szkic w Gmailu" puts the mail in your Gmail drafts. The page then shows "Szkic czeka w Gmailu — otwórz go i wyślij sam." with the link "Otwórz szkic".
4. Open the draft, read it and press Send in Gmail yourself. Skarbonka never sends.

The link opens the first account signed in to Gmail in that browser. If the draft is not there, switch to the account you authorized.

Every click on "Utwórz szkic w Gmailu" creates a new draft. If you reopen a settlement ("Cofnij do szkicu") after creating its draft, delete that draft in Gmail: it carries the old total.

## One-time setup in Google Cloud

Sign in to <https://console.cloud.google.com> with the Google account whose Gmail will hold the drafts.

1. **Project.** In the project picker at the top choose **New project**, name it (for example `skarbonka`), create it and select it.
2. **Gmail API.** In the navigation menu open **APIs & Services → Library**, search for "Gmail API" and click **Enable**.
3. **OAuth consent screen.** Open **APIs & Services → OAuth consent screen** (in the newer console: **Google Auth Platform → Get started**) and fill in:
   - an app name (for example `Skarbonka`) and your address as the user support email;
   - the audience **External**: "Internal" needs a Google Workspace organization, which a personal account does not have;
   - your address as the contact email, then accept the policy and create the app.
4. **Test user.** Under **Audience** (older console: the "Test users" tab) click **Add users** and add your own Gmail address. While the app is in the Testing status, only test users can authorize it.
5. **Scope.** Under **Data access** (older console: the "Scopes" tab) click **Add or remove scopes**, add `https://www.googleapis.com/auth/gmail.compose` and save. Add no other scope.
6. **OAuth client.** Under **Clients** (older console: **APIs & Services → Credentials → Create credentials → OAuth client ID**) choose **Create client**, application type **Desktop app**, give it a name and create it. A Desktop app redirects to `http://127.0.0.1:<port>`, so there is no redirect address to register.
7. Download the client with **Download JSON** on the client's row.

## Store the credentials outside the repo

Skarbonka reads the client file from `~/.config/skarbonka/gmail_client_secret.json`:

```bash
mkdir -p -m 700 ~/.config/skarbonka
mv ~/Downloads/client_secret_*.json ~/.config/skarbonka/gmail_client_secret.json
chmod 600 ~/.config/skarbonka/gmail_client_secret.json
```

Never put this file or any other Gmail credential in the repo. It has to be the "Desktop app" kind (it has an `"installed"` section); a "Web application" client does not work.

## Set the recipients

In the `.env` at the repo root (gitignored) add the parents' addresses, comma separated:

```
SKARBONKA_GMAIL_RECIPIENTS=parent1@example.com,parent2@example.com
```

Restart the Skarbonka API after changing `.env`. Without the variable the page answers "Brak adresatów: ustaw SKARBONKA_GMAIL_RECIPIENTS w .env".

## Authorize once

```bash
cd backend && uv run skarbonka gmail-auth
```

The command prints a Google address and opens it in your browser. Choose your account. Google warns that the app is not verified: click **Advanced** and then the link that opens the app anyway. Allow the access. The browser ends on "Wróć do terminala: tam jest wynik autoryzacji. Możesz zamknąć kartę." That page is the same whether it worked or not, because it is shown before Skarbonka has checked the answer; the result is in the terminal. After a successful authorization it prints where it saved the token: `Gmail: autoryzacja zapisana w ~/.config/skarbonka/gmail_token.json`.

Run it on the machine and as the user that runs the Skarbonka API, because the API reads the token from that user's `~/.config/skarbonka/`.

**WSL.** The command runs in WSL and the browser opens on Windows. Google sends the browser to `http://127.0.0.1:<port>`, which WSL forwards to the waiting command. If the browser cannot reach that address (an error page instead of the Skarbonka page that says "Wróć do terminala"), use the console flow:

```bash
cd backend && uv run skarbonka gmail-auth --console
```

Nothing listens for the redirect then, so after you allow access the browser shows an error page. Copy the whole address from the address bar (it starts with `http://127.0.0.1:` and contains `code=`) and paste it into the terminal.

In the browser flow the command waits five minutes for the browser and then stops; run it again. On any other failure it prints the reason and exits with code 1.

## Files and what they hold

| File | Written by | Holds |
| --- | --- | --- |
| `~/.config/skarbonka/gmail_client_secret.json` | you, from Google | the OAuth client id and secret |
| `~/.config/skarbonka/gmail_token.json` | `skarbonka gmail-auth` (mode `0600`) | a short-lived access token and a **refresh token** |

Both live outside the repo. Treat the token file like a password. Whoever holds a copy can act on your Gmail until you revoke it, and because the `gmail.compose` scope allows sending, that includes sending mail from your address. `skarbonka gmail-auth` creates the file with mode `0600`; if a copy or a restore changed that, run `chmod 600 ~/.config/skarbonka/gmail_token.json`. Do not copy the file into the repo, a chat or an unencrypted backup. If it leaks anyway, revoke the access at <https://myaccount.google.com/permissions> (remove Skarbonka from the apps listed there) and run `skarbonka gmail-auth` again.

## Token expiry

The access token in the token file lives about an hour. Skarbonka refreshes it by itself with the refresh token and rewrites the file; you do nothing.

The refresh token is the one to watch. **While the consent screen is in the Testing status, Google issues refresh tokens that expire after 7 days.** After that the page answers "Autoryzacja Gmaila wygasła: uruchom `skarbonka gmail-auth`". There are two ways out:

1. **Stay in Testing** and run `cd backend && uv run skarbonka gmail-auth` once a week. A repeating reminder is enough.
2. **Move to In production**: under **Audience** click **Publish app**. The 7-day limit then no longer applies, so one authorization lasts until you revoke it. The price: Google has not verified a personal app with the `gmail.compose` scope, so it shows the "unverified app" warning on every authorization. You click through it as above (**Advanced**, then open the app anyway).

Check Google's current rules before choosing: the 7-day limit, the warning and what Google requires of unverified apps that use sensitive or restricted scopes change from time to time. The starting points are <https://developers.google.com/identity/protocols/oauth2/native-app> and <https://developers.google.com/workspace/gmail/api/auth/scopes>.

## If the page reports an error

The page shows the server's message at the top. The command names are in backticks on the page.

| Message | Cause | Fix |
| --- | --- | --- |
| `Brak autoryzacji Gmaila: uruchom skarbonka gmail-auth` | there is no readable token file | run `skarbonka gmail-auth` |
| `Autoryzacja Gmaila wygasła: uruchom skarbonka gmail-auth` | the refresh token expired or was revoked | run `skarbonka gmail-auth`; see "Token expiry" |
| `Brak pliku client_secret.json: uruchom skarbonka gmail-auth` | the client file is missing or is not a Desktop app file | repeat "Store the credentials outside the repo" |
| `Brak adresatów: ustaw SKARBONKA_GMAIL_RECIPIENTS w .env` | the recipients variable is empty | set it and restart the API |
| `Szkic maila można utworzyć tylko dla rozliczenia oznaczonego jako wysłane` | the settlement is not marked as sent | click "Oznacz jako wysłane" first |
| `Brak połączenia z Gmailem`, `HTTP 4xx: …`, `HTTP 5xx: …` | Google is unreachable or refused the request; what follows the colon is Google's error code (for example `PERMISSION_DENIED`), never its free text | check the connection and retry; if it repeats, run `skarbonka gmail-auth` |
| `Gmail returned an unreadable answer` | Google, or something between Google and Skarbonka, answered with something that is not JSON, for example a proxy's HTML page | check the connection and retry |
| `PDF needs Pango: …` | the server cannot render the PDF | install the packages named in the message |
