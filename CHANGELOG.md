# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project follows [Semantic Versioning](https://semver.org/). Commits follow [Conventional Commits](https://www.conventionalcommits.org/), so entries can be derived from them.

## [Unreleased]

### Added

- Lecture assistant, round of 29/12/2026 (`docs/05-ai/LECTURE_TUTOR_DESIGN_20261215.md`, section 10): it says when a page or a question is about a
  picture it cannot see, points to another lecture of the class that holds what this one does not, answers English questions and lectures, and takes a
  report that an answer was wrong. A lecturer can have practice questions drafted from a lecture, each checked against its page and solved again before it
  is shown; nothing is stored until it is taken. A practice question can be taken to the assistant. Concept proposals now work for ordinary classes.
- Learning materials on a server: scanned PDFs can be read (the lecturer reviews the text before students get it) and PowerPoint can be uploaded. Every
  file is read by a process of its own without network or access to the server's data (`campus247-reader`, `docs/CLOUD_OCR_WORKER_DESIGN_20261219.md`).
- A face for the assistant and marks for the site, all drawn in the code (rules: `apps/web/DESIGN.md`): the assistant in five poses, an icon with the
  colour of its area beside every page title, marks for courses and people, drawings for empty parts, and a tick when something was really sent. Amounts,
  dates, steps and phone numbers in an answer get a clearer form; the words of the answer stay as they are.
- "Xem trang văn bản gốc": the page of the original PDF a cited passage stands on, as a picture under the answer and in the source drawer. The same
  checks as for reading the passage apply, and only the cited page is drawn. Switch `chat.source_pages`, off by default, on in the cloud and audit profiles.
- Lecture assistant, after a review by four experts (`docs/05-ai/LECTURE_TUTOR_DESIGN_20261215.md`, section 9): lectures of any length, questions
  about a page by its number, a summary that reads the whole lecture and names the pages it read, a question back when a question is unclear, and no
  homework answers. A failure of the system no longer counts as one of the day's questions. Documents that can be asked about are marked in the class,
  "Hỏi AI" stands in the head of the reader, and on a phone a citation brings its page into view. `infra/cloud/enable_lecture_assistant.py` sets it up
  on a server, with sample lectures and practice sets.
- Class records, behind seven switches that are all off (plan and results: `docs/ACADEMIC_RECORDS_PLAN_20261224.md`):
  - "Lớp của tôi" (`/classes`): lecturers see the classes they teach with student codes, attendance and marks; students see their classes, classmates (code, name, home class) and their own records. Class lists export to Excel.
  - Attendance for each session, the share of lessons missed against the 20% limit, and leave requests that the lecturer answers. The sheet of a session lists its corrections, and the table of the term exports to Excel.
  - Marks from the scheme of a course to publication: the lecturer enters them by hand, by pasting or from a file, the head of department approves, the training office publishes. A correction after publication keeps the old result, shows on the sheet, and can be taken back until somebody answers it. Up to 40 approved classes are published at once.
  - "Kết quả học tập" (`/grades`): published results, averages and credits. The prerequisite check of registration reads them. Once a mark sheet is handed in, changes to the class list behind it are stopped or need a warning to be accepted.
  - "Hồ sơ sinh viên" (`/student-records`) for the training office, and without marks for officers who handle a request of the student. Each opening is logged.
  - "Thông tin cá nhân" (`/account`): code, class, contact details, one's own password and the sessions that are open.
  - The system administrator makes and changes accounts, one by one or from a file, and hands out temporary passwords that last 72 hours. A change ends the sessions of the account in every API process.
  - The assistant answers questions about one's own attendance and marks from the records; no model sees a mark.
  - Whoever typed, sent, proposed or approved marks does not take the last step on them. Recognised credit can be corrected after publication, a class
    whose lessons are over can get another lecturer, and absences, leave requests and typed marks stay when a student leaves a class and registers again.
