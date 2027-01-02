# Campus 24/7 interface
## Purpose
A calm, capable university workspace. Help students see what today asks of them, find a service, prepare a request, understand its status, and get grounded assistance. Staff workspaces put the queue first, then review and accountable decisions.
The look builds on the interface people already know (blue, a left menu, rounded white cards). Existing business behavior and security boundaries remain authoritative.

## Visual identity
Values live in `src/styles/tokens.css`; components use the tokens, never a colour of their own.
- Canvas: cool light #F4F6FB. Surfaces: #FFFFFF. Ink: #0E1A33.
- Brand: blue #2250D3, hover #1B43B4. Brand tint: #E9EFFD.
- Orange #E8590C is kept for exams and things that need attention. It is never decoration.
- Secondary text: #44506A and #5A6680. Borders: #E4E9F2.
- Success, warning and error always include text or an icon; color alone carries no meaning.
- Dark: the same tokens with dark values, for every screen.
- Typography: Be Vietnam Pro, self-hosted, weights 400 to 700. Running text is at least 15px, nothing is smaller than 13px, inputs on a phone are 16px.
- No uppercase labels above headings. Headings wrap naturally (`text-wrap: pretty`), Vietnamese compound words are not split to balance a line.
- Nine text sizes and no others, written in rem so that they follow the letter size set in the browser: 13 label, 14 secondary, 15 running text, 16 row titles and leads, 18 and 20 panel headings, 24 figures and the heading of an empty page, 30 page title, 36 greeting (`--font-size-xs` to `--font-size-display`). On a phone the last four are 18, 20, 24 and 28.
- Spacing: 4px base; 4/8/12/16/20/24/32/40/48. Three values hold every page together: `--gutter` (edge of the page: 32, 24 on a tablet, 16 on a phone), `--card-pad` (inside a card: 24, 16 on a phone), `--card-gap` (between cards: 20, 16 on a phone). What is not text (a row that lights up, a quiet button) may stand out of the text edge by its own padding; the text itself always starts on the edge.
- Corners: 6 marks, 8 small controls, 12 buttons and fields, 18 cards, 24 the first field and dialogs, or fully round (`--radius-*`).
- Icons: 14, 16, 18, 20, 24 or 28px, one line weight (1.7px) at every size. Empty-state pictures are the exception.
- Elevation: borders and restrained shadows. No acrylic panels, neon gradients, glowing blobs or animated status claims.

## Layout and navigation
- Desktop: 264px left navigation (it can be narrowed), 64px top toolbar. One content width for every page: 1240px, and 1480px from a 1600px window (`--campus-content-max`). The toolbar, titles and cards share both edges.
- Mobile below 960px: compact toolbar, bottom navigation for the daily pages, accessible modal navigation for the rest.
- `/` is the page after sign-in: what is on today and what waits for this account. Every role has its own figures and tasks there.
- Navigation keeps role filtering and existing environment-specific destinations. Each page sets its own browser tab title.
- No duplicated global navigation inside content. Page header gives title, purpose, and one main action.
- The first screen after sign-in opens on one deep blue field (`--gradient-deep`) that holds the greeting, the question box and one white card with what comes next. The sign-in page has the same field. Nothing else in the product uses it.
- Every page fills the content width. Help and privacy put their parts side by side where there is room; running text stays under 96 characters a line.
- One place for "this data is simulated": the foot of the page. A page with no other sentence says it under its title.
- A page that needs an account shows one sign-in card to visitors, not a list of failed parts. A page for another role shows one card that says who it is for.
- Empty states explain what is missing and offer a relevant next step. Never manufacture academic records; simulated data is labelled as simulated.

## Wide screens
All of it lives in `src/styles/desktop.css`, in `min-width` queries, so the phone layout cannot change by accident.
- Room is used for the next step, not for empty sides: a list stays beside what it opens (cases, announcements, sessions), filters and settings stand beside results, a month stands beside the week.
- The officers' desk is one screen: the list and the case scroll on their own, the page does not.
- Opening something is always the person's own click. An announcement counts as read once opened, so the pane beside the list starts empty.
- The search box (Ctrl K) is the command panel: what this role starts most, every page, the person's own cases, and the question to the assistant. The bell opens the newest notifications in place; on a phone it is a link.
- Single keys help where work repeats: J, K and R in cases, arrows and T in the timetable, `?` for the list. They never act while someone types, with a modifier or behind a dialog, and one switch turns them off (WCAG 2.1.4). Everything they do has a visible control.
- What is on screen while the account or the feature flags load holds the place of what comes, so nothing jumps.

