# IT Support Portal

A Flask and SQLite web app that guides users through common IT issues and lets support staff track escalated requests. This repository is a local portfolio demo.

## What you can try

- Sign in as a student, describe an issue and view suggested troubleshooting steps.
- Escalate an unresolved issue into a ticket, then open **My Tickets** to track it or print a receipt.
- Sign in as IT support to review tickets, correct categories and update statuses. The dashboard records changes in the ticket's audit history.

## Run locally

Use Python 3.12 or later. In Windows PowerShell, from the repository folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe init_db.py
.\.venv\Scripts\python.exe -m flask --app app run
```

On macOS or Linux, use `python3 -m venv .venv` and replace each ` .\.venv\Scripts\python.exe` executable with `.venv/bin/python`.

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Both demo accounts use `DemoPass123!`.

| Role | Email |
| --- | --- |
| Student | `student@example.com` |
| IT support | `support@example.com` |

Try submitting “My laptop connects to Wi-Fi but websites won't load.” Escalate the issue, update its status as IT support, then sign back in as the student to see the update. Use fictional ticket details. Keep the demo on localhost because the seeded credentials are public.

## Implementation

Flask handles requests and sessions, Jinja renders the views, and SQLite stores accounts, tickets, guidance and audit records. The default classifier routes issues by keywords in four categories: account, software, network and audio. For optional TF-IDF and logistic regression, install `requirements-ml.txt`, run `python train_classifier.py path/to/training.csv` with a CSV containing `description,category` rows for all four categories, then set `PORTAL_CLASSIFIER=ai` before starting Flask. Use the Python executable from your virtual environment. The app falls back to keywords if model loading or prediction fails. Use only model files you generated or trust.

## Tests

Install `requirements-ml.txt` into the virtual environment and run `python -m unittest discover -s tests -v` with the environment’s Python executable. The suite uses temporary databases and includes synthetic classifier fixtures.

The local database and session key are generated in `instance/`, which Git ignores.

## Portfolio walkthrough

1. Sign in as a student and open **Knowledge Base**. Search within article titles and instructions or browse by category.
2. Submit a request and follow the suggested guidance. The suggestions page also links to the related knowledge articles. Escalate the request if it remains unresolved.
3. Sign in as IT support. Find the ticket by ID or description and combine status and category filters. The category filter uses the staff correction when one exists. Dashboard totals cover the entire queue.
4. Update the ticket and sign back in as the student to verify the change in **My Tickets**.

## Evaluation and deployment status

The portfolio demo uses fictional accounts and a small example knowledge base. The optional model requires separate training data. Its usefulness on real requests needs independent evaluation on authorised, de-identified examples. Keep training data separate from evaluation data and record results by category, especially for ambiguous requests.

After training, run `python evaluate_classifier.py training.csv held-out.csv instance/classifier.joblib` in the ML environment. The command rejects normalised description overlap and reports held-out accuracy for both routing modes, overall and by category. Use a trusted model you trained with the supplied training CSV.

For usability testing, ask participants to find an article, follow its guidance and escalate an unresolved issue. Record task completion, time and points of confusion. Review guidance relevance separately from classifier accuracy.

Institutional sign-in, external notifications, hosting, backups and monitoring require deployment choices and service access. The included local tests do not establish production readiness.

## Help desk workflow

For an existing database, stop the server, back up `instance/support_portal.db`,
then run `python -m flask --app app upgrade-desk` before restarting. Fresh
installations use `python init_db.py`. The upgrade command can be run again and
preserves existing tickets, guides and accounts.

- Open a staff ticket, then select **Replies, notes and assignment**. Claim
  it or choose an assignee, set its priority and review routing history. The
  staff queue can show **My tickets** or **Unassigned**.
- Post a public reply or a staff-only note. Students can reply from their
  ticket conversation. **Updates** shows unread replies and student-visible
  status changes. Student replies go to the assignee, or to IT support if
  the ticket is unassigned.
- Use **Manage Knowledge Base** to draft, publish or archive a guide. Attach
  a published guide when replying to a ticket. Archived and draft guides are
  removed from student browsing and automated suggestions.
- **Reports** shows ticket count, ageing and mean time to first public staff
  reply per category. The CSV contains aggregate counts and timings.

## Contributors

- **Wei.S (asd16pode)** designed the portal wireframes and student workflow, developed the student-facing interfaces, and prepared labelled datasets and troubleshooting guides for the original project. Contributed to UI/UX improvements and system testing.
- **Abdul Subhaan Hashmi Syed (GitHubSASH24)** reviewed and integrated troubleshooting guides, refined the SQLite guide importer, and verified setup from a fresh clone on Windows. Tested the ticket workflow from student submission and escalation through staff updates appearing in the student's account.
- **NORMAN-KE** designed the database and developed, integrated and tested the ticket management system. They also resolved technical issues and documented test results.
