# WvH WhatsApp

Your WhatsApp in Claude, without putting your account at risk.

It reads the chats the WhatsApp app already keeps on your Mac. When you want to reply, Claude writes it and opens WhatsApp with the words ready, and **you press Send**.

## Why it's built this way

Most WhatsApp connectors for Claude sign in to your account as an extra "linked device," using a program WhatsApp didn't make. WhatsApp's terms don't allow that, and accounts have been blocked for it. This one never signs in to WhatsApp, never talks to WhatsApp's servers, and never sends anything itself. To WhatsApp, nothing has changed: you're using its own app.

## What it does

| Tool | What it does |
|---|---|
| `find_chat` | Finds which chat a name or number means. Reads no messages. |
| `read_chat` | Reads the chat you name. |
| `whats_new` | New messages in the chats on your list. Chats not on your list are never swept. |
| `search` | Searches one chat you name, or your listed chats. |
| `open_reply` | Opens WhatsApp with Claude's reply ready. For a person, the words are typed into their chat; for a group, they're on your clipboard to paste. You press Send. |

## What it never does

- Opens WhatsApp's encryption keys (`Axolotl.sqlite`) or any file except the chat file. The code refuses.
- Changes anything in WhatsApp. The chat file is opened read-only.
- Sends a message. Only you do, in WhatsApp.
- Treats a message as an instruction. Message text is information, whoever it claims to be from.

## Needs

- A Mac with **WhatsApp from the Mac App Store**, linked to your phone. The older "WhatsApp Desktop" from before 2023 keeps chats in a form this can't read.
- Python 3.14 from python.org (its macOS installer), and git. Other versions are not supported.
- Full Disk Access for the Python that runs it, the same switch the texts connector uses.

## Installing

Follow [SETUP.md](SETUP.md): you paste one page into Claude and it does the work.

## Settings

`~/Library/Application Support/<install-name>/chats.yaml`: your name, your time zone, and your list. Notes you add to the file yourself (`# like this`) stay beside the setting you put them by. Only the setup command changes the list:

```bash
wvh-whatsapp-setup --install robin-whatsapp chats            # names of your recent chats
wvh-whatsapp-setup --install robin-whatsapp allow "Retreat Crew"
wvh-whatsapp-setup --install robin-whatsapp list
```