- Class records, second round, behind eight more switches that are all off (plan and results: `docs/ACADEMIC_RECORDS_ROUND2_PLAN_20261225.md`):
  - "Chương trình của tôi" (`/programme`): what a student has passed and still has to study, and the figures beside the published conditions for an academic warning. It decides nothing.
  - "Cố vấn học tập" (`/advising`): the training office assigns an advisor to a home class for a period; the advisor sees the students of that class only while assigned, and each opening of a record is logged.
  - Coursework inside a class: set, hand in (files pass the malware scanner), late and repeated attempts, mark, return, and send into one component of the mark sheet through its usual preview.
  - Examination lists (`/exams`): candidate numbers, rooms, invigilators, absences, a printed sheet and an Excel file. Missing more than 20% of the lessons only puts a flag on the list.
  - Requests to sit an examination later, and appeals that reach the lecturer of the class and close with an answer.
  - "Dạy và đổi buổi" (`/teaching`): a lecturer asks to call off a session and proposes another; the training office decides and the timetable follows.
  - "Tình hình tuần" (`/overview`) for the academic board: numbers only, groups under five students are not given exactly.
- `scripts/seed_academic_records.py` (sample records for the simulated semester) and `scripts/check_academic_records.py` (whether the records add up; `--before-rollback` lists the accounts to lock before older code runs).
- `openpyxl` 3.1.5 for Excel files.
- Sign-in log for the administrator (90 days), limits by name and network, two alert rules, and `scripts/rotate_identity.py` to replace passwords and signing keys.
- A daily number of assistant questions, images and recordings for each person (100 questions in the cloud profile).
- `infra/cloud/deploy.py`: pack a commit, install it with a backup and a migration, check it from outside (`smoke.py`), and take it back by itself when a check fails. It names settings that no code reads. Terraform can watch the site from outside and send an e-mail (off until a domain and an address are set).
- A help page (`/help`) for each role, open without an account; the sign-in page links to it and to the privacy notice.
- CI: lint, types and import layers; tests on a real PostgreSQL; the deployed application in user journeys, through the API and in a browser; a floor for line coverage; known vulnerabilities and licences. The lists of exceptions may only get shorter.
- `contracts/openapi/v1/runtime.json`, generated from the deployed application and compared in CI.
- The server kit installs the knowledge worker: a unit of its own (`campus247-worker`), an entry in `/health/ready`, a watchdog alert when it stops, and Tesseract for scanned pages. Before, nothing on a Linux server processed the documents added there.
- Approving many documents at once, the differences between a new version and the one in force, and the recognised text beside its page, on the page for adding documents.
- The crawler covers sources with more pages than one run may read, joins a notice published as pictures into one document when every page is there, and names in its report every address it could not use and why.
- The crawler can read the files that school pages show from Google Drive, through the Drive API with a free key of the owner (`CAMPUS247_GOOGLE_DRIVE_KEY_FILE`). Without a key each file is named in the report together with its article; a file somebody added by hand is reported as already there.
- The list of added documents can be searched by title, with or without Vietnamese accents (`GET /documents?q=`).
- `CAMPUS247_RAG_V2_KEEP_BUILDS=<n>` lets the worker remove older index builds. Off by default: nothing is deleted.
- Training office (features `training.office` and `training.registration`, on in the cloud profile): academic-year plans with approval, course sections, lecturer assignment, timetabling with room, lecturer and student clash checks, exams, course registration rounds, and changes after a term is final. Published timetables reach the students' own timetable and the learning classes. Scope and what is not done: `docs/TIMETABLE_BUSINESS_PLAN_20261221.md`.
- A card asks for confirmation before an important action (send, publish, approve, reject, cancel, delete), and every write shows a short message with its outcome. Each role sees exactly the pages the access matrix gives it.
- The system administrator can delete tickets, room bookings, rooms, announcements and reply templates, and restore them and deleted courses, class meetings and exams. A deleted record is hidden everywhere and kept; the audit log says who, when and why, and cannot be deleted itself. A record comes back only if it still fits: the room is free and the timetable rules hold.
- Every page carries its own content security policy and runs only its own scripts. CodeQL scans the Python, TypeScript and workflow code on every pull request and on `main`.
- CI runs a second backend job, "Backend API & Services Gates": the API, training office, announcements, learning, operations and knowledge tests that need nothing outside the repository. What a clean checkout cannot run is still printed as not run.
- An edit of a sent announcement that falls under the second-approval rule waits for a second person. The approver sees the text, links and audience, and the current version beside the proposed one.
- "Hôm nay" (`/`) is the page after sign-in. It shows what is on today and what waits for the account: classes, exams and requests for a student; the queue, missing answers, withdrawals or plans for each office. Each figure opens the list behind it.
- Visitors can read the school's public announcements and the privacy notice. Any other page shows one sign-in card in place of parts that fail one by one, and a page for another role says who it is for.
- Every page has its own browser tab title, and the site has a favicon. The app icons and the 404 page use the graduation-cap logo of the menu.
- RAG evaluation: 600 new questions, a recorder that pays once for each model call, and blind reading in place of a judge model (`evals/gate/README.md`).
- Requests about personal data have a desk: `/privacy` sends a request to correct or delete data and shows the answer, the administration page has the queue, and nobody handles their own request while another administrator can. Each person can download a copy of their own data (`GET /v1/privacy/export`).
- Training office: an approved year plan can be taken back for a correction with a reason; terms, courses, classes and planned lessons can be edited; a term or a draft year entered by mistake can be dropped while nothing depends on it. Exams can be added, moved and cancelled after the class lists are final, and a running class can be handed to another lecturer from its next lesson on; each lesson counts in the hours of the lecturer who held it. Everybody the change concerns is told, with the old and the new schedule.
- Course registration: a student can take back a withdrawal request or a wish that waits for an answer, the office can decline a wish with a reason, and a planned round can be edited or removed.
- Learning: lecturers take down a question or a reply with a reason; a published question set can be retired; an archived class can be opened again by the training office; any lecturer of a class ends a presentation left open; new material, questions and answers also reach the bell. Switching off downloads for the students of a class no longer stops its own lecturers.
- Rooms: a room can be put into maintenance, and the people who booked it or teach in it are told. An officer hears of a new request, and gives a reason for cancelling someone else's booking.
- Announcements: the author can list who has not confirmed reading.
- Timetable: a calendar file (`.ics`) from the week on screen. To-do list: a task hidden by mistake can be taken back; the button says "hide", because only the source knows that a notice was confirmed or a case answered. Notification settings: install Campus 24/7 as an app.
- Drafts of service requests can be deleted by their owner.

