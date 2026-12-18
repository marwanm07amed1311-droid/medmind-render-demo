# MEDMIND Data Registry

The registry records what each dataset is, where it lives, how it is classified and what it may be used for.

**It is a record only. Registering a dataset never moves, copies, deletes, replaces or imports it.**

| File | Purpose |
|---|---|
| `registry.json` | All registered datasets and owner decisions |
| `dataset_template.json` | Starting point for a new dataset |
| `validate_registry.py` | Offline validation; `--verify-zip` also checks ZIP entries |

No secret, patient value, personal name or contact value belongs in this folder. Record locations, hashes, counts and categories instead.

## Adding or updating a dataset

1. Copy `dataset_template.json` into `registry.json` under `datasets`, with a new `id`.
2. Point `members` at the data where it already lives. Reuse the existing original archive and preservation copy, and do not create another archive folder without a specific technical or security reason.
3. Fill in provenance. **Use `null` for anything unknown, and never guess.**
4. Keep `approved_uses` to what the owner has actually approved. Unapproved means `retain_only`.
5. Add a line to `history` for every change.
6. Run `python data_registry/validate_registry.py` from `Backend`.

A dataset that changes needs its count, size and hash updated, together with a `history` line.

## Field values

Allowed values are defined in `validate_registry.py`.

| Classification | Meaning | Handling |
|---|---|---|
| `database_backup_restricted` | Backups and database dumps, possibly with patient data | Preserve. No restore, import or execution without a separately approved isolated procedure |
| `patient_clinical_restricted` | Patient, clinical or diagnostic data | Restricted. Never in routine tests |
| `credential_bearing` | Holds an exposed or working secret | Never copied into working data, logs or fixtures |
| `real_provider_mixed` | Real-derived provider data, with factual, descriptive or personal content | Retained internally. Not public until reviewed and approved |
| `synthetic_test_data` | Entirely fictional | Tests only |
| `synthetic_infrastructure` | Scripts and code for a synthetic environment | Reviewed before use |
| `medical_education_content` | General health content | Knowledge use, after source review |
| `database_scripts_restricted` | Schema, seed, backup and restore scripts | Never run without separate approval |
| `generated_artifact` | Caches, saved outputs, LFS pointers | Regenerated; not a source |
| `review_required` | Status not established | Handled as restricted |
| `configuration_template` | Placeholder configuration | No working values |
| `deferred_change_set` | Code held for later approval | Not part of the working copy |

`content_kinds` separates **factual provider data**, **descriptive content that may be copyrighted**, and **personal information**, because each has different reuse limits.

## Permanent intake workflow

1. **Receive** into a restricted location. Nothing goes straight into project folders.
2. **Record the source:** name, URL or supplier, date, collector, terms.
3. **Preserve** the original unchanged, with its SHA-256.
4. **Classify.** Unknown is handled as restricted.
5. **Check sensitivity** and usage restrictions. Patient data stops here for restricted handling. Exposed secrets are reported, never copied.
6. **Validate** structure and quality, with a row-level rejection report.
7. **Find duplicates.** Merges need review and are never automatic.
8. **Review provenance:** source trust, date, conflicts.
9. **Approve the intended use,** with a named approver and date.
10. **Create a working representation,** linked to the source hash. Missing values stay null, and nothing is invented.
11. **Import** with a dry run first, in a reversible batch. Refused against an unknown target.
12. **Record** the change, last verified date and any Knowledge Base refresh.

Updates use the same path from step 2.

**Public search rule:** an unverified real provider stays internal until its source has been reviewed and its status approved. Government verification is not a universal requirement.

The import tooling for steps 6, 7 and 11 does not exist yet. It is a later roadmap phase.
