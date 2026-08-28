# 🐦 ChirpSieve — Setup Guide

This guide walks you through getting ChirpSieve running on your own computer,
step by step, assuming **no prior coding experience**. If you can copy and paste
into a terminal, you can do this. Set aside about 15 minutes.

If you get stuck, the shorter technical version lives in the project
[`README.md`](../README.md).

---

## What you'll end up with

A private web dashboard running on your own machine that searches Twitter/X for
people who might want to buy what you sell, ranks them by how likely they are to
be a real lead, and explains its reasoning for each one.

---

## Step 1 — Install Python (3.11 or newer)

ChirpSieve is built with Python.

1. Go to https://www.python.org/downloads/
2. Download the latest version (3.11 or higher) for your operating system.
3. Run the installer.
   - **Windows:** On the first screen, tick the box **"Add Python to PATH"**
     before clicking Install. This is important.
   - **Mac:** Just run the installer normally.
4. To confirm it worked, open a terminal and type:
   ```bash
   python --version
   ```
   You should see something like `Python 3.11.x` or higher.

> **Opening a terminal:** On Windows, search for "PowerShell" in the Start menu.
> On Mac, open "Terminal" from Applications → Utilities.

---

## Step 2 — Get the ChirpSieve files

If you were given a link to the project on GitHub:

```bash
git clone <your-repo-url> ChirpSieve
cd ChirpSieve
```

If you were given a ZIP file instead, unzip it, then in your terminal navigate
into the folder:

```bash
cd path/to/ChirpSieve
```

(`cd` means "change directory" — it moves you into the project folder.)

---

## Step 3 — Create an isolated environment

This keeps ChirpSieve's software separate from everything else on your computer.

```bash
python -m venv .venv
```

Then **activate** it:

- **Windows (PowerShell):**
  ```bash
  .venv\Scripts\activate
  ```
- **Mac / Linux:**
  ```bash
  source .venv/bin/activate
  ```

You'll know it worked when you see `(.venv)` at the start of your terminal line.

> You need to activate the environment every time you open a new terminal to run
> ChirpSieve.

---

## Step 4 — Install ChirpSieve's building blocks

```bash
pip install -r requirements.txt
```

This downloads everything ChirpSieve needs. It may take a minute or two.

---

## Step 5 — Get your API keys

ChirpSieve needs two accounts to work. Both have free options.

### A) TwtAPI (to read Twitter/X)

1. Go to https://twtapi.com and sign up.
2. Find your API key in the dashboard.
3. Keep this tab open — you'll paste the key in Step 6.

### B) An AI provider (to understand the tweets)

Pick **one**. If you want to start free, **Groq** is a great choice.

| Provider | Cost | Get your key here |
|---|---|---|
| **Groq** | Free tier | https://console.groq.com/keys |
| **OpenAI** | Paid | https://platform.openai.com/api-keys |
| **OpenRouter** | Paid, many models | https://openrouter.ai/keys |
| **Ollama** | Free, runs on your PC | https://ollama.com (no key needed) |

Copy your chosen key somewhere safe for the next step.

---

## Step 6 — Enter your keys

The project comes with a template file called `.env.example`. Make your own copy
of it called `.env`:

- **Windows (PowerShell):**
  ```bash
  copy .env.example .env
  ```
- **Mac / Linux:**
  ```bash
  cp .env.example .env
  ```

Now open the new `.env` file in any text editor (Notepad, TextEdit, VS Code) and
fill in your keys. It has six lines:

```env
TWTAPI_KEY=paste_your_twtapi_key_here
LLM_API_KEY=paste_your_ai_key_here
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
CHIRPSIEVE_USERNAME=admin
CHIRPSIEVE_PASSWORD=pick_a_strong_password
```

**Match the last three lines to your AI provider:**

- **If you chose OpenAI:** leave `LLM_BASE_URL` and `LLM_MODEL` as they are, and
  paste your OpenAI key into `LLM_API_KEY`.
- **If you chose Groq:**
  ```env
  LLM_API_KEY=your_groq_key
  LLM_BASE_URL=https://api.groq.com/openai/v1
  LLM_MODEL=llama-3.3-70b-versatile
  ```
- **If you chose OpenRouter:**
  ```env
  LLM_API_KEY=your_openrouter_key
  LLM_BASE_URL=https://openrouter.ai/api/v1
  LLM_MODEL=anthropic/claude-3.5-sonnet
  ```
- **If you chose Ollama (local):** first run `ollama pull llama3.1` in a
  terminal, then:
  ```env
  LLM_API_KEY=ollama
  LLM_BASE_URL=http://localhost:11434/v1
  LLM_MODEL=llama3.1
  ```

Save the file when you're done.

> **Keep `.env` private.** It holds your keys. Never share it or upload it
> anywhere. The project is already set up to never include it when sharing code.

> **Why username + password?** ChirpSieve has a built-in password gate. Anyone
> who opens the app sees a login screen and can't use it without these two
> credentials. If you skip them, the login screen always rejects every attempt —
> so do set them. Use a strong password; nobody else needs to know it.

---

## Step 7 — Launch ChirpSieve

```bash
streamlit run app.py
```

Your web browser should open automatically to the dashboard (usually at
http://localhost:8501). If it doesn't, copy that address into your browser.

---

## Using the dashboard

1. In the main box, describe **who you're looking for** in plain English —
   e.g. *"People asking for help editing their podcast."*
2. In the second box, describe **what you offer** — e.g. *"Podcast editing
   service."*
3. Click search. ChirpSieve fetches and scores the tweets.
4. Each result card shows a **score badge**, the tweet, a **💡 AI Note**
   explaining why it's a lead, and a link to open it on X.
5. Use the **minimum-score slider** to hide weaker matches, sort the feed, and
   **export to CSV** to work your leads elsewhere.

### Changing your AI provider later

Just edit the three `LLM_*` lines in your `.env` file (see Step 6), save, and
**restart the app**. No other changes are needed.

> Keys are intentionally NOT editable from the app UI: secrets must never be
> rendered into the browser. Edit `.env` directly — it is the single source
> of truth for all keys (TwtAPI + LLM).

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `python: command not found` | Python isn't installed or not on PATH — redo Step 1 (tick "Add Python to PATH" on Windows). |
| `(.venv)` not showing | Re-run the activate command from Step 3. |
| "No results" every time | Check your keys in `.env` are correct and your prompt describes real, current conversations. |
| Authentication errors | Double-check `TWTAPI_KEY` / `LLM_API_KEY` are pasted correctly with no extra spaces. |
| Changed `.env` but nothing changed | Stop the app (Ctrl+C in the terminal) and run `streamlit run app.py` again. |

---

## Where to learn more

- Everyday use and provider switching: [`README.md`](../README.md)
- Full system design and architecture: [`ARCHITECTURE.md`](../ARCHITECTURE.md)