### Changed

- The privacy notice (version 1.1.0) says where a question goes: what is sent to the outside model provider, what is stopped before it, that images and voice stay on the server, and that conversations stop opening after 30 days but are not deleted by themselves.
- Every error has one shape and one request id, which is also on each log line. Failures that were worked around in silence are written down. The journal keeps 30 days.
- The safety gate runs the graph that answers people, with a fake model, instead of a copy of its rules.
- The decision records say what runs: one Google Cloud server (ADR-017), where data lives (018), RAG v2 and the agents (019), background jobs (020). The AWS design is marked as never deployed.
- Pages send far less before they work. The prototype's sample data, the English text, the chat's Markdown renderer, the sources workspace, the PDF viewer and the demo screens are no longer part of every page; each is downloaded where it is used. "Hôm nay" went from 389 KB of compressed script to 229 KB, sign-in from 416 KB to 193 KB, and `apps/web/src/test/page-weight.test.ts` fails if one of them comes back.
- Browsers keep the fonts (30 days) and the icons (a day) between visits, and ask whether other static files changed instead of downloading them again. A new version of a font needs a new file name.
- The document itself asks who is signed in and which features are on, before the page's code has arrived. "Yêu cầu của tôi" and "Dịch vụ học vụ" read the account, the drafts and the cases together instead of one after the other.
- The service worker lets the browser ask for a page while the worker starts, and keeps the files its offline page needs: without them an error stood in place of "Bạn đang ngoại tuyến".
- A page asks `/v1/features` once; "Hôm nay" asked nine times. The extended-Latin fonts are downloaded only for text that needs them.

