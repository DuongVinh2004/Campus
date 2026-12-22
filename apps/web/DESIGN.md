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
- Spacing: 4px base; 8/12/16/24/32/40/48. Cards 18px radius, inputs/buttons 12px.
- Elevation: borders and restrained shadows. No acrylic panels, neon gradients, glowing blobs or animated status claims.

## Layout and navigation
- Desktop: 264px left navigation (it can be narrowed), 64px top toolbar. One content width for every page: 1240px, and 1480px from a 1600px window (`--campus-content-max`). The toolbar, titles and cards share both edges.
- Mobile below 960px: compact toolbar, bottom navigation for the daily pages, accessible modal navigation for the rest.
- `/` is the page after sign-in: what is on today and what waits for this account. Every role has its own figures and tasks there.
- Navigation keeps role filtering and existing environment-specific destinations. Each page sets its own browser tab title.
- No duplicated global navigation inside content. Page header gives title, purpose, and one main action.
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
- One main button at a time: brand blue, white text. Secondary: surface with border. Destructive actions keep explicit labels and confirmation, and focus starts on the safe button.
- A button says what happens ("Gửi hồ sơ"), not "OK". Avoid buttons that are disabled without saying why. A review tick that guards sending stays required.
- Forms open next to the row they belong to: visible label, helpful description, error tied to its field, preserved draft, clear preview before commit.
- Lists/tables: readable row spacing, aligned columns, selected row state; on a phone a table becomes rows or scrolls inside itself, never the page.
- Dialogs are centred on a desktop and sheets from the bottom on a phone. They trap/restore focus and close with Escape.
- Chat: quiet canvas, prominent composer, useful prompt cards, accessible history drawer, source references near answers.
- Loading: stable skeleton or concise status, no jump when the data comes. Connection errors remain honest and recoverable.
- A toast says "saved" only when something was saved. Asking, checking and previewing are silent.
- Internal codes and history are folded away; people see names, dates and states in Vietnamese.
- All buttons and navigation targets are at least 44px in their primary dimension.
- Focus: visible 2px brand outline with offset.
- Motion: 160–220ms opacity/color. Respect reduced motion; never animate essential content indefinitely.

## Validation
Check main routes at 1920, 1440, 1180, 768 and 390px; every role and a signed-out visitor; keyboard navigation; menu dismissal and focus restoration; light/dark themes; long Vietnamese text; errors and empty states. Browser screenshots support visual review, not an assertion of usability or complete accessibility compliance.
