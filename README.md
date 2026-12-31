# Contactly

**English** / [Persian](README.fa.md)

**A Persian-language telephone directory for internal networks**

Contactly helps employees find a colleague, department, or shared service and call its extension. Search the entire company from any page, or browse the organization chart from a division down to an individual team.

The right-to-left interface runs offline. Flask serves the pages, fonts, icons, and styles locally. SQLAlchemy stores the directory in SQLite, and Alembic manages schema changes.

[Quick start](#quick-start) / [Company demo](#company-demo) / [Administration](#administration) / [Development](#development) / [License](#license)

> **Access model**
>
> Anyone who can reach Contactly can read the directory without signing in. Editing requires a local administrator account. The commands below run the Flask development server on your own computer. Keep it on loopback and use synthetic data for previews.

## Directory features

- **Persian search.** Find people and services by name, job title, organizational unit, or extension. Search recognizes Arabic and Persian letter variants, half-spaces, and Persian, Arabic, and Latin digits. For example, you can enter extension `1811` using any of these three digit sets.
- **Two ways to browse.** View all departments in a flat grid or browse the organizational hierarchy. Each browser remembers its selection. Reset restores the company default.
- **Department totals.** Tiles count employees and services separately across all child units. Open a department to see direct members, then use the view toggle to include everyone in its subunits.
- **Shared extensions.** People and services can share a telephone number. Administrators can review likely duplicates before saving and restore deleted contacts from the recycle bin.

## Quick start

Use Python 3.14 and a POSIX shell such as Bash or Zsh. Run the commands from the repository root.

### 1. Install dependencies

```sh
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements.lock
```

If `.venv` already exists, skip the first command. Installation requires access to the packages. For an offline machine, prepare a compatible wheelhouse in advance and use `--no-index --find-links /path/to/wheels` with the install command. No Node.js build is required.

### 2. Choose a directory

| Directory | SQLite file | Local URL |
|---|---|---|
| Main directory | `instance/contactly.sqlite3` | [Port 5050](http://127.0.0.1:5050/) |
| Company demo | `instance/company.sqlite3` | [Port 5056](http://127.0.0.1:5056/) |
| Configurable demo | `instance/demo.sqlite3` | [Port 5055](http://127.0.0.1:5055/) |

Each database has its own contacts, accounts, and settings. **`CONTACTLY_DB` selects the database for both Flask and Alembic.** The port only determines where the server listens.

To explore a populated directory, skip to the [company demo](#company-demo). To start with an empty directory, continue below.

### 3. Initialize the main directory

```sh
unset CONTACTLY_DB
alembic upgrade head
flask --app app create-admin admin
flask --app app run --host 127.0.0.1 --port 5050
```

The migration creates the SQLite file and tables. The next command prompts for a password and creates the first super admin. Open [Administration](http://127.0.0.1:5050/admin/), create an organizational unit, then add a person or service.

Stop the server with **Ctrl+C** in the same terminal. For subsequent starts, see [Restart an existing directory](#restart-an-existing-directory).

## Company demo

Explore a fictional Iranian appliance manufacturer with **4,000 employees, 100 service lines, and 90 organizational units** across 10 divisions and four levels. Teams have distinct job titles, staffing levels, and extension ranges.

In a new terminal at the repository root, initialize the demo once.

```sh
source .venv/bin/activate
export CONTACTLY_DB="$PWD/instance/company.sqlite3"
alembic upgrade head
flask --app app create-admin demo
flask --app app seed-company
flask --app app run --host 127.0.0.1 --port 5056
```

Open [the company directory](http://127.0.0.1:5056/). The demo opens in hierarchical view by default. The interface labels appear in Persian. The examples below use their English translations.

- Browse **Marketing and Sales / Domestic Sales / Tehran Sales / Enterprise Sales** to find the enterprise sales team.
- Compare the **Morning Shift** teams on the refrigerator and washing machine production lines. Both shifts share a name but have different managers, staff, and extensions.
- Search for `1811` from any department to find the Network Operations Center.

The generator reads [company.csv](app/fixtures/company.csv) and refuses to overwrite an existing directory. Dotted codes identify parent units. For example, `2.1.1.1` belongs to `2.1.1`. When editing the fixture, put parents before children and preserve the employee and service totals.

### Configurable demo

Use this smaller, three-level organization to test different directory sizes. By default, `seed-demo` adds 240 employees and 27 services across 19 units.

```sh
source .venv/bin/activate
export CONTACTLY_DB="$PWD/instance/demo.sqlite3"
alembic upgrade head
flask --app app create-admin demo
flask --app app seed-demo
flask --app app run --host 127.0.0.1 --port 5055
```

To expand this demo, stop the server and specify the desired **active totals**. Repeating the command at the same size adds nothing. Lower targets never remove records.

```sh
CONTACTLY_DB="$PWD/instance/demo.sqlite3" flask --app app seed-demo --extend --people 4000 --services 100
```

## Restart an existing directory

Activate `.venv` and run **one** of the commands below. Each command selects its database for that process only. You do not need to recreate the administrator or reload sample data.

```sh
# Main directory
CONTACTLY_DB="$PWD/instance/contactly.sqlite3" flask --app app run --host 127.0.0.1 --port 5050

# Company demo
CONTACTLY_DB="$PWD/instance/company.sqlite3" flask --app app run --host 127.0.0.1 --port 5056

# Configurable demo
CONTACTLY_DB="$PWD/instance/demo.sqlite3" flask --app app run --host 127.0.0.1 --port 5055
```

If you previously exported `CONTACTLY_DB`, use `unset CONTACTLY_DB` before running other commands against the main directory.

## Administration

| Access level | Permissions |
|---|---|
| Guest or employee | Browse, search, and change the layout in the current browser |
| Contact admin | Manage contacts, imports, job levels, organizational units, and the recycle bin |
| Super admin | All contact admin permissions, plus user accounts and company settings |

Usernames are unique and cannot contain spaces. The default password minimum is five characters. Super admins can set a minimum of 5 to 128 characters in **Settings**. It applies to new and changed passwords in both the web interface and CLI.

To delete a unit, first move its child units and contacts. Contacts in the recycle bin still belong to their original unit. Restore and reassign them before removing it.

### Upgrading an existing directory

Stop the server and back up the SQLite file before upgrading. Activate `.venv`, install the updated dependencies from `requirements.lock`, then select the database with `CONTACTLY_DB`. Run `alembic upgrade head` and `flask --app app check-data` for each directory you use. Migration `0003` preserves existing job titles and assigns every existing employee the Specialist level.

### Job levels and titles

Every person has a job level. The default for manual entry and imports is **Specialist**. Under **Job levels**, assign smaller order numbers to levels that should appear first. People at the same rank are sorted by name. A person can also have a free-text title, such as *Sales Operations Manager*. The directory displays that title when present and the level otherwise. Services have a name and extension only.

### Importing contacts

1. Open **Import contacts** at `/admin/import`. Choose people or services and select the full department path, such as *Marketing / Internal Sales*. For people, choose the default level for this file.
2. Upload a file with a header row. Download a template or use your own column names and order. The people template contains first name, last name, and extension. The service template contains service name and extension.
3. Match each field to a column using the sample rows. You can also map an optional job title or use a first-name column for service names. Unmapped columns are ignored.
4. Correct any errors, review the selected rows, and adjust individual levels. Likely duplicates start unchecked. Different names may share an extension. Confirm to add all selected rows in one transaction. Existing contacts are never overwritten.

Use one department and contact type per file. Upload a UTF-8 CSV (comma or semicolon) or a single-sheet XLSX without formulas. Store extensions as text to preserve leading zeros. Each file may contain up to 5,000 data rows and 50 columns, with a 2 MiB upload limit. Complete each review step within 15 minutes.

### Configuration

| Environment variable | Default | Purpose |
|---|---|---|
| `CONTACTLY_DB` | `instance/contactly.sqlite3` | SQLite file used by Flask and Alembic |
| `CONTACTLY_SECRET` | Generated in `instance/secret` | Signing key for sessions and form protection |
| `CONTACTLY_HTTPS` | Unset | Set to `1` to require HTTPS for session cookies |

Keep the entire `instance/` directory private. Git excludes local databases, backups, and signing keys.

## Development

Install the development dependencies in the active virtual environment, then check formatting and run the test suite.

```sh
python -m pip install --require-hashes -r requirements-dev.lock
ruff check app migrations tests
ruff format --check app migrations tests
python -m pytest -q
```

| Command | Purpose |
|---|---|
| `alembic upgrade head` | Apply pending migrations to the selected database. Back up existing data first. |
| `alembic check` | Compare the selected schema with the SQLAlchemy models |
| `flask --app app check-data` | Check foreign keys and matching person or service records |
| `python -m tests.browser` | Exercise desktop and mobile layouts using installed Google Chrome and a temporary local server |
| `python -m tests.benchmark` | Measure directory and search response times with 10,000 synthetic employees |

The tests and benchmark use temporary databases. See [benchmark results](docs/benchmark.md) for the measurement method and sample timings.

## License

Contactly is distributed under the [GNU General Public License v3.0](LICENSE). Bundled assets retain their respective licenses for [Bootstrap RTL](docs/licenses/bootstrap-LICENSE), [Lucide](docs/licenses/lucide-LICENSE), and [Vazirmatn](docs/licenses/vazirmatn-LICENSE).