- Every decision about a document names the state it was taken in. A document somebody else has just handled answers 409 `DOCUMENT_STATE_CHANGED` instead of being overwritten.
- A scanned page read with little confidence is named and left out; the average of the document no longer hides it. Texts typed in fonts from before Unicode (TCVN3, VNI) are refused with advice.
- A release waits until the index of the one before it is built and loaded. Before, approving in several batches kept restarting the build and nothing reached the assistant until the last one.
- A decision taken on the older knowledge page (withdrawn, refused, published) moves the document here as well.
- `GET /v1/knowledge/platform/versions/{id}/rendition` takes `part=text`: the words of each page and how they were read, without the geometry.
- Answer-gap reports: each person may send 10 a day, besides the limit for everyone, and full names in the text are hidden before it is stored. The consent text says so and asks again.
- While the web frontend restarts, visitors see a waiting page (503) that reloads by itself, not an error. The site has a `robots.txt` that keeps search engines out.
- Exam reminders go to every student account with an upcoming exam, and reminders for exit tickets and practice also work when the learning store is PostgreSQL. Before, a cloud deployment sent them to one account or not at all.
- A person who is the only approver may approve their own document and have it served; the mark written at review time is what every later step checks.
- The nightly retrieval check measures what the answering service does (its vocabulary, no rerank call). A baseline measured the old way is not compared; the run asks for a new one (`nightly_retrieval.py adopt-baseline`).
- A procedure whose quoted clause no longer matches the served documents is switched off and logged. Before, the API did not start.
- The whole web interface is redrawn on the existing look (blue, left menu, rounded white cards), for every role, on phone, tablet and desktop, light and dark: page layouts, dialogs (sheets from the bottom on a phone), forms that open next to their row, empty, error and loading states, and the wording. `apps/web/DESIGN.md` describes it.
- Wide screens get their own layouts, up to 1480px: the case desk with a list and a case that scroll on their own, announcements read beside their list, a month beside the week, filters beside free rooms, credits beside course registration. "Hôm nay" shows the next entry and the week, or the figures of an office, on its blue card, and the cases, plans or requests to start with. The phone layout stays.
- The search box is a command panel (Ctrl K): frequent actions, pages, own cases, a question to the assistant. The bell opens the newest notifications in place. Keys for repeated work: J, K, R in cases, arrows and T in the timetable, `?` for the list and the switch that turns them off. Pressing a free hour of the week adds an event there.
- Announcement notifications open the announcement itself (`/announcements?id=…`).
- A toast says "saved" only when something was saved. Asking a question, checking a rule and previewing are silent.
- `scripts/qa/web_acceptance.mjs` follows the new screens.
- One name for each thing on every page and in every notification; `apps/web/DESIGN.md` lists the words. The student pages in English no longer show Vietnamese sentences of the interface, and the 404 and waiting pages follow the chosen language.
- Announcements: a draft can be saved, taken up again and deleted, sent at a chosen time, or called back before it goes out; the author sees why one was returned.
- Training office: a confirmation says what changes in words ("bộ môn", "sĩ số tối đa"), notifications name the course and not its code, and two terms with the same name show their school year.
- Knowledge releases show only the actions possible in their state. A lecturer can correct a question of an unpublished practice set, and is told which question has a quote that is not on its page.
- Exit-ticket reminders stop when the reminders on "Hôm nay" are on, as exam reminders already did, so nobody is reminded twice. Reminders open the class session they are about.
- Policy rules: the approval belongs to one text. It lapses when the text changes, and nobody approves a rule they wrote or changed last unless they are the only reviewer, which the audit log says. A restart no longer publishes the file back over a rule people changed.
- Announcements: a lecturer writes only to the class sections they teach, nobody signs for another office, an important change asks for the confirmation again, and an expired notice is never sent.
- Feature switches: a change for some people only is checked in full, shown and counted, and can last 1, 7 or 30 days. The switches for the English interface and the installable app now take effect in the browser. Device notifications depend on the installable app.
- A procedure in progress is dropped after 30 days without a change, not 30 days after it began, and is judged again when its playbook was updated.
- The special schedule of a class (weekend or concentrated teaching) is decided by the board by the class code, at any time.

### Fixed

- The assistant refuses a sentence that turns a limit round ("tối đa" for "tối thiểu", "K70 trở về sau" for "K70 trở về trước") although each of its
  figures stands in the source.
- "Em trúng tuyển năm 2019" names cohort 64. An answer from a regulation that is not for the cohort asked about says so first and cites the article that
  says for whom it is.