## Components
Shared classes: `.campus-panel`, `.campus-segments`, `.campus-figures`, `.campus-facts`, `.campus-field`, `.campus-note`, `.campus-alert[data-tone]`, `.campus-empty-state[data-tone]`, `.campus-pill[data-tone]`, `.campus-sheet`, `.campus-skeleton`, `.fluent-btn-primary`, `.fluent-btn-secondary`, `.btn-danger`. `src/components/shared/fields.tsx`, `DateInput.tsx`, `DetailList.tsx` and `AccessibleDialog.tsx` wrap the common parts.
- Three kinds of switching, each with one look everywhere: the parts of a page are underlined tabs (`.tr-tabs`); two to four views of one list are a segmented control (`.campus-segments`); filters and quick picks are bordered chips (`.campus-quick`, `.campus-filter-chips`), the chosen one tinted with a blue border.
- Underlined tabs that change the page in place are real tabs (`role=tab`, `tabKeys`, a panel they name); those that change the address are links. A filter is a pressed button, never a tab.
- The heading of a panel, of an opened record and of a dialog is 20px, as heavy as the base rule says.
- What changes without a move of the focus is said aloud: `ResultCount` after a search or a filter, `aria-busy` while an answer is written. When a press takes its own button away, `keepFocus` puts the focus on the part around it.
- Key figures of one panel stand in one strip divided by hairlines, not in separate grey boxes (`.campus-panel .campus-figures`).
- In a long list only what is late or waits for this person may be a coloured label. The rest is plain text with an icon (`.campus-pill[data-plain]`, `CaseStatus plain`).
- A title that opens its row is black like other titles, and the whole text of the row can be pressed. Blue text is for links inside sentences and for quiet actions.
- One main button at a time: brand blue, white text. Secondary: surface with border. Destructive actions keep explicit labels and confirmation, and focus starts on the safe button.
- A button says what happens ("Gửi hồ sơ"), not "OK". Avoid buttons that are disabled without saying why. A review tick that guards sending stays required.
- Forms open next to the row they belong to: visible label, helpful description, error tied to its field, preserved draft, clear preview before commit.
- Lists/tables: readable row spacing, aligned columns, selected row state; on a phone a table becomes rows or scrolls inside itself, never the page.
- Dialogs are centred on a desktop and sheets from the bottom on a phone. They trap/restore focus and close with Escape.
- Chat: quiet canvas, prominent composer, useful prompt cards, accessible history drawer, source references near answers.
- How many there are stands beside a title as one grey pill (`.campus-count`); in a card that folds inside another, as "(n)" at the end of its line.
- Two columns end near each other. What makes them uneven is moved, not left as a hole: the cards keep the order of a phone in the page and a wide screen places them by grid (`.today-grid`, `.acc-columns`).
- Two things fold, each with one look: a card whose own line is its title (20px, grey arrow at the right edge: `.drafts`, `.rooms-group`, `.campus-folds` alone in its card) and a part inside a card (`.campus-more`, blue 15px).
- Loading: the outline of the rows that are coming (`.campus-skeleton` in a list, `.card-skeleton` for a card), white with grey bones, never a grey slab; one sentence with `role=status` beside it; no jump when the data comes.
- A list that is empty has a title that says what is missing and, where there is one, the next step (`Empty title action`).
- Failure: the panel says what failed and offers "Thử lại". A list that could not be read is never called empty. `useErrorWords` chooses the sentence: a visitor is asked to sign in, only a session that really ended is called ended, and a locked account is told once for the whole page. A page of another role says whose it is (`LoadError`, `Forbidden`), without "Thử lại".
- One outcome is told once: on the page, or as a toast, not both.
- A toast says "saved" only when something was saved. Asking, checking and previewing are silent.
- Internal codes and history are folded away; people see names, dates and states in Vietnamese.
- All buttons and navigation targets are at least 44px in their primary dimension.
- Focus: visible 2px brand outline with offset.
- Motion: 160–220ms opacity/color/transform. A panel comes from where it stands (a drawer from its side, a sheet from the bottom of a phone). The tick after something was really sent draws itself once, the assistant's figure blinks a few times and rests. Pages do not fade in: they are simply there. Respect reduced motion; never animate essential content indefinitely.

