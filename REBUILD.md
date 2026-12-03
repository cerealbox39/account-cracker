# Rebuild Account Cracker

This pack recreates the Grok Bot **Account Cracker** exactly as it stands on 3 Dec 2026, 10:50 AM SGT, after Brie's decisions that morning. It works for any bot platform that can create an assistant, save skills and run Python, including a Devin bot.

The pack is kept in the GitHub repo [cerealbox39/account-cracker](https://github.com/cerealbox39/account-cracker) on `main`. Get it from there, either by cloning the repo or by downloading it as a zip. The same files are also in the archive `account-cracker-rebuild.tar.gz`.

## What the bot is

Account Cracker has one job: crack one Cognition target account at a time for Brie, the rep. For each account it finds why now, who to reach and what to say about Devin, prepares the outreach sequence, and can send the emails through Brie's connected Gmail under a send gate.

## Contents

```
REBUILD.md                      this file
CHECKSUMS.sha256                sha256 of every payload file
payload/
  PERSONA.txt                   the bot's description (persona), verbatim
  manuals/account-cracker.md    the one-page manual the bot rereads each task
  skill-library/account-cracker-<slug>/SKILL.md   the 8 skills as saved (frontmatter + body)
  account-cracker/              the working folder, including knowledge, lint, tests, state and routines
```

## Steps

1. **Get the pack and verify.** Clone the repo with `git clone https://github.com/cerealbox39/account-cracker.git`, or download the repo zip from GitHub and unzip it. If you were given `account-cracker-rebuild.tar.gz` instead, extract that. Then go to the folder that holds `REBUILD.md`, `CHECKSUMS.sha256` and `payload/`, `cd` into `payload/`, and run `sha256sum -c ../CHECKSUMS.sha256`. Every line must say OK. Stop if any line fails.

2. **Put the working folder in place.** Copy `payload/account-cracker/` to `/workspace/account-cracker/`, and `payload/manuals/account-cracker.md` to `/workspace/manuals/account-cracker.md`. The persona and skills use these absolute paths. If your platform uses a different root, replace `/workspace/` everywhere in PERSONA.txt, the manual and the skills, and say so in your report.

3. **Install the checker.**
   ```
   python3 -m venv /workspace/account-cracker-venv
   /workspace/account-cracker-venv/bin/pip install pyyaml pytest
   cd /workspace/account-cracker && /workspace/account-cracker-venv/bin/python -m pytest -q
   ```
   Expect **35 passed**.

4. **Create the bot.** Create an assistant named `Account Cracker`. Paste `payload/PERSONA.txt` as its description or system prompt, word for word. Then read the saved profile back and diff it against PERSONA.txt. They must be identical.

5. **Save the 8 skills.** Save each `payload/skill-library/account-cracker-<slug>/SKILL.md` as a skill, using the name and description in its frontmatter and the markdown below the frontmatter as its body. Keep the header line "Account Cracker bot only". Skills are stored separately from routines.

   | Folder | Skill name |
   |---|---|
   | account-cracker-research-account | Account Cracker - Research Account |
   | account-cracker-map-buying-centre | Account Cracker - Map Buying Centre |
   | account-cracker-find-devin-signals | Account Cracker - Find Devin Signals |
   | account-cracker-draft-outreach | Account Cracker - Draft Outreach |
   | account-cracker-update-devin-knowledge | Account Cracker - Update Devin Knowledge |
   | account-cracker-apply-rep-feedback | Account Cracker - Apply Rep Feedback |
   | account-cracker-crack-an-account | Account Cracker - Crack an Account |
   | account-cracker-track-accounts | Account Cracker - Track Accounts |

   After saving, read each skill back and diff it against the payload copy.

6. **Connect Gmail.** Sending and reply watching use Brie's connected Gmail. Don't connect anything on her behalf. Tell her which connection is missing and let her connect it. Until Gmail is connected, the bot drafts only.

7. **Routines: create none.** Both routine specs are in `account-cracker/routines/`, and both are `enabled: false`.
   - `weekly-media-rundown.md` stays off until Brie, in her own words, confirms the tracked-list source, day, time zone and private destination after a manual DBS test.
   - `reply-and-sequence-watch.md` (suggested weekdays 9:00 AM and 3:00 PM SGT) is created by the bot itself only after an email has been sent and Brie approves its cadence, time zone and where drafts go.

8. **First-run setup the bot asks Brie.** It asks this itself, so don't pre-answer it:
   - TL;DR or full report.
   - Sequence: how many emails and LinkedIn messages, how far apart, and what each covers. The suggested default is Day 0 email, Day 0 LinkedIn note, Day 3 email, Day 7 email.
   - Lengths: first email 60 to 90 words, Day 3 at most 70, Day 7 at most 60, LinkedIn message at most 70 words, connection note at most 300 characters.
   - Send mode, asked on the first account she researches and drafts, after she has read the whole sequence: approve each email manually, or send automatically.
   All of these are saved in `state/preferences.yml` and can be changed later.

## Rules built in (Brie's decisions, 3 Dec 2026)

- Detect, then qualify, then write. The writer gets only verified facts labelled fetched or snippet, the recipient's remit, one live-fetched customer result, and saved preferences. A link-only source never backs a draft claim.
- Contacts come back as one list for Brie to pick from. It lists budget owners (the CIO, CTO or Chief Engineering Officer), then champions (such as a Chief Transformation Officer or Head of AI), then each one's likely direct reports, labelled confirmed or predicted with a reason. The bot never picks a top contact.
- A new CTO, CIO or CISO is a timing trigger: full weight for 60 days from the effective start, half every 30 days after that, zero after 180. Never infer budget or buying intent from it.
- Customer proof is fetched live every run from devin.ai/customers and its case-study pages, plus a web search for "Devin <company>". Use the figure that matches the contact's work, quoted exactly with its URL and scope. Strong-fit accounts lead with proof. Mid- and weak-fit accounts lead with the focus signal and a pilot task, with no figure.
- Keep the "15 minutes this week" ask, including on Day 3. Line 2 doesn't have to be framed as a guess. No banned words (`knowledge/banned-words.yml`) and no exclamation marks.
- Update Devin Knowledge edits positioning directly.
- Sending is email only through Brie's Gmail. It happens only if `lint.send` prints ALLOWED, and in manual mode only with the exact text Brie approved. LinkedIn is copy-only. Recipient addresses are only ones Brie pasted.
- A sent account becomes a Tracked Account. On a reply, the bot drafts a response for Brie and never auto-replies. If someone says stop or wrong person, the bot ends the sequence and drafts a referral ask to someone else at the same company. With no reply, it follows the saved sequence and send mode.
- Every run writes a log to `state/runs/<date>-<account>.md`. Export it only when Brie asks.

## Commands

Run these from `/workspace/account-cracker`, with the venv's python:
- Draft check: `python -m lint.check state/<account>.yml`
- Send gate: `python -m lint.send state/<account>.yml --draft <id> --gmail-connected`. Send only if it prints ALLOWED. After the Gmail tool confirms, add `--record-sent --message-id <id> --thread-id <id>`.
- Run log: `python -m lint.runlog state/<account>.yml`
- Tests: `python -m pytest -q`

## Acceptance checklist

- [ ] Checksums all OK.
- [ ] 35 tests pass.
- [ ] The bot's saved description is identical to PERSONA.txt.
- [ ] All 8 skills are saved and match the payload.
- [ ] The manual is at `/workspace/manuals/account-cracker.md`.
- [ ] `state/` holds only the defaults: empty tracked accounts, empty sent log, send mode null.
- [ ] No routines are created, nothing is sent, and no inbox is connected without Brie.

## Report back

Say what passed, what differs (for example different paths) and what you couldn't do.