- One address that a source breaks at the "@" no longer makes the whole answer unshowable; only the address is replaced by a pointer to the source.
- A question with the initialism of a major ("K69 QLĐT") is read as typed when its restatement would name something else.
- A server without the receipts that prove a regulation comes from the school says so in its log (`publication_receipt_missing`); it withheld answers about
  discipline with nothing to show why. A receipt written on Windows is read on Linux. The guide of `infra/cloud` lists these files.
- The assistant answers a question about "từ 05/01 đến 10/01" or "thứ 2 đến thứ 6" for every day of the range, reads "tuần sau nữa" and the school year
  of a term, and no longer takes "có những" for the lecturer "cô Nhung" or a course name inside the name of a programme.
- Telephone numbers written in groups, student codes and citizen numbers are masked in lectures, support cases and documents before a model reads them.
- The gateway names what the provider refused with (402 no balance, 401 key, 429 too fast) and an alert reports five failed calls in a row.
- A hint of the practice tutor no longer quotes half a sentence whose other half, on the next line of the PDF, is the answer.
- A document whose title held a long number was refused by the outbound policy again and again; a rule-change sentence that fails its check is paid for once.
- A restart of the model server is over when the new process answers. Before, the port of the ending one counted, and an API started right after it had no search index until its next start.
- A person whose case waited for them more than once: every pause is taken off the deadline. Practising again before the due day keeps the next review day.
- A key used again for another booking or announcement is refused with 409 instead of answering with the first one.
- Help desk: an unsent answer waits in the tab, and a case is not decided over a message the student has just sent. Requests end after 30 seconds and say when it is not known whether something was saved.
- While the database is away an answer is 503 with `Retry-After`; it was 500. The assistant and the request limiter call it an outage, no longer a crowd, and it is in the log.
- `contracts/openapi/v1/runtime.json` describes the route that answers where two are registered for one address (seven of them, among them booking a room and sending a ticket); it showed the unused one.
- A request refused before it reaches its route (session, size, rate, a feature that is off) carries its request id in the answer and in the log.
- Links and buttons that were smaller than 44 px on a phone, on the sign-in page and in the assistant. The privacy notice names the technical log and its 30 days.
- Answer receipts and gap reports past their promised age are deleted; they were kept for ever.
- The edge of a field, example text and tick boxes can be seen in both themes (3:1 and 4.5:1).
- `seed_demo_campus.py align` also moves the training office's imported exams and lessons when the simulated semester changes. It moved only the people's timetables, so the two showed different rooms and the next publication would have put the old rooms back. What the office changed itself is left alone.
- Every request body has a size limit: small before sign-in, 4 MB after it, and the upload routes keep their own. A student may attach 200 MB of files a day, and a file refused after its scan is not kept. A sign-in name with accents is refused like any other wrong name, not with a server error.
- An announcement that needs a second person is not approved by whoever changed its draft last or sent it for approval; before, only its author was refused. Those people are no longer told that it waits for them.
- Device notifications: an outage of the network or of the push service no longer switches a device off for good, and a device that was given up on is tried again when its browser checks in.
- A date or month said without a year is the closest one, so in January a question about December means the one that has just passed. A year that was said is kept.
- The sign-in page says that Campus 24/7 is an independent project and not a service of HUCE, and asks people not to type their school password.
- A page that fails and a wrong address say so in Vietnamese or English and offer a way back. Escape and Tab act on the confirmation in front, not on the dialog under it. Enter no longer erases a question typed while the lecture assistant answers. A form says when a filled field has the wrong shape, not that it is empty.
- After a publication the retrieval index is rebuilt from the one that is answering. Before, an older build of the same release in the registry was taken, and the new index lost the page layouts and context sentences of the configured one.
- Dependencies (23 Dec 2026): pypdf 7.2.0, a new major version, closes GHSA-vxwm-8m4v-3m2w (a crafted PDF could use a very large amount of memory). The text read from PDF files is unchanged.
- Crawling, after the first runs on the real pages of huce.edu.vn, ctsv.huce.edu.vn and sinhvien.huce.edu.vn (23 Dec 2026): a run reads new notices before the menu of the site and before older parts of a list; the footer, the columns beside an article, the visit counter and the banner of a section stay out of its text and title; an article with three columns is no longer taken for a list; the forms and decisions kept in the school's file manager are read; a notice whose pictures the school closes to crawlers says so in the report.
- Adding documents: automatic numbering, merged cells, formulas and text boxes of Word files; one document the system fails on no longer holds up the others; an index build that was stopped or lost is made again.
- Crawling: the text of a page no longer changes with the day, the visit counter or the side boxes, so an unchanged page is not proposed as a new version; one broken link or slow page no longer ends a run; a source that never answered, or only with server errors, is reported as failed.
- Crawling: the date of an article is no longer taken from the clock of the site or from other news; the summary, tables and articles beside the longest part of a page are kept; a notice of one sentence or one picture is found beside a long column of news; attachments a run had no time for are read first in the next one.
- Crawling: visit counters and contact boxes beside an article stay out of its text; the date of a notice posted today is kept; a page that only lists documents brings its files and is no document of its own; lists of students are recognised under more kinds of headings, and timetables and lists of staff are no longer mistaken for them.
- Advisory reviews: one document the model cannot answer for no longer holds up the reviews of the others.
- Reading files: an article deleted with tracked changes no longer keeps its number; pages with large tables take milliseconds instead of ten seconds to analyse.
- A question about a programme's total credits is looked up whenever it names anything to look up by (a class code, a short name, a programme added later). Before, it was asked "which major?" unless the programme was one the rule knew, which stopped 46 of the 3,018 evaluation questions. An answer found without a recognised programme says whose total it is, and a look-up that finds nothing asks for the programme's full name.
- The timetable assistant answers from the timetable only when it understands the whole question. Questions with other conditions go to the ordinary assistant.
- Training office: the dates of an academic year stay fixed once a term is published; a change over several weeks checks the periods of each week; registrations and cancellations after a term is finalized reach the student's timetable and learning classes; cancelling a section closes its waiting withdrawal requests; two overlapping timetable publications cannot undo each other.
- Rooms: an exam held in several rooms keeps each of them busy, in bookings and in timetabling.
- Sign-out ends exactly the session that authenticated the request, and removes this browser's push subscription. A session token is accepted only in the form it was issued.
- Backups include every file of the configured learning folder, and the restore rehearsal checks them. API and scheduled-job alerts reach the outside channel.
- The staff queue counts and searches every ticket, not the newest 500.
- Automatic content checks read the whole document, and sending the same document again without an effective date is recognised as the same request. So is a page the crawler sends again.
- A person who is the only approver may also reject their own document, not only approve it.
- Learning: the idea, practice and study pages no longer wait for someone else's write to finish; the SQLite store no longer holds the event loop. The form describing a new version of a material shows its choices in words (it showed `vcx.1`).
- Simulated semester: no exam shares a room with a class or another exam at the same hour (six did).
- The event loop no longer waits for release snapshots, model usage records or the parsing of a large PostgreSQL learning store.
- The cloud watchdog alerts when the knowledge runtime cannot prepare the published release, or the RAG v2 warm-up has not succeeded, for two minutes. Before, it alerted only on the status code of `/health/ready`. That stays 200 while a newer release loads (up to ten minutes), so the 19 Dec 2026 incident sent no alert. `/health/ready` now also lists the runtime's state as the informational dependency `knowledge-release`; its status code is unchanged.
- The rooms page no longer renders a different time on the server and in the browser, and its default start time follows Vietnam time.
- Learning: the version comparison shows its labels in place of raw text keys.
- The audit log and the staff and admin screens show Vietnamese labels in place of internal codes.
- A menu narrowed by a small window returns to the width the person chose.
- Pages no longer jump while they load on a phone: the numbers, the sentence of the day and the privacy notice keep their place from the start.
- The switches of the reminder settings no longer fail with a server error.
- When the server fails, a page says so and offers to try again. Before, some pages asked to check the fields of a form, to sign in, or said that there were no exams.
- Previewing an announcement again updates its draft and no longer leaves another one behind. A room that needs approval is reported as asked for, not as booked.
- The audit log and the list of deleted records name the person, also one the account directory does not know.
- Keyboard: Tab goes from the search box into the page. Before, the focus was lost in the closing list.
- Phone: an open case or announcement starts below the top bar, with its back button in sight.
- The first set-up of the local knowledge database passes the password through a pipe; no file with it is left behind.
- A dialog with typed text stays open when the person taps outside it. A request sent from one device is shown as sent on another.
- The assistant answers an older cohort from the documents the school lists for it, reads exam weeks from the calendar of the asked cohort, and compares a stated time with the term of a rule in code.
- Fewer ordinary questions are stopped by the safety rules, and fewer right statements are dropped from an answer. A request to certify a person's own standing gets a fixed refusal that names the office to ask.
- Designed PDF pages are indexed in the order they are printed, and a merged table cell stays inside its group. The change takes effect after the RAG v2 index is rebuilt from the served release.
- The administration page, announcements and the training office read one list of accounts; lecturers and administrators kept in the learning file were missing from some of them.
- Exams: no exam falls on a day off, in the past, over two days or in a room out of service, and a midterm belongs to its term. Lecturer clashes are judged by account, not by name.
- Training office: moving a term names the classes whose lessons no longer fit, a term without classes is neither published nor finalized, and refusals name the box on the screen.
- Reminders: an exam that moved and a case sent back once more are reminded about again. The invented seven-day deadline of such a case is gone.
- Learning on PostgreSQL: the training office saw an empty catalogue, and the timetable sync made a second session when a meeting moved.
- A number too large for the database, or an empty value for a field that needs one, is answered as a bad request and not as a server error.
- The calendar file no longer gives a person's own entry an invented course code and lecturer.
- The timetable page never shows invented lessons when the server has none or cannot be reached.
- Policy impact: after a rollback the next release is compared with the one that ran, and conflicts between sources respect the dates each source is in force.

