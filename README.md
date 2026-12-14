# IT Support Portal

A local Flask and SQLite help desk for student IT support. Students can find troubleshooting guides, escalate unresolved issues and track their tickets. IT support staff can triage requests, collaborate on tickets and publish reusable guidance.

## Windows Quick Launch

1. Install Python 3.12 or later on Windows.
2. Clone this repository or download and extract its ZIP. Open the folder containing `app.py`.
3. Double-click [it_support_portal.bat](it_support_portal.bat). The first run creates a local virtual environment and downloads the dependencies. The launcher creates a demo database if needed and checks the schema of an existing database.
4. Sign in when your browser opens [http://127.0.0.1:5000/](http://127.0.0.1:5000/). If the browser does not open, paste that address into it.

Keep the launcher window open while using the portal. Press **Ctrl+C** to stop the server. If startup fails, the launcher leaves the error visible. If port 5000 is already in use, stop the other local server before trying again. Before launching a newer version against an existing database, stop Flask and back up `instance/support_portal.db`.

## Demo accounts

Both accounts use the password `DemoPass123!`. Use fictional ticket details and keep this demo on localhost.

| Role | Email |
| --- | --- |
| Student | `student@example.com` |
| IT support | `support@example.com` |

## Create accounts

- **Student:** Select **Create a student account** on the sign-in page. Enter an unused email address, a display name, and a password of 12–128 characters. Sign in through the student option.
- **IT support:** From the machine hosting the portal, run the following in PowerShell after the database has been created. Enter the staff name, an unused email address, and a password when prompted. Then use the staff sign-in page.

```powershell
.\.venv\Scripts\python.exe -m flask --app app create-staff
```

Browser registration creates student accounts only. The local staff command grants access to the support queue and its private notes.

## Accessibility settings

Open **Settings** in the header to choose **Light**, **Dark**, or **Use system setting**. The same panel offers text sizes up to **150%**, high contrast, and **Read page aloud** with a stop button. Display preferences are saved in the current browser when local storage is available.

Read-aloud requires a browser that supports speech synthesis and an installed local English voice. Keyboard users can use **Skip to main content** on portal pages and press **Esc** to close Settings. The Knowledge Base, staff queue and article editor reflow for narrower windows.

## Try a complete ticket workflow

Staff can select **Waiting on Student** from the ticket's status menu after asking a follow-up question. The ticket remains visible in its own queue filter. When its student replies, it moves to **In Progress** and staff receive an update.

If a fix fails, the student can open their resolved ticket, select **Reopen ticket**, and submit a reason. The reason appears in the public conversation and the ticket returns to **In Progress**. The student's **Ticket updates** view labels their own changes **You** and staff changes **IT support**. Reports count **Open** and **In Progress** as active.

1. **As a student**, open **Knowledge Base** and search for Wi-Fi guidance. Submit an issue such as “My laptop connects to Wi-Fi but websites won't load.” Review the suggested guide and escalate the issue if it remains unresolved.
2. **As IT support**, find the ticket by ID or description. Filter the queue by status, corrected category or assignment. Open the ticket to claim it, set its priority and reply with a published guide. Add a staff-only note and update the ticket status.
3. **As the student**, check **Updates**, open the conversation and confirm that the public reply and status change are visible. Use **My Tickets** to view or print the ticket receipt.
4. **As IT support**, use **Manage Knowledge Base** to draft, publish or archive guides. Open **Reports** to see ticket counts, ageing and time to first public staff reply, or export the aggregate summary as CSV.

## Manual setup

Run these commands from the repository folder on Windows PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe init_db.py
.\.venv\Scripts\python.exe -m flask --app app run --host 127.0.0.1 --port 5000
```

On macOS or Linux, create the environment with `python3 -m venv .venv` and run the remaining commands with `.venv/bin/python`.

For an existing installation, stop Flask and back up `instance/support_portal.db` before upgrading. Run `python -m flask --app app upgrade-desk` with your virtual environment's Python in place of `init_db.py`. Windows Quick Launch also runs this upgrade automatically. The upgrade can be rerun and preserves existing tickets, conversations, accounts and guides while adding the new status. The database and session key are stored in the Git-ignored `instance/` folder.

## How it works

Flask handles requests and sessions, Jinja renders the interface, and SQLite stores accounts, tickets, guides, conversations, notifications and audit history. The default keyword classifier routes requests into account, software, network or audio categories. Staff can correct a category while retaining the original suggestion.

For optional TF-IDF and logistic regression, install `requirements-ml.txt` and run `python train_classifier.py path/to/training.csv` with a `description,category` CSV covering all four categories. Set `PORTAL_CLASSIFIER=ai` before starting Flask. The app falls back to keyword routing if model loading or prediction fails. Only load a model you generated or trust.

To compare the two routing modes, run `python evaluate_classifier.py training.csv held-out.csv instance/classifier.joblib`. The evaluator checks for normalised overlap and reports overall and per-category accuracy. Use independently labelled, authorised, de-identified data to evaluate performance on real requests.

## Run the tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The tests use temporary databases and synthetic classifier fixtures. The Windows launcher installs the core dependencies. Install `requirements-ml.txt` before running the full suite, including the classifier tests.

This project is a local demo with seeded accounts and in-app updates. Production hosting, institutional sign-in, email verification, and external notifications require separate implementation or configuration and validation.

## Contributors

- **Wei.S (asd16pode)** designed the portal wireframes and student workflow, developed the student-facing interfaces, and prepared labelled datasets and troubleshooting guides for the original project. Contributed to UI/UX improvements and system testing.
- **Abdul Subhaan Hashmi Syed (GitHubSASH24)** reviewed and integrated troubleshooting guides, refined the SQLite guide importer, and verified setup from a fresh clone on Windows. Tested the ticket workflow from student submission and escalation through staff updates appearing in the student's account.
- **NORMAN-KE** designed the database and developed, integrated and tested the ticket management system. They also resolved technical issues and documented test results.
