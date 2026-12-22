# User guide

PrivAI Guard lets you use AI on sensitive data without showing the AI who the data is about. The same guide is in the app, under **User guide**. Links to pages assume PrivAI runs on this computer.

## What PrivAI does <!-- start -->

PrivAI reads your data, finds names, account numbers and other identifiers, and replaces them with tokens. Balances, dates and countries stay usable, so an AI can still calculate, compare and write.

<!-- lens -->

A **token** such as PERSON_7K2M9QXA stands for one real person. The same person keeps the same token throughout a task, so the AI can tell customers apart without knowing who they are. Each token also has its own small pattern, so you can spot the same person at a glance.

The real values are encrypted in a vault. Only a person with the right role can put them back, and each time is recorded.

### The first time you open PrivAI

On your own computer, a short introduction takes you through five steps:

1. What PrivAI does, with a sheet you can roll back.
2. Your account. The password needs at least 12 characters, and nobody can reset it for you.
3. A check that every part works.
4. The rules that are active.
5. A first try with invented customers.

To see the introduction again, open the account menu at the top right and choose **Show the introduction**. On a phone, the menu is under **More**.

The **Getting started** list on your first page shows what you have not tried yet. It ticks itself off as you work.

## Write your first report <!-- first-report -->

1. Open [Reports](http://localhost:8080/) and add your data. Drop a file, paste text, or choose a database if one is connected. **Use sample customers** gives you six invented people.
2. Choose the **task**, and who writes the report. The built-in analyst makes exact calculations without an AI model.
3. If you like, say what the report should cover. This text is protected too.
4. Choose **Protect data**. PrivAI shows you the result before anything goes to an AI.
5. Look at **What the AI sees**. If a name is still readable, stop, and see [Your own terms](#your-own-terms).
6. Choose **Write report**.

### Files you can use

| Kind | Formats |
|---|---|
| Tables | Excel (.xlsx), CSV, JSON |
| Documents | Word (.docx), PDF, text, Markdown |
| Scans | PNG, JPG, TIFF. These need Tesseract. |

A file can be up to 20 MB and 20,000 records, unless your administrator changed the limits. PrivAI does not keep the original file.

## Read the result <!-- result -->

### The risk score

Every task gets a score from 0 to 100, before and after protection. It looks at how sensitive the data is, how easily someone could be recognised, who will process it, and how much there is. **How this was scored** shows each part.

<!-- risk -->

With the starting policy, the score after protection decides what happens:

| Score | Result |
|---|---|
| Below 40 | Allowed |
| 40 to 59 | A reviewer has to approve |
| 60 to 79 | Blocked for an AI outside your institution. A reviewer has to approve the rest. |
| 80 and above | Blocked |

An AI outside your institution always needs a reviewer's approval, whatever the score. A rule can also be stricter than the score. For example, a password in the data blocks the whole task.

### What can happen to a value

- **Replaced with a token.** The value can be restored later, if the policy allows it.
- **Partly hidden.** Only the last characters stay.
- **Removed.** It cannot be restored.
- **Made less precise.** A date becomes a month, for example.
- **Kept.** The AI needs it, and it does not identify anyone by itself.

### Status

- **Approved:** you can write the report.
- **Waiting for approval:** a reviewer has to decide first.
- **Blocked:** this data cannot be used. The page says why.
- **Held for review:** the report is written, but the check found something in it. A reviewer has to release it.

A protected task can be used for 24 hours, and only while its policy stays active. After that, start it again.

## Download and restore real names <!-- download -->

Open a finished report and choose **Download**. You decide what the file contains:

- **With tokens only.** Safe for people who should not know the customers.
- **With partly hidden values.** Enough to recognise a record you already know.
- **With real names and values.** For the people who have to act on the report.

The last two need a reason, and the policy must allow you to restore those values. Choose only the kinds of data you need.

If you restore many values at once, a reviewer has to agree. PrivAI offers **Ask for approval**. Once it is approved, download again within 24 hours.

PrivAI deletes its own copy of a file with real names after 24 hours. The copy you downloaded is your responsibility.

## Approvals <!-- approvals -->

Reviewers find three kinds of request under [Approvals](http://localhost:8080/approvals):

- **Use protected data.** The remaining risk is too high to go ahead without a person.
- **Release a held report.** Read the report first. It may contain something that should not leave.
- **Restore real values.** Someone wants more real values than the policy allows at once.

Open the task, check the reasons, then approve or reject. Your note is kept with the decision. In the enterprise edition nobody can approve their own request.

## Policies <!-- policies -->

A [policy](http://localhost:8080/policies) is a list of rules. Each rule names a kind of data or a field, and says what happens to it.

1. Open the policy and choose **Edit** or **Add rule**.
2. Use **Try it** at the bottom to test the rules on made-up data.
3. Choose **Save as new version**. The active version does not change.
4. Choose **Send for approval**. A reviewer publishes it.

If two rules match, a **required** rule wins. After that the more specific one wins, then the stricter one. Passwords and keys can only be removed or blocked.

When a new version is published, tasks that were protected under the old one have to be started again.

## Your own terms <!-- terms -->

PrivAI does not know your project names, code words or internal numbers. Add them under [Policies](http://localhost:8080/policies), in **Your own terms**. A term can be a word in the data or the name of a column.

Do this before real use. Take a few typical documents, look at **What the AI sees**, and add what was missed.

## Dashboards <!-- dashboards -->

[Dashboards](http://localhost:8080/dashboards) show counts, never customer data:

- **Security:** decisions per day, remaining risk, refused actions and failed sign-ins.
- **Data:** what was found and how it was protected.
- **AI:** answer times, held reports, and whether each AI is running.
- **Audit:** which events happen most.

## Audit trail <!-- audit -->

Every action is written to the [audit trail](http://localhost:8080/audit), in order. Each entry is sealed to the one before it. **Check integrity** goes through all of them and tells you if anything was changed or is missing.

Original values are never written there.

## People and roles <!-- people -->

Administrators add people under [Administration](http://localhost:8080/admin). Give each person only what they need.

| Role | Can do |
|---|---|
| Analyst | Protect data, write reports, restore values the policy allows |
| Reviewer | Approve requests and publish policies |
| Policy manager | Write policies and add terms |
| Auditor | Read the audit trail and dashboards |
| Admin | Manage people, keys and databases. Cannot see data. |

People see only their own department's tasks. Reviewers see all departments.

In the enterprise edition one person cannot be both analyst and reviewer, and an administrator can hold no other role. In the local edition the first account holds every role.

**AI agents** get a key instead of a password. An agent can protect data and run approved tasks. It can never read an original value.

## Connect an AI model <!-- ai-model -->

PrivAI works at once with the built-in analyst. For written reports, connect a model that runs on your own computer:

1. Install [Ollama](https://ollama.com).
2. Download a model:

```
ollama pull qwen2.5:7b
```

3. Start a new report. Ollama is now in the **Written by** list.

[Administration](http://localhost:8080/admin) has a **System** page that shows whether the model was found. On a server, your administrator adds models in the providers file.

Small models make mistakes. Check the figures in every AI-written report.

## How it works <!-- how -->

PrivAI stands between your data and the AI. Every task takes the same path:

1. **Read.** PrivAI reads your file. The original is not kept.
2. **Find.** Column names, patterns, name lists, a language model and your own terms are used together to find sensitive data.
3. **Protect.** The policy decides what happens to each value. Real values go to the vault, encrypted.
4. **Search again.** PrivAI searches its own result, and protects what it missed.
5. **Decide.** The remaining risk is scored. The task is allowed, blocked or sent to a reviewer.
6. **Write.** The AI gets the protected copy, never the real values. It has no connection to the vault.
7. **Check.** The report is held if it contains a real value or an identifier that was not in the approved data.
8. **Restore.** If you may do so, you put real names into your own copy of the report. The reason is recorded.

If a part that PrivAI depends on is not running, the task stops. It never continues with less protection.

PrivAI keeps the protected copy and the report for 30 days, the values behind tokens for 90 days, and files with real names for 24 hours. A policy can change the first two.

The full explanation, with an example and diagrams, is in `docs/how-it-works.md` in the project folder.

## Problems and fixes <!-- problems -->

| What you see | What to do |
|---|---|
| All data is blocked | The detection model or the vault is not running. Look at **System** under Administration. |
| Ollama shows "not running" | Start Ollama and make sure a model is installed. |
| "The policy changed after this task was assessed" | Start the task again under the current policy. |
| "This assessment is too old to use" | Tasks can be used for 24 hours. Start it again. |
| A scan cannot be read | Tesseract is missing, or the picture is not sharp enough. |
| A name was not found | Add it to your own terms, then start the task again. |
| Too many attempts | Wait a minute, then sign in again. |

## Know the limits <!-- limits -->

- **Detection is not perfect.** Uncommon names in free text can be missed. Look at what the AI sees before you continue.
- **Tokens are not anonymity.** An unusual balance or a date can still point to a person. That is why the remaining risk is scored.
- **AI makes mistakes.** You are responsible for what you send on.
