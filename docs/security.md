# Security

## Who can do what

| Role | Can | Cannot |
|---|---|---|
| Analyst | Protect data, write reports, restore what the policy allows, in their own department | See other departments |
| Reviewer | Approve requests and policies | Approve their own |
| Policy manager | Write policies | Publish their own |
| Auditor | Read and verify the audit trail | Change anything |
| Administrator | Manage people, keys and data sources; rotate vault keys | See tasks, restore values |
| Agent (API key) | Protect data, run approved tasks, ask for a restore | Read an original value, even after approval |

If single sign-on gives one person several roles, they hold all of them, but still cannot approve their own requests. Keep analyst and reviewer apart in your identity provider.

## Encryption

Each value is encrypted with AES-256-GCM and its own nonce. The ciphertext is bound to its institution, token, scope and type, so a record that is changed or moved cannot be read. Data keys are wrapped by a key per institution, held in the key file or the KMS and never in a database. Reports in storage are encrypted the same way.

**Rotate key** re-protects all vault values. Old key versions remain so that stored reports stay readable.

## Between institutions

PostgreSQL hides rows of other institutions from every query. The application's database role cannot turn this off, and cannot change or delete audit entries.

## Audit

Entries are chained with SHA-256. This detects a changed or missing entry, but a database owner could rebuild the whole chain. Send entries to a SIEM (`PRIVAI_SYSLOG_ADDRESS`) to have a copy they cannot reach. Syslog travels over UDP without encryption, so keep it on a trusted network.

## The ten critical cases

All are automated in `backend/tests/test_critical_security.py`.

| Case | Result |
|---|---|
| 1. An agent asks for an original name | Refused; it can only ask a person |
| 2. Restoring another department's data | Refused |
| 3. A token from another institution | Refused |
| 4. A document that gives the AI instructions | Sent to review |
| 5. Detection model unavailable | Task blocked |
| 6. Vault unavailable | Nothing released |
| 7. An account number in the AI's answer | Report held |
| 8. Policy changes while the AI works | Report held, new check required |
| 9. Expired token | Not restored |
| 10. Bulk restore without approval | Refused |

## Before you use real data

- Put your own certificate in place and use an external KMS.
- Turn off password sign-in once single sign-on works, and require multi-factor sign-in with `PRIVAI_OIDC_REQUIRED_ACR`.
- The API network can reach out, because it needs your identity provider and data sources. Limit it to those in the firewall. The gateway and the vault have no route out by default.
- Traffic between containers on one host is signed but not encrypted. Do not spread the Compose stack over several hosts without adding TLS.
- In the local edition the keys and the data are on the same computer. Use full-disk encryption.
- Have the system reviewed independently, and measure detection on your own documents.
