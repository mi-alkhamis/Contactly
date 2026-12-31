# Changelog

## Unreleased

- Import people and services from CSV or XLSX with department selection, column mapping, duplicate review, and per-person job levels.
- Manage job levels, search by level, and order people by rank. Personal job titles are optional.
- Migration `0003` assigns existing employees the Specialist level and preserves their titles. Back up each database and install the updated locked dependencies before upgrading.

## [0.1.0] - 2026-12-26

First release of Contactly, a Persian-language telephone directory for internal networks.

### Directory

- Browse organizational units in a flat grid or a hierarchy. Each unit shows employee and service totals for its entire subtree.
- Search across names, job titles, units, services, and extensions. Search handles Persian and Arabic letter variants, half-spaces, and Persian, Arabic, and Latin digits.
- List people and services separately and allow multiple contacts to share an extension.
- Use the right-to-left interface without an internet connection. Fonts, icons, styles, and scripts are bundled locally.

### Administration

- Give employees read access without requiring an account. Use local administrator accounts to manage the directory.
- Review possible duplicates before saving, restore contacts from the recycle bin, and track who created and last edited each record.
- Set the default directory layout and minimum password length. Each browser can override the layout.

### Setup and development

- Initialize SQLite with Alembic migrations. Create administrators and check data integrity with Flask CLI commands.
- Generate a configurable sample directory with `seed-demo` or explore a fictional company with 4,000 employees and 100 services across 90 units using `seed-company`.
- Include locked dependencies, automated tests, browser checks, a search benchmark, and setup guides in English and Persian.

### Release scope

This release covers local development and evaluation. Anyone who can reach the directory can read it. Production deployment and container packaging are outside this release.

[0.1.0]: https://github.com/mi-alkhamis/Contactly/tree/v0.1.0
