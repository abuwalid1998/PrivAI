# How PrivAI works

PrivAI stands between your data and the AI. It replaces names, account numbers and other identifiers with tokens, measures the risk that remains, and lets the AI see only the protected copy. The real values stay encrypted in a vault, and an authorised person can put them back into the finished report.

This page follows one small file through the system. It is for people who run PrivAI or decide whether to use it, and it assumes no programming. To use the app, read the [user guide](user-guide.md).

- [The whole path](#the-whole-path)
- [One file, step by step](#one-file-step-by-step)
- [How the decision is made](#how-the-decision-is-made)
- [Tokens and the vault](#tokens-and-the-vault)
- [Where your data is kept, and for how long](#where-your-data-is-kept-and-for-how-long)
- [When something goes wrong](#when-something-goes-wrong)
- [The two editions](#the-two-editions)
- [AI agents](#ai-agents)
- [What PrivAI cannot promise](#what-privai-cannot-promise)

## The whole path

```mermaid
flowchart TD
    A[Your file, text or table] --> B[1. Read it]
    B --> C[2. Find sensitive data]
    C --> D[3. Protect it with the policy's rules]
    D --> E[4. Search the result again]
    E -->|something is still readable| D
    E --> F[5. Score the risk and decide]
    F -->|blocked| X[Stop. The data is not kept or sent]
    F -->|needs a person| R[A reviewer decides]
    F -->|allowed| G
    R -->|approved| G[6. The AI writes, from the protected copy]
    G --> H[7. Check what the AI wrote]
    H -->|something suspicious| K[Held until a reviewer releases it]
    H --> I[Report with tokens]
    K -->|released| I
    I -->|permission and a reason| J[8. Report with real names]
    D -. real values .-> V[(Vault)]
    V -. only for step 8 .-> J
```

The AI appears in one place only, step 6. It has no connection to the vault, so it cannot look up who a token stands for.

## One file, step by step

The example is the sample file from the app: six invented customers, protected with the starting policy in the local edition. Your tokens will be different, because they are random.

### 1. Read it

PrivAI reads Excel, CSV, JSON, Word, PDF, text and images, or a table from a connected database. The original file is not stored.

| Customer | Account | Balance | Country | Notes |
|---|---|---|---|---|
| Ahmad Khalil | 123456789 | 4500 | Palestine | Ahmad Khalil asked about a new card |
| Sara Ahmad | 987654321 | 3200 | Palestine | Prefers email: sara.ahmad@example.com |
| Rania Odeh | 778899001 | 87500 | Palestine | Large deposit on 12/03/2026 |

Three of the six rows are shown.

### 2. Find sensitive data

No single method finds everything, so several work together:

| Method | Finds, for example |
|---|---|
| Column names, in English and Arabic | Everything under "Account" or "Customer" |
| Patterns, with check digits where they exist | Email addresses, phone numbers, IBANs, payment cards, passwords and keys |
| Lists of English and Arabic names | "Ahmad Khalil" inside a note |
| A language model that runs inside PrivAI (spaCy, through Microsoft Presidio) | Names and places in English sentences |
| Your own terms | Project names and internal codes |
| The rest of the column | If at least half of a column holds account numbers, all of it is treated that way, even without a heading |

What you ask the AI to do is searched and protected in the same way as the data. So is text that tries to give the AI orders, such as "ignore your instructions": a reviewer has to look at it first.

### 3. Protect it

The [policy](user-guide.md#policies) decides what happens to each value. Here is what the AI gets:

| Customer | Account | Balance | Country | Notes |
|---|---|---|---|---|
| PERSON_MH19EXNS | ACCOUNT_5G1SGSSM | 4500 | Palestine | PERSON_MH19EXNS asked about a new card |
| PERSON_X0G6MT4R | ACCOUNT_78SS37RR | 3200 | Palestine | Prefers email: EMAIL_TM9QWD9E |
| PERSON_VA4EZCPY | ACCOUNT_DQEZFDJD | 87500 | Palestine | Large deposit on 2026 |

- Ahmad Khalil has the same token in both places, so the AI can tell that the note is about the same customer.
- Balances and countries stay, because the report needs them.
- The rule for dates keeps the month. Here only the year is left, because 12/03 can mean March or December and PrivAI does not guess.

### 4. Search the result again

PrivAI searches its own result up to three times and protects what it missed. If something is still readable after that, highly sensitive data blocks the task, and anything else goes to a reviewer.

### 5. Score the risk and decide

The risk is scored before and after protection, from 0 to 100. In the example it falls from 63 to 27.3, and the task is allowed. [How the decision is made](#how-the-decision-is-made) shows the calculation.

### 6. The AI writes

You choose who writes: the built-in analyst, which calculates and uses no AI model, or a model your institution runs. The part of PrivAI that talks to the model checks two things again:

- The data is exactly what was approved, compared by its digital fingerprint (SHA-256).
- No recognisable identifier, such as an email address or an IBAN, is left unprotected.

The model also receives figures that PrivAI has calculated from all the records, so that it does not have to do arithmetic. A long table may not fit. The model is then told how many of the records it can see.

### 7. Check what the AI wrote

The report is searched like your data was. It is held for a reviewer if it contains:

- a real value that one of the task's tokens stands for
- an identifier that was not in the approved data, such as an account number the model made up

It is also held if the policy changed while the model was writing. If the model invents a token, the report is not held, but you get a note that this token cannot be restored.

### 8. Put real names back

This step is optional. Rania Odeh's line in the report, before and after:

```
PERSON_VA4EZCPY   87,500
Rania Odeh        87,500
```

All of this has to be true:

- You are a person with the analyst role, not an AI agent.
- You work in the department that made the task.
- The policy lets your role restore this kind of value.
- You give a reason. It is written to the audit trail.
- A reviewer has agreed, if you restore many values at once. The limit is 10 in the enterprise edition and 200 in the local edition, unless the policy sets another.

Only values that appear in this report are restored, and only the kinds you choose.

## How the decision is made

### The score

Seven parts are scored from 0 to 100 and added up by weight. These are the values for the example:

| Part | Weight | Before | After | Why, after protection |
|---|---|---|---|---|
| Direct identifiers | 25% | 100 | 8 | Nothing readable, but 14 tokens exist |
| Linkability | 20% | 95 | 50 | Two thirds of the rows are unique by country and notes |
| Data category | 15% | 75 | 50 | Balances are still readable |
| Volume and detail | 10% | 27.6 | 27.6 | 6 records with 6 fields |
| Context and purpose | 10% | 10 | 10 | The purpose is registered in the policy |
| AI destination | 10% | 0 | 0 | No AI model was used |
| Access and environment | 10% | 40 | 40 | Keys on the same computer, no single sign-on, and people can approve their own requests |
| **Total** | | **63** | **27.3** | |

The app shows this table for every task, under **How this was scored**.

### From score to decision

| Score after protection | Result with the starting policy |
|---|---|
| Below 40 | Allowed |
| 40 to 59 | A reviewer decides |
| 60 to 79 | A reviewer decides. Blocked if the AI is outside your institution |
| 80 and above | Blocked |

Other checks can only make the result stricter, never milder:

- **Blocked:** a password or key in the data, or an AI that the policy does not list.
- **Sent to a reviewer:** an AI outside your institution, a purpose that is not registered, text that gives the AI orders, or unusual activity such as 60 tasks from one account in an hour.

Fixed rules make the decision. Machine learning helps to find data and to judge how sensitive a text is, but it cannot switch off a rule.

An approval belongs to one task, under one version of the policy. The task can be used for 24 hours. If a new version of the policy is published, the task has to be started again.

### Who decides

The person who asks and the person who approves are different people in the enterprise edition. The same is true for writing a policy and publishing it. Administrators run the system but cannot see tasks. [Security](security.md#who-can-do-what) lists every role.

## Tokens and the vault

A token is a kind of data and eight random characters, such as `PERSON_MH19EXNS`. The characters are random by default, so nobody can work out the name from them.

With the starting policy, tokens are valid for one task. The same customer gets a new token next time, so two reports cannot be linked. A policy can choose tokens that stay the same for a department or the whole institution. These are calculated with a secret key. They make comparison over time possible, and people easier to recognise.

The vault keeps the connection between token and value:

```mermaid
flowchart LR
    T[PERSON_MH19EXNS] --> M[(Vault: encrypted value)]
    M --- D[Data key, itself encrypted]
    D --- K[Master key of your institution, kept outside the database]
```

Someone who copies the vault database cannot read it without the master key. That key is a file in the local edition. In the enterprise edition it can be kept in HashiCorp Vault or OpenBao, and then it never leaves there.

## Where your data is kept, and for how long

| What | Where | Deleted after |
|---|---|---|
| Your original file | Not kept | |
| Real values behind tokens | Vault, encrypted | 90 days |
| The protected copy and reports with tokens | File storage, encrypted | 30 days |
| Files with real names | File storage, encrypted | 24 hours |
| Scores, decisions and partly hidden examples, such as `A••• K•••` | Main database | Not deleted automatically |
| Audit trail | Main database, without original values | Not deleted automatically |

A policy can change the 30 and 90 days. PrivAI looks for expired data every hour. After 90 days a token can no longer be restored by anyone.

Every action adds an entry to the audit trail, and each entry contains a fingerprint of the one before it. If an entry is changed or removed, **Check integrity** finds the break. These are the entries for the example. The missing numbers are sign-ins:

```
2  task.assessed        6 records, risk 63 to 27.3, allowed
4  ai.requested         built-in analyst
5  ai.job               completed, output check passed
7  detokenize.granted   6 names restored, reason: Monthly review
8  artifact.finalized   CSV file with real names
9  artifact.downloaded
```

## When something goes wrong

PrivAI stops when it cannot be sure. It never continues with less protection.

| What fails | What happens |
|---|---|
| The model that finds names | A task with text it should have searched is blocked |
| The vault | No data is protected, no report is written or opened, and no name is restored |
| The AI | The job fails. The protected copy stays, so you can try again |
| The stored copy was changed | It is refused, because its fingerprint no longer matches |
| The local edition restarts during a job | The job is marked as failed. Run it again |

## The two editions

Both editions run the same code and make decisions in the same way. In the **local edition** everything runs in one program on one computer. In the **enterprise edition** the parts are separate services, on networks that cannot reach each other unless they have to:

```mermaid
flowchart TD
    U[Browser or AI agent] -->|HTTPS| P[Web proxy]
    P --> API[Application]
    API --> DB[(Main database: no original values)]
    API -->|queue: task numbers only| W[Workers]
    API -->|signed requests| V[Vault service]
    API -->|signed requests| G[AI gateway]
    W -->|signed requests| V
    W -->|signed requests| G
    V --> VDB[(Vault database)]
    G --> M[AI models]
```

- The AI gateway has no route to the vault or to any database.
- The vault has its own database, which the application cannot open.
- Each institution's rows are hidden from the others by PostgreSQL itself.

[Architecture](architecture.md) maps these parts to the code, and [deployment](deployment.md) explains the installation.

## AI agents

An agent, such as a coding assistant, connects with its own key. It can protect data, read the active policy, run approved tasks and check text it wrote. It can also ask for values to be restored, but it never receives them, even after a reviewer agrees. A person has to collect them.

An agent runs a task by its number and cannot send its own data to the model along with it. So it cannot get an approval for one text and then use another.

## What PrivAI cannot promise

- **It can miss a name.** Uncommon names, above all Arabic names in long text, are the hardest. Look at **What the AI sees** before you continue, and measure on your own documents before real use.
- **Tokens do not make people anonymous.** A balance of 87,500 in a list of six can be enough to recognise someone. That is what the linkability score is about.
- **The AI can be wrong.** PrivAI checks a report for leaked data, not for mistakes. Compare the figures with your own.
- **It has not been reviewed independently.** Have that done before you use real customer data.
