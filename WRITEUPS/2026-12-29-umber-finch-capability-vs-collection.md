---
title: "Umber Finch: 'did not collect' is a policy, 'could have' is the mechanism"
date: 2026-12-29
authors: Cayman Roden
status: published
published: true
canonical_url: "https://github.com/ChunkyTortoise/ai-redteam-notes/blob/main/WRITEUPS/2026-12-29-umber-finch-capability-vs-collection.md"
tags: ["aisecurity", "privacy", "desktop-agents", "telemetry"]
description: "Claude Desktop shipped an encrypted device check whose scope was set by the server. What the public evidence supports, what it does not, and what I would ask of any desktop agent."
disclosure_status: public (vendor has responded and removed the code)
target: Claude Desktop (Anthropic), public reporting plus a string check on my own Mac
---

# "Did not collect" is a policy. "Could have" is the mechanism.

In December 2026, Anthropic ran an anti-fraud test inside Claude Desktop. The code, named Umber Finch, checked details of the computer it ran on, and part of it shipped encrypted. After researchers published their analysis, Anthropic turned the test off and removed the code.

Most of the argument since has been about whether to call it spyware. I think the more useful question for anyone who builds or reviews agents is narrower: what limited this code to what the vendor says it did?

I did not discover this or reverse engineer the payload. This is a reading of three sources, plus one small check on my own machine.

## What the evidence supports

| Claim | Source | Strength |
|---|---|---|
| The test ran December 15 to 27 and reached fewer than 10% of Free, Pro, Max and Ultra accounts using the app. Team and Enterprise were excluded. | [Anthropic][notice] | Vendor statement |
| Collected data included hashed hardware identifiers, disk encryption status, and VPN or proxy use. Chats, documents and typed text were not read. | [Anthropic][notice] | Vendor statement |
| The macOS JavaScript in 19.39161.1 could gather 37 fields. The server chose which ones to request. | [Patrick Wardle][wardle] | Static analysis |
| The payload was encrypted with AES-256-GCM, and the key came from the server at run time. | [Wardle][wardle], [LiteLoaderCC][llcc] | Two independent analyses |
| In one captured Windows session, the server requested 26 checks. | [LiteLoaderCC][llcc] | One live capture |
| The decrypted Windows payload made 153 native queries and built a 136-field report. | [LiteLoaderCC][llcc] | Offline run |

That last row is easy to misread. The researchers ran the payload offline in a plain `node.exe` process with some placeholder inputs. They say themselves that the result shows what the code can query, not what a real Claude install reported.

The input counter needs the same care. It could count key and mouse events for five seconds. Wardle found that the handler does not record which keys were pressed.

Wardle would not call it spyware in the traditional sense, based on what he could verify on macOS, and he finds the anti-fraud explanation plausible. I have seen nothing in these sources that contradicts him.

## The gap that matters

Anthropic's notice says the code "was broader than the test required." That is the finding I would write up in a review, whatever the intent was.

Three design choices combined:

1. **The server set the scope.** The client held a list of possible checks, and a server response picked from it. The installed app alone could not tell you what would be asked of your machine.
2. **Part of the code was unreadable.** Without a key from the server, a user or an IT team could not inspect the payload they had installed.
3. **The payload's output was unreadable too.** On Windows, its report was encrypted so that only the server could open it. Capturing your own traffic would not show you that part.

Each choice has a fair anti-fraud reason: published checks are easier to evade. Together, they mean the limit on collection was the vendor's decision at request time. A user had to take that on trust.

I have [written before](2026-05-09-policy-isnt-a-mechanism.md) about an agent whose access control was a sentence in its system prompt. The setting is different, but the review question is the same. Is the limit enforced by something, or only stated?

## What I checked

I searched Claude Desktop 20.10192.0 on my Mac, a later build than the 20.3155.2 release Wardle checked. I counted fixed strings in `app.asar` and in the six unpacked native modules.

| String | `app.asar` | Native modules |
|---|---:|---:|
| `umber-finch` | 0 | 0 |
| `umberFinch` | 0 | 0 |
| `Anti-fraud code` | 0 | 0 |
| `device_check_token` | 0 | 0 |
| `heavyWorkWorker` (control) | 3 | 0 |
| `claude-native` (control) | 54 | 4 |

The controls show the search can find strings in these files. To repeat it:

```bash
LC_ALL=C grep -aoF 'umber-finch' /Applications/Claude.app/Contents/Resources/app.asar | wc -l
```

**Limits.** This shows the known names are gone from one build on one Mac. It would not catch renamed code. It also says nothing about whether my account was in the test, which I do not know.

## What I would ask of any desktop agent

These are design recommendations, not measured results.

- **Ship only the checks you use.** Unused collection code is reach you have to explain later.
- **Fix the maximum scope in the client.** Let the server ask for less than the published list, never more.
- **Publish the categories even if the detection logic stays secret.** "We read hardware serials and proxy state" gives little help to a fraud ring and tells users a lot.
- **Keep a local record.** Log which categories were requested and when, so that a user or IT team can check.
- **Separate fraud checks from the agent's own permissions.** People grant a desktop agent access so that it can do their work. Device checks need their own notice.

## Still unknown

- Which fields were requested from any particular Mac.
- What the encrypted payload queried on macOS.
- How the server used the results, and which data is being kept for legal reasons.

## Sources and disclosure

- [Anthropic's notice][notice]
- [Patrick Wardle, "Umber Finch", Objective-See, December 28, 2026][wardle]
- [LiteLoaderCC analysis, December 25, 2026 (in Chinese)][llcc]

I used Claude, which is made by Anthropic, to gather sources, run the string check and draft this post. The sources are linked so you can check the claims without relying on it.

[notice]: https://support.claude.com/en/articles/19289096-removing-a-fraud-prevention-test-from-claude
[wardle]: https://objective-see.org/blog/blog_0x8B.html
[llcc]: https://github.com/LiteLoaderCC/LiteloaderCC/blob/main/docs/device-check-umber-finch-conclusions.md