## [0.1.0] - 2026-12-19

First tagged release: the code the cloud server (campus247.duckdns.org) runs since 19 Dec 2026. Everything before it was unversioned work on `main`, listed here as one release.

### Added

- Repository standards: private vulnerability reporting policy, `CODEOWNERS`, Dependabot configuration, issue-form contact links, pull request template, this changelog, and a project README.
- Branch protection on `main` (pull request and six passing CI checks required; force pushes and deletion blocked).
- `CAMPUS247_REMOTE_PASSWORD_LOGIN` (default off): username + password sign-in from other machines, over HTTPS only, at most 20 sign-in requests per client address per 5 minutes. On for the cloud server, where there is no SSO yet.

### Changed

- The cloud profile turns on Web Push (`notifications.web_push`); the server needs `CAMPUS247_WEB_PUSH_SUBJECT` (an https: page or mailto: address) in its environment file, and creates its VAPID key on first start.
- CI workflows run with read-only tokens and use actions pinned to commit SHAs.
- The previous README (operating notes of the local runtime, 24-27 Oct 2026) moved to `docs/LOCAL_RUNTIME_HISTORY.md`.
- Backups include every SQLite store in the state directory. Before this, the policy rules, feature flags, gap reports and answer receipts stores were left out of every backup.
- The daily cloud backup is copied off the server with restic when `/etc/campus247/offsite.env` exists.
- The cloud VM is 4 vCPU / 12 GB (`e2-custom-4-12288`). At 8 GB only about 1 GB stayed free at rest once ClamAV was added.
- The cloud server runs in `Asia/Ho_Chi_Minh` time, so the backup, retrieval check and restore rehearsal run at night in Vietnam. The nightly retrieval check is installed and can write its results.
- The demo business calendar (`config/ops/business-calendar.json`, still `DEMO_UNAPPROVED`) has every 2027 day off: Tết 04-10/02, Giỗ Tổ 16/04, the 03/05 make-up day, 27/07, 03/09 and 24/11 were missing, so case due dates and room bookings treated them as working days.
- The knowledge release runtime (`search_knowledge`, release preview) ranks its keyword branch with BM25 instead of `ts_rank_cd`, so rare words of a question outweigh the syllables every regulation shares. On 188 questions with machine-checked sources, the right source reached the keyword top 20 in 94.7% of cases (85.1% before) and the five chunks sent to the reranker in 93.6% (91.5%). After the reranker's -1.0 floor the share of answers that keep the right source is about the same (66.0%, 65.4% before), so the gain is in recall and speed, not yet in final evidence. Whole-corpus keyword searches take about 184 ms instead of 670 ms. The main chat (RAG v2) has its own BM25 and is unchanged.
- Dependencies (18 Dec 2026): Python langchain-core 1.8.5, uvicorn 0.55.0, httpx 0.29.0 and openai 3.60.0 under a new owner approval of the dependency gate; web next 16.5.1, @playwright/test 1.66.0, lucide-react 1.92.0 and postcss 8.5.35; `ws` 8.23.0 and a single `katex` 0.19.1 for the whole app. `orjson` stays at 3.12.0 because no release fixes its open advisories yet.