## Pictures, icons and the assistant's figure
All of it is drawn in the code (`src/components/brand/`, `src/styles/brand.css`); there are no image files to load and it follows the dark theme.
- The assistant has one face: a small robot with a blue site helmet (`Mascot`, `MascotHead`), in five poses: hello, searching, nothing found, error, sleeping. It appears where the assistant speaks, on the sign-in page, on whole-page problems (404, offline, no access) and next to a refusal. Not in forms, lists, marks, exams or money.
- A picture never carries trust or a state by itself: the words, the source and the status label say it. The figure does not look more certain than the answer.
- Every page title has the mark of its area (`PageMark`): the icon of its menu entry on a white tile. The menu itself stays in one colour, where colour means "you are here".
- Topic and area colours (`data-topic`: money, rules, time, life, papers) only help to find something again. Orange stays with exams and deadlines.
- A course shows its initials (`CourseMark`, the colour comes from its name), a person shows theirs in one quiet colour (`PersonMark`). There are no photos of people.
- The main figures of a page have a small icon in the corner; on a phone it goes, the number stays.
- An empty part of a page has a small drawing and one sentence, an empty page the large one and the next step.
- No emoji and no stickers in answers about rules, fees, marks or procedures.
- The answer keeps its words: `answer-shapes.ts` only gives a short answer, dates, amounts, phone numbers and steps a clearer form. An answer that does not fit a form stays as it was written.
- The original page of a cited document is shown only when asked for (`SourcePages`), with "Trang N của tệp": the number printed on the page can be another one.

## Words
One thing has one name on every page. New text follows these; `src/lib/i18n/{vi,en}.ts` hold the shared sentences and `src/lib/role-labels.ts` the names of the roles.

| Say | For | Not |
| --- | --- | --- |
| Hủy | ending something that exists (a booking, a registration) | leaving a form or a question |
| Đóng | leaving a form | Hủy |
| Quay lại, Giữ lại | leaving a confirmation | Hủy |
| Bỏ sửa | dropping the edits of a row | Hủy |
| Thử lại / Tải lại | after an error / to refresh | Làm mới |
| Bản nháp | what is saved and not sent | Nháp |
| Nhận xử lý, Nhận thay | taking a case, taking it over | |
| Chờ tiếp nhận | a case nobody has taken | |
| Phòng Đào tạo, Ban Giám hiệu | the training office, the board | QLĐT, BGH |
| Học phần, đăng ký học phần | a course, registering for it | môn học |
| Học kỳ 1, Học kỳ 2, Học kỳ phụ, with the year 2026–2027 (en dash) | terms | HK1, 2026-2027 |
| Bảng điểm | the marks of a class | Sổ điểm |
| Kết quả học tập | the published results of a student | Bảng điểm |
| Vắng (không phép), Có phép, Muộn | attendance | Nghỉ, Đi trễ |
| Phiếu ra lớp, phiếu ý tưởng | exit ticket, idea card | |
| Thông báo trên máy | push notifications | |

- The button that opens a confirmation is named by the action, and so is the button that confirms it. The confirmation lists what will change, once.
- Errors: "Chưa … được. Hãy thử lại.", or the server's own sentence. No codes, no English, no blame. A refusal names the rule in words.
- Examples in a field start with "Ví dụ:"; a field that may stay empty says "(không bắt buộc)". Quotes are curly.
- In a student's own mouth the person is "tôi" ("Tôi đang vướng ở trang này"); the page calls them "bạn".
- Names of people, courses and offices instead of codes and ids, in lists, notifications and the audit log. A code that is needed stands in `Code` and is never broken over two lines.
- Hours are written "07:00 – 09:00" (`clockRange`), dates "Thứ Hai 04/01" or "04/01/2027". A field of date or time has our own icon in the accent of the theme.
- A session that is off stays in its place in the timetable, struck through, and says where it is made up; the one that stands for it names the planned day. The reason is for the lecturer and the office.
- English: case, Academic assistant, Training Office, One-stop office, university.
- The student pages, the assistant, sign-in, privacy and the shared parts exist in Vietnamese and English. The staff, training, knowledge and administration pages, the lecturer's tools, course registration and the eligibility check are in Vietnamese only: their rules and their data come from the server in Vietnamese.

## Validation
Check main routes at 1920, 1440, 1180, 768, 390 and 320px, with the letter spacing of WCAG 1.4.12; every role and a signed-out visitor; keyboard navigation; menu dismissal and focus restoration; light/dark themes; long Vietnamese text; errors and empty states. Browser screenshots support visual review, not an assertion of usability or complete accessibility compliance.