### Fixed

- The knowledge release loads again after a restart when a stored document title lacks a space. The title fix above spaced titles inside the metadata model, which also rebuilds each reviewed version's hash; on the cloud 8 of 321 reviewed versions stopped binding and the assistant had no release for about 7 minutes on 19 Dec 2026. Titles are now spaced only where they are shown; stored titles and their hashes stay byte for byte, and a new version of an existing source binds the stored title.
- With Web Push on, the first start of two API workers no longer stops the API: the VAPID key is written to a private file and linked into place in one step, and the worker that loses the race reads it.
- The model server's accounting records no longer pile up on the cloud: `campus247-compact.timer` archives them daily into one verified tar.gz per day (`compact_ledgers.py --models-root`), keeping what a restart reads; a repeated run writes a new archive instead of stopping on its own earlier one.
- Three pages no longer jump while they load (audit N7): /chat no longer draws a sign-in card that the chat replaced a moment later, /knowledge/documents draws the publishing choice from the account's roles before the list comes, and an approver's /rooms draws the room finder once the approval queue above it has its height.
- Conversation history keeps out a phone number however its digits are grouped ("0912 558 048" was kept while "0912558048" was not), and no longer refuses an answer whose cited official source prints the number it gives (audit N1). What may be sent to the model is unchanged.
- A document title gets back the space PDF or web extraction dropped between a Vietnamese word and a number or an acronym ("Quyết định2114" → "Quyết định 2114", "PDFđính kèm" → "PDF đính kèm") when it is uploaded, and when the source list, the document list, a chat citation or the citation viewer shows a title stored before; codes such as A1, K66 or QĐ-ĐHXDHN stay as written, and an old citation still opens its source.
- The knowledge administration pages name review, publication, edition decision and processing states in words ("Cần duyệt · Bản nháp" instead of `NEEDS_REVIEW · DRAFT`), the processing step of a job, and the kind of an edition relation; the document filter finds a version by the words or by the code. `/knowledge/quality` tells a person without the role once instead of twice.
- Response headers on the cloud: Caddy applies its headers after the API answers, so `X-Content-Type-Options` and `Referrer-Policy` are sent once and neither `Server` header is sent. Every response from the API carries a `Permissions-Policy` (microphone for this site only, no camera, location, payment or USB), and an HTML page is sent `Cache-Control: no-store` instead of the `s-maxage=31536000` Next gives prerendered pages such as `/login`.
- A fresh server with two API workers no longer stops at start-up with `VERSION_EXISTS` while seeding the policy rules.
- The GCP and cloud deploy kit, as found on the first real deploy: the IAM API and resource ordering, the index path, `config/` in the bundle, executable scripts, the restic password file mode, and the registry index snapshot (`--extra-index`).
- A citation read within 3 s of an earlier release check now fails with `EDITION_DECISIONS_CHANGED` when an edition or relation decision was recorded in between, instead of showing the excerpt with the old proof. The kept release read is keyed by the tenant's decision counts as well as the pointer generation.

### Planned work, tracked outside this file

- The E0-E17 execution packages are described in `docs/EXECUTION_DESIGN_20261119.md` and are being merged through pull requests.

## How to release

1. Move the entries under *Unreleased* to a new `## [x.y.z] - YYYY-MM-DD` heading.
2. Tag the merge commit `vX.Y.Z` and publish a GitHub release with the same notes.
3. Update the supported-versions table in `SECURITY.md`.

[Unreleased]: https://github.com/DuongVinh2004/Campus/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/DuongVinh2004/Campus/releases/tag/v0.1.0
