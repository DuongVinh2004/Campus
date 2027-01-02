"use client";

import { focusLost } from "@/components/shared/focus";
import { PageMark } from "@/components/brand/page-mark";
import { useLanguage } from "../../lib/i18n";
import "@/lib/i18n/learning";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { IconButton } from "../../components/shared/IconButton";
import dynamic from "next/dynamic";
import Link from "next/link";
import { ArrowDown, ArrowLeft, ArrowUp, BookOpen, ChevronDown, FileText, Link2, RefreshCw, Sparkles } from "lucide-react";
import { AppShell, type Role } from "../../components/AppShell";
import { AccessibleDialog } from "../../components/shared/AccessibleDialog";
import { DateInput } from "../../components/shared/DateInput";
import { LearningGateway, LearningApiError, type LearningCapabilities, type LearningExitTicket, type LearningMaterial, type LearningOcrAnchor, type LearningOffering, type LearningPreview, type LearningReaderMetadata, type LearningSession, type LearningVersionChangeSet } from "../../lib/data/api/learning-gateway";
import type { ReaderState, ReaderSelection, ReaderAnnotation } from "./reader/LearningPdfReader";
import { hasLectureContent } from "./lecture-file";

import { ReadingInstructions, type ReadingInstruction } from "./ReadingInstructions";
import type { PresentationPosition } from "./LearningPresentation";
import { LearningNotifications,type LearningUpdate } from "./LearningNotifications";

import { SessionPageFeedback, StudentPageFeedback } from "./PageFeedback";
import { PageExplanations, explanationLabels } from "./PageExplanations";
import { IdeaCards, IdeaShareSummary } from "./IdeaCards";
import type { LearningIdeaSource as IdeaSource } from "../../lib/data/api/learning-gateway";
import { ChangeDetails, VersionChangeBanner, VersionChangeEditor, olderPublishedVersions } from "./VersionChanges";
import { useOpened } from "@/lib/use-opened";
import { useFeatureSwitch } from "@/lib/features";
import { leaveBy } from "@/components/shared/unsaved";
import { wordOn } from "@/lib/mutation-feedback";
import { dayMonth, shortWeekday } from "@/lib/vn-date";

import { ExitTicketPreviewDetails, SessionExitTickets } from "./ExitTickets";
import { SessionPracticeSets } from "./PracticeSets";
import { CAMPUS_TIMEZONE, classDateTime, classDateTimeText, classDateTimeToUtc, classTimeZone, zoneName, zoneNote } from "./learning-time";
import styles from "./learning.module.css";
import { LearningSessionNotice, PreservedActivity, useLearningSession } from "./learning-session";
import { LearningMetadataForm } from "./LearningMetadataForm";
import {LearningUploadForm,type UploadDraft} from './LearningUploadForm';
import type {LearningVersion} from '../../lib/data/api/learning-gateway';

// Opening a document brings the PDF viewer and what stands around it, and the tutor brings Markdown and formulas: the list of classes needs none of it.
const LearningPdfReader = dynamic(() => import("./reader/LearningPdfReader").then(module => module.LearningPdfReader));
const LectureTutor = dynamic(() => import("./LectureTutor").then(module => module.LectureTutor));
const LectureTutorSettings = dynamic(() => import("./LectureTutorSettings").then(module => module.LectureTutorSettings));
const StudySettingsPreview = dynamic(() => import("./LectureTutorSettings").then(module => module.StudySettingsPreview));
const LearningDiscussion = dynamic(() => import("./LearningDiscussion").then(module => module.LearningDiscussion));
const LearningPresentation = dynamic(() => import("./LearningPresentation").then(module => module.LearningPresentation));
const LearningExplanation = dynamic(() => import("./LearningExplanation").then(module => module.LearningExplanation));
const AccessibleText = dynamic(() => import("./AccessibleText").then(module => module.AccessibleText));
const OcrReleasePreview = dynamic(() => import("./AccessibleText").then(module => module.OcrReleasePreview));
const ExitTicketDetail = dynamic(() => import("./ExitTicketDetail").then(module => module.ExitTicketDetail));

type Catalog = { id: string; name?: string; code?: string; title?: string; display_name?: string; subject_id?: string; user_id?: string; role?: string; status?: string; revision?: number };
type Bookmark = { id: string; page_no: number; label: string; revision: number };
type ReaderSync = {
  actorId: string;
  revision: number;
  pending?: ReaderState;
  saving?: Promise<boolean>;
  timer?: ReturnType<typeof setTimeout>;
  conflict?: boolean;
};
type ReaderLink = Pick<LearningUpdate,"version_id"|"offering_id"|"session_id"|"page_no"> & {anchor_id?:string};
type PendingReaderLink = ReaderLink & {sourceSessionId?: string; citation?: ReaderSelection};
type SessionRows<T> = { actorId: string; sessionId: string; rows: T[] };
type PreviewAction = {
  preview: LearningPreview; versionId: string; action: "publish" | "retract" | "cancel-publication";
  scheduledAt?: string; replacementId?: string;
  context:{offeringTitle?:string;sessionTitle?:string;materialTitle?:string;versionNo?:number;timeZone:string};
};
type ManagementAction = { action:string;title: string; path: string; payload: Record<string, unknown>; method: string; preview: LearningPreview; actorId?: string; context: {offering?:string;session?:string}; resolve: (value: unknown) => void; reject: (reason: Error) => void };
const formValue = (form: HTMLFormElement, key: string) => String(new FormData(form).get(key) ?? "").trim();
const errorText = (error: unknown) => error instanceof Error ? error.message : "Chưa thực hiện được. Hãy thử lại.";
const label = (value: Catalog) => value.name || value.title || value.display_name || value.code || value.id;
const fieldLabels: Record<string,string> = {closes_at:"Giờ chốt",scheduled_at:"Giờ công bố",name:"Tên",code:"Mã học phần",start_date:"Ngày bắt đầu",end_date:"Ngày kết thúc",timezone:"Múi giờ",section_code:"Mã lớp",title:"Tiêu đề",term_id:"Học kỳ",course_id:"Học phần",actor_subject_id:"Tài khoản",role:"Vai trò",status:"Trạng thái",visibility:"Hiển thị",description:"Mô tả",starts_at:"Thời gian",session_ids:"Thứ tự buổi học",material_ids:"Bài giảng trong buổi"};
// Codes the API keeps in a preview's payload, in the words people use (the preview must never show STUDENT or INACTIVE).
const valueLabels: Record<string,string> = {STUDENT:"Sinh viên",INSTRUCTOR:"Giảng viên",TEACHING_ASSISTANT:"Trợ giảng",ACTIVE:"Đang tham gia",INACTIVE:"Ngưng phân công",
  ARCHIVED:"Đã lưu trữ",VISIBLE:"Hiển thị",HIDDEN:"Ẩn",PUBLIC:"Công khai",PRIVATE:"Riêng tư",CLASS:"Cả lớp",true:"Có",false:"Không"};
const stateLabel=(value:string)=>({CONVERTING:"Đang kiểm tra và chuyển PowerPoint",QUEUED:"Chờ kiểm tra",VALIDATING:"Đang kiểm tra",SCANNING:"Đang quét tệp",EXTRACTING:"Đang chuẩn bị trang",READY:"Sẵn sàng",FAILED:"Xử lý thất bại",REJECTED:"Tệp không được chấp nhận",DRAFT:"Bản nháp",SCHEDULED:"Đã hẹn công bố",PUBLISHED:"Đã công bố",RETRACTED:"Đã thu hồi",QUARANTINED:"Đã cách ly"} as Record<string,string>)[value]||"Đang cập nhật";
/** "Tuần 2: Học trên lớp" reads as a small week label and the topic; any other title keeps its place in the class. */
export function sessionLabel(item: Pick<LearningSession, "sequence_no" | "title">) {
  const week = /^(Tuần\s+\d+)\s*[:.–-]\s*(\S.*)$/u.exec(item.title.trim());
  return week ? { when: week[1], what: week[2] } : { when: `Buổi ${item.sequence_no}`, what: item.title };
}
/** Sessions that share one title ("Học trên lớp", week after week) are told apart by what is taught: the name of the first document. */
export function sessionNames(items: LearningSession[]) {
  const titles = items.map(item => sessionLabel(item).what);
  return new Map(items.map((item, index) => [item.id,
    item.first_material && titles.indexOf(titles[index]) !== titles.lastIndexOf(titles[index]) ? item.first_material : titles[index]]));
}
const RUN_MIN = 3;
/** The sessions in order, where three or more in a row without documents stand as one line until it is opened (`open`: every session of such a
 *  line, so what is left of it beside the one in use stays open too). Never the one in use,
 *  and never for somebody who adds documents (`open` null): they look for exactly those. */
export function sessionRows(items: LearningSession[], current: string, open: ReadonlySet<string> | null): ({ item: LearningSession } | { run: LearningSession[] })[] {
  const rows: ({ item: LearningSession } | { run: LearningSession[] })[] = [];
  for (let i = 0; i < items.length;) {
    let end = i;
    while (open && end < items.length && items[end].material_count === 0 && items[end].id !== current) end++;
    if (end - i >= RUN_MIN && !open?.has(items[i].id)) { rows.push({ run: items.slice(i, end) }); i = end; continue; }
    const stop = Math.max(end, i + 1);
    for (; i < stop; i++) rows.push({ item: items[i] });
  }
  return rows;
}
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
function readLink(search:string):ReaderLink|null {
  const params=new URLSearchParams(search),version=params.get("version_id"),page=params.get("page_no"),anchor=params.get("anchor_id");
  if(!version||!uuid.test(version)||(page!==null&&(!/^[1-9][0-9]{0,2}$/.test(page)||Number(page)>500))||(anchor!==null&&(!page||!uuid.test(anchor))))return null;
  const session = params.get("session_id");
  return {version_id:version,page_no:page?Number(page):undefined,anchor_id:anchor||undefined,session_id:session && uuid.test(session) ? session : undefined};
}
/** Where a reminder points: a session of a class, and the exit ticket in it when one is named. */
function readSessionLink(search: string) {
  const params = new URLSearchParams(search), id = (key: string) => { const value = params.get(key); return value && uuid.test(value) ? value : undefined; };
  const offeringId = id("offering_id"), sessionId = id("session_id");
  return offeringId && sessionId ? { offeringId, sessionId, ticketId: id("exit_ticket_id") } : null;
}
/** A class named in the address, without a session: "Lớp của tôi" points here. */
function readOfferingLink(search: string) {
  const value = new URLSearchParams(search).get("offering_id");
  return value && uuid.test(value) ? value : null;
}
/** The session a class is at: the last one that has begun, else the first. Where some sessions have documents, only those count. */
export function currentSession(rows: LearningSession[], now = Date.now()): LearningSession | undefined {
  const pool = rows.some(row => row.material_count) ? rows.filter(row => row.material_count) : rows;
  return pool.filter(row => row.starts_at && Date.parse(row.starts_at) <= now).at(-1) ?? pool[0];
}
function linkPath(destination:ReaderLink) {
  const query=new URLSearchParams({version_id:destination.version_id});
  if(destination.page_no)query.set("page_no",String(destination.page_no));
  if(destination.anchor_id)query.set("anchor_id",destination.anchor_id);
  if(destination.session_id)query.set("session_id",destination.session_id);
  return `/learning?${query.toString()}`;
}

export function LearningWorkspace() {
  const { language, t } = useLanguage();
  const [capabilities, setCapabilities] = useState<LearningCapabilities | null>(null);
  const [initializationAttempt, setInitializationAttempt] = useState(0);
  const [signedOut, setSignedOut] = useState(false); // only when the server says so: a failure is not a sign-out
  const pptxEnabled = capabilities?.pptx_available === true;
  const uploadAccept = pptxEnabled ? 'application/pdf,.pdf,application/vnd.openxmlformats-officedocument.presentationml.presentation,.pptx' : 'application/pdf,.pdf';
  const [role, setRole] = useState<Role>("guest");
  const [actorId,setActorId]=useState("");
  const [actorRoles,setActorRoles]=useState<string[]>([]);
  const gateway = useMemo(() => new LearningGateway(undefined, actorId || undefined), [actorId]);
  const session = useLearningSession(actorId, actorRoles);
  const [admin, setAdmin] = useState(false);
  const [offerings, setOfferings] = useState<LearningOffering[]>([]);
  const [offeringId, setOfferingId] = useState("");
  const [sessions, setSessions] = useState<LearningSession[]>([]);
  /** The class whose sessions have been read: until then "no sessions yet" would be a guess. */
  const [sessionsRead, setSessionsRead] = useState("");
  const [sessionId, setSessionId] = useState("");
  const [materials, setMaterials] = useState<LearningMaterial[]>([]);
  const [linkCandidates,setLinkCandidates]=useState<LearningMaterial[]>([]);
  const [reader, setReader] = useState<LearningReaderMetadata | null>(null);
  const [readerSessionId, setReaderSessionId] = useState<string>();
  const [ideaDraftRequest, setIdeaDraftRequest] = useState<{ sequence: number; selection: ReaderSelection }>();
  const [ideaCitation, setIdeaCitation] = useState<ReaderSelection>();
  const [readerState, setReaderState] = useState<ReaderState | undefined>();
  const [bookmarks, setBookmarks] = useState<Bookmark[]>([]);
  const [syncIssues, setSyncIssues] = useState<Record<string, "conflict" | "retry">>({});
  const [readerGeneration, setReaderGeneration] = useState(0);
  const [ocrNavigation, setOcrNavigation] = useState<{ generation: number; sequence: number; page: number; quote?: string }>();
  const [studyRequest, setStudyRequest] = useState<{ sequence: number; selection: ReaderSelection }>();
  const [studyDraft, setStudyDraft] = useState<{ versionId: string; sequence: number; text: string }>();
  const readerEpoch = useRef(0);
  const revalidateInterrupted = useRef(false);
  const [selection,setSelection]=useState<ReaderSelection|null>(null);
  const [annotations,setAnnotations]=useState<ReaderAnnotation[]>([]);
  const [presentation,setPresentation]=useState<PresentationPosition|null>(null);
  const [readerPage,setReaderPage]=useState(1);
  const [anchorId,setAnchorId]=useState<string|undefined>();
  const [loginTarget,setLoginTarget]=useState("/learning");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pendingUpload, setPendingUpload] = useState<{ id: string; versionNo: number; sessionId: string } | null>(null);
  const [preview, setPreview] = useState<PreviewAction | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [management, setManagement] = useState<ManagementAction | null>(null);
  const [managementConfirmed, setManagementConfirmed] = useState(false);
  const [managementSubmitting, setManagementSubmitting] = useState(false);
  const [catalogs, setCatalogs] = useState<{ terms: Catalog[]; courses: Catalog[]; actors: Catalog[]; members: Catalog[] }>({ terms: [], courses: [], actors: [], members: [] });
  const [catalogScope,setCatalogScope]=useState<string>();
  const catalogRequest=useRef<AbortController|null>(null);
  const [revisionTick, setRevisionTick] = useState(0);
  const [exitRevision, setExitRevision] = useState(0);
  const [instructionRows, setInstructionRows] = useState<SessionRows<ReadingInstruction>>();
  const [exitRows, setExitRows] = useState<SessionRows<LearningExitTicket>>();
  const [exitSelection, setExitSelection] = useState<{ actorId: string; sessionId: string; id: string }>();
  const readerSync = useRef(new Map<string, ReaderSync>());
  const pendingNavigation=useRef<PendingReaderLink|null>(null);
  const pendingExitSession = useRef<{ offeringId: string; sessionId: string } | null>(null);
  const exitFocusOrigin = useRef<HTMLElement | null>(null);
  const currentWorkspace=useRef({actorId,offeringId,sessionId});
  currentWorkspace.current={actorId,offeringId,sessionId};
  const managementLifetime=useRef(true);
  const managementRequests=useRef(new Set<AbortController>());
  const currentManagement=useRef(management);
  const confirmingManagement=useRef(false);
  const publicationGeneration=useRef(0),publicationPending=useRef(false);
  const currentPublication=useRef(preview);currentPublication.current=preview;
  currentManagement.current=management;
  useEffect(()=>{
    managementLifetime.current=true;
    return()=>{
      managementLifetime.current=false;
      publicationGeneration.current++;publicationPending.current=false;
      for(const controller of managementRequests.current)controller.abort();
      catalogRequest.current?.abort();
      if(!confirmingManagement.current)currentManagement.current?.reject(new Error(t("lwx.1")));
    };
  },[]);
  const readerId = reader?.version_id || reader?.id;
  // Opening a document brings the reader into view, like opening a file in an app.
  useEffect(() => { if (readerId) document.getElementById("learning-reader")?.scrollIntoView?.({ block: "start", behavior: "smooth" }); }, [readerId]);
  const syncIssue = readerId ? syncIssues[readerId] : undefined;
  const offering = offerings.find(item => item.id === offeringId);
  const activeMembers=catalogScope===JSON.stringify([actorId,offeringId])?catalogs.members:[];
  const timeZone = classTimeZone(offering?.timezone);
  // The list of a term is long: it opens at the session in use, by scrolling the list alone and never the page. That session stands in the
  // middle of what the screen shows of the list, and the first line under the title is a whole session.
  const sessionList = useRef<HTMLElement>(null);
  const [openRuns, setOpenRuns] = useState<ReadonlySet<string>>(new Set()); // weeks without documents that were unfolded
  useEffect(() => {
    const row = sessionList.current?.querySelector<HTMLElement>("[aria-pressed=true]"), nav = sessionList.current;
    if (!row || !nav) return;
    const side = nav.closest("aside");
    const at = row.getBoundingClientRect();
    if (side && side.scrollHeight > side.clientHeight) {
      const box = side.getBoundingClientRect(), from = box.top + (side.querySelector("h2")?.offsetHeight ?? 0), to = Math.min(box.bottom, window.innerHeight);
      const most = side.scrollHeight - side.clientHeight - side.scrollTop, by = Math.min(at.top + at.height / 2 - (from + to) / 2, most);
      const starts = [...nav.children].map(item => item.getBoundingClientRect().top - from).filter(start => start <= most && at.bottom - start <= to);
      side.scrollTop += starts.find(start => start >= by) ?? starts.at(-1) ?? by;
    }
    if (nav.scrollWidth > nav.clientWidth) { const box = nav.getBoundingClientRect(); nav.scrollLeft += at.left + at.width / 2 - (box.left + box.width / 2); }
  }, [sessions, sessionId]);
  const activeSession = sessions.find(item => item.id === sessionId), called = sessionNames(sessions);
  const manageable = !!offering?.capabilities.manage && offering.status === "ACTIVE";
  // A class can have a part that an administrator has switched off for everyone: then the card is not drawn at all,
  // instead of a card that only says it cannot load. Before the switches are known every part stays.
  const has = useFeatureSwitch();
  const exitEnabled = !!offering?.capabilities.exit_tickets && has("learning.exit_tickets");
  const exitStaff = offering?.member_role === "INSTRUCTOR" || !!offering?.capabilities.manage;
  const instructions = instructionRows?.actorId === actorId && instructionRows.sessionId === sessionId ? instructionRows.rows : [];
  const exitTickets = exitRows?.actorId === actorId && exitRows.sessionId === sessionId ? exitRows.rows : [];
  const exitTicketId = exitEnabled && exitSelection?.actorId === actorId && exitSelection.sessionId === sessionId ? exitSelection.id : undefined;
  const exitReaderSource = readerId && readerSessionId === sessionId ? { versionId: readerId, page: readerPage } : undefined;
  // A document or an exit ticket gets the page to itself: a step back returns to the sessions, and a reload opens it again.
  const readerAddress = useOpened("version_id", (id, address) => {
    if (!id) { if (readerId) void run(closeReader); }
    else if (id !== readerId) { const link = readLink(`?${address}`); if (link) void run(() => openVersion(link.version_id, link.page_no ?? undefined, link.anchor_id ?? undefined, link.session_id ?? undefined)); }
  }, { along: exitTicketId ? ["page_no", "anchor_id", "question_id"] : ["page_no", "anchor_id", "session_id", "question_id"] });
  const exitAddress = useOpened("exit_ticket_id", (id, address) => {
    if (!id) { if (exitTicketId) setExitSelection(undefined); }
    else if (id !== exitTicketId && address.get("session_id") === sessionId) setExitSelection({ actorId, sessionId, id });
  }, { along: readerId ? [] : ["offering_id", "session_id"] });
  const labelDraft = useRef(""); // the name of a bookmark being typed: the reader is built anew for another page of the same document
  const hadReader = useRef(false), hadExit = useRef(false);
  useEffect(() => {
    if (readerId) readerAddress(readerId, { more: { session_id: readerSessionId } }); else if (hadReader.current) readerAddress(null);
    hadReader.current = !!readerId;
  }, [readerId, readerSessionId, readerAddress]);
  useEffect(() => {
    if (exitTicketId) exitAddress(exitTicketId, { more: { offering_id: offeringId, session_id: sessionId } }); else if (hadExit.current) exitAddress(null);
    hadExit.current = !!exitTicketId;
  }, [exitTicketId, offeringId, sessionId, exitAddress]);
  const acceptInstructionRows = useCallback((actorId: string, sessionId: string, rows: ReadingInstruction[]) => {
    setInstructionRows({ actorId, sessionId, rows });
  }, []);
  const acceptExitRows = useCallback((actorId: string, sessionId: string, rows: LearningExitTicket[]) => {
    setExitRows({ actorId, sessionId, rows });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const destination=readLink(window.location.search);
        if(destination)setLoginTarget(linkPath(destination));
        const ideaShare = new URLSearchParams(window.location.search).get("idea_share");
        if (!destination && ideaShare && uuid.test(ideaShare)) setLoginTarget(`/learning?idea_share=${ideaShare}`);
        const sessionLink = destination ? null : readSessionLink(window.location.search);
        const offeringLink = destination || sessionLink ? null : readOfferingLink(window.location.search);
        if (sessionLink || offeringLink) setLoginTarget(`/learning${window.location.search}`);
        const response = await fetch("/v1/users/me", { credentials: "include", cache: "no-store", signal: controller.signal });
        setSignedOut(response.status === 401);
        if (!response.ok) throw new Error(response.status === 401 ? t("lwx.2") : t("lwx.3"));
        const actor = await response.json(); const systemAdmin = actor.roles?.includes("SYSTEM_ADMIN") === true;
        const gateway = new LearningGateway(undefined, actor.user_id || actor.subject_id || undefined);
        const caps = await gateway.capabilities(controller.signal);
        if (controller.signal.aborted) return;
        // UAM learning.catalog (the server's "admin" capability): system administrators and the training office.
        const isAdmin = systemAdmin || caps.admin === true;
        setAdmin(isAdmin); setCapabilities(caps);setActorId(actor.user_id||actor.subject_id||"");
        setActorRoles(actor.roles ?? []);
        setRole(systemAdmin ? "admin" : actor.roles?.includes("TRAINING_OFFICER") ? "training" : actor.roles?.includes("LECTURER") ? "lecturer" as Role : "student");
        if (caps.enabled === false || caps.available === false) return;
        const rows = await gateway.offerings(isAdmin, controller.signal);
        let first=rows[0]?.id||"";
        if(destination) {
          try {
            const metadata=await gateway.reader(destination.version_id,controller.signal);
            if(!rows.some(item=>item.id===metadata.offering_id&&item.capabilities.read))throw new Error(t("lwx.4"));
            if(destination.page_no&&destination.page_no>metadata.page_count)throw new Error(t("lwx.5"));
            const contexts = caps.session_contexts === true ? await gateway.sessionContexts(destination.version_id, controller.signal) : [];
            const sourceSessionId = contexts.find(context => context.id === destination.session_id)?.id
              ?? (contexts.length === 1 ? contexts[0].id : undefined);
            if(!controller.signal.aborted)pendingNavigation.current={
              ...destination, offering_id:metadata.offering_id, session_id:sourceSessionId, sourceSessionId,
            };
            first=metadata.offering_id;
          } catch(caught) {
            if(!controller.signal.aborted)setError(caught instanceof LearningApiError&&caught.status===404?t("lwx.6"):errorText(caught));
          }
        } else if(new URLSearchParams(window.location.search).has("version_id")) {
          setError(t("lwx.7"));
        } else if (sessionLink) {
          if (rows.some(item => item.id === sessionLink.offeringId && item.capabilities.read)) {
            first = sessionLink.offeringId;
            pendingExitSession.current = { offeringId: first, sessionId: sessionLink.sessionId };
            if (sessionLink.ticketId) setExitSelection({ actorId: actor.user_id || actor.subject_id || "", sessionId: sessionLink.sessionId, id: sessionLink.ticketId });
          } else setError(t("lwx.noSession"));
        } else if (offeringLink) {
          if (rows.some(item => item.id === offeringLink)) first = offeringLink;
          else setError(t("lwx.noClass"));
        }
        if (!controller.signal.aborted) { setOfferings(rows); setOfferingId(first); }
      } catch (caught) {
        if (controller.signal.aborted) return;
        if (caught instanceof LearningApiError && caught.status === 401) setSignedOut(true);
        setError(errorText(caught));
      }
      finally { if (!controller.signal.aborted) setLoading(false); }
    })();
    return () => controller.abort();
  }, [initializationAttempt]);
  const restart = () => { setError(""); setLoading(true); setInitializationAttempt(value => value + 1); };

  useEffect(() => {
    const controller = new AbortController(); setSessions([]); setSessionId(""); setMaterials([]); setReader(null);
    if (offeringId && offering?.capabilities.read) void gateway.sessions(offeringId, controller.signal).then(rows => {
      if (!controller.signal.aborted) {
        setSessions(rows);
        const destination=pendingNavigation.current;
        const exit = pendingExitSession.current;
        const exitLinked = exit?.offeringId === offeringId ? rows.find(row => row.id === exit.sessionId) : undefined;
        if (exit?.offeringId === offeringId) pendingExitSession.current = null;
        const linked=destination?.offering_id===offeringId&&rows.find(row=>row.id===destination?.session_id);
        const next=exitLinked?.id ?? (linked ? linked.id : currentSession(rows)?.id||"");
        setSessionId(next);
        if(destination?.offering_id===offeringId) {
          if(next) pendingNavigation.current={...destination,session_id:next};
          else {pendingNavigation.current=null;void run(()=>openVersion(destination.version_id,destination.page_no,destination.anchor_id,destination.sourceSessionId,destination.citation));}
        }
      }
    }).catch(caught => { if (!controller.signal.aborted) setError(errorText(caught)); })
      .finally(() => { if (!controller.signal.aborted) setSessionsRead(offeringId); });
    return () => controller.abort();
  }, [offeringId, offering?.capabilities.read, revisionTick]);

  useEffect(() => {
    const controller = new AbortController(); setMaterials([]); setReader(null);
    if (sessionId) void gateway.materials(sessionId, controller.signal).then(rows => {
      if (!controller.signal.aborted) {setMaterials(rows);const destination=pendingNavigation.current;if(destination&&(!destination.session_id||destination.session_id===sessionId)){pendingNavigation.current=null;void run(()=>openVersion(destination.version_id,destination.page_no,destination.anchor_id,destination.sourceSessionId,destination.citation));}}
    }).catch(caught => { if (!controller.signal.aborted) setError(errorText(caught)); });
    return () => controller.abort();
  }, [sessionId]);
  useEffect(()=>{
    if(!sessionId||!materials.some(item=>item.versions?.some(version=>!["READY","FAILED","REJECTED"].includes(version.processing_state)))) return;
    const controller=new AbortController();const interval=setInterval(()=>{void gateway.materials(sessionId,controller.signal).then(rows=>{if(!controller.signal.aborted)setMaterials(rows);}).catch(caught=>{if(!controller.signal.aborted)setError(errorText(caught));});},3000);
    return()=>{controller.abort();clearInterval(interval);};
  },[sessionId,materials]);

  useEffect(() => {
    if (!pendingUpload) return;
    if (pendingUpload.sessionId !== sessionId) { setPendingUpload(null); return; }
    const version = materials.flatMap(item => item.versions ?? []).find(item => item.id === pendingUpload.id);
    if (!version || !["READY", "FAILED", "REJECTED"].includes(version.processing_state)) return;
    setNotice(version.processing_state === "READY"
      ? `Phiên bản ${pendingUpload.versionNo} đã sẵn sàng. Hãy xem trước trước khi công bố.`
      : version.processing_state === "REJECTED"
        ? `Phiên bản ${pendingUpload.versionNo} không được chấp nhận. Xem chi tiết trong lịch sử phiên bản.`
        : `Chưa xử lý được phiên bản ${pendingUpload.versionNo}. Xem chi tiết trong lịch sử phiên bản.`);
    setPendingUpload(null);
  }, [materials, pendingUpload, sessionId]);

  const refreshCatalogs = useCallback(async () => {
    if (!admin||!session.canAccess.current||!managementLifetime.current||currentWorkspace.current.actorId!==actorId||currentWorkspace.current.offeringId!==offeringId) return;
    catalogRequest.current?.abort();const controller=new AbortController();catalogRequest.current=controller;setCatalogScope(undefined);
    try{
    const [terms, courses, actors, members] = await Promise.all([
      gateway.list<Catalog>("/terms",controller.signal), gateway.list<Catalog>("/courses",controller.signal),
      gateway.list<Catalog>("/admin/eligible-actors",controller.signal),
      offeringId ? gateway.list<Catalog>(`/offerings/${offeringId}/members`,controller.signal) : Promise.resolve([]),
    ]);
    if(!controller.signal.aborted&&currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId){setCatalogs({ terms, courses, actors, members });setCatalogScope(JSON.stringify([actorId,offeringId]));}
    }catch(caught){if(!controller.signal.aborted)throw caught;}
  }, [admin, actorId,offeringId,gateway]);
  useEffect(()=>{
    if(admin&&session.state==='ready')void refreshCatalogs().catch(caught=>setError(errorText(caught)));
    return()=>catalogRequest.current?.abort();
  },[admin,refreshCatalogs,session.state]);

  async function run(work: () => Promise<void>) {
    if (!session.canAccess.current) return;
    setBusy(true); setError(""); setNotice(""); setPendingUpload(null);
    try { await work(); } catch (caught) { setError(errorText(caught)); } finally { setBusy(false); }
  }
  /** Another class, session or document takes the place of the open one: a question half written to the lecture assistant goes with it. */
  const turnTo = (work: () => Promise<void>, within?: Element | null) => void leaveBy(() => { void run(work); }, "switch", within);
  /** Opened from beside the reader: only another document takes the place of the open one, not another page of the same. */
  const openDocument = (versionId: string, work: () => Promise<void>) =>
    !readerId || readerId === versionId ? void run(work) : turnTo(work, document.getElementById("learning-reader"));
  function followUpdate(update: LearningUpdate) {
    const work = () => openUpdate(update);
    if ((update.offering_id && update.offering_id !== offeringId)
      || (update.session_id && update.session_id !== sessionId && sessions.some(item => item.id === update.session_id))) turnTo(work);
    else if (update.event_type === "EXIT_TICKET_UPDATED") void run(work); // it opens over the session
    else openDocument(update.version_id, work);
  }
  async function openUpdate(update:LearningUpdate){
    await flushReaderState();
    if (update.event_type === "EXIT_TICKET_UPDATED" && update.exit_ticket_id && update.session_id) {
      if (update.offering_id && update.offering_id !== offeringId) {
        const rows = await gateway.offerings(admin);
        if (!rows.some(row => row.id === update.offering_id && row.capabilities.exit_tickets)) throw new Error(t("lwx.8"));
        pendingExitSession.current = { offeringId: update.offering_id, sessionId: update.session_id };
        setOfferings(rows); setOfferingId(update.offering_id);
      } else {
        if (!exitEnabled || !sessions.some(row => row.id === update.session_id)) throw new Error(t("lwx.8"));
        setSessionId(update.session_id);
      }
      selectExitTicket(update.exit_ticket_id, update.session_id);
      return;
    }
    const sourceSessionId = update.event_type === "PAGE_EXPLANATION_PUBLISHED" ? update.session_id ?? undefined : undefined;
    if(update.offering_id&&update.offering_id!==offeringId){setOfferings(await gateway.offerings(admin));pendingNavigation.current={...update,sourceSessionId};setOfferingId(update.offering_id);return;}
    if(update.session_id&&update.session_id!==sessionId&&sessions.some(item=>item.id===update.session_id)){pendingNavigation.current={...update,sourceSessionId};setSessionId(update.session_id);return;}
    await openVersion(update.version_id,update.page_no,undefined,sourceSessionId);
  }
  function selectExitTicket(id: string, sourceSessionId = sessionId) {
    exitFocusOrigin.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setExitSelection({ actorId, sessionId: sourceSessionId, id });
    requestAnimationFrame(() => document.getElementById(`learning-exit-ticket-${id}`)?.focus());
  }
  function closeExitTicket() {
    setExitSelection(undefined);
    const origin = exitFocusOrigin.current;
    if (origin?.isConnected) origin.focus();
    else document.getElementById("learning-exit-tickets-heading")?.focus();
  }
  function openExitSource(versionId: string, page: number) {
    openDocument(versionId, async () => {
      await openVersion(versionId, page, undefined, sessionId);
      requestAnimationFrame(() => document.getElementById("learning-reader")?.focus());
    });
  }
  async function reviewedWrite<T>(path: string, payload: Record<string, unknown>, action: string, title: string, method = "POST"): Promise<T> {
    if(currentManagement.current||managementRequests.current.size||currentPublication.current||publicationPending.current)throw new Error(t("lwx.9"));
    if(!session.canAccess.current)throw new Error(t("lwx.10"));
    const target = path.split("/").filter(part=>/^[0-9a-f]{8}-[0-9a-f-]{27}$/.test(part)).at(-1);
    const requestedActor = action.startsWith("exit-") || action.startsWith("ocr-") ? actorId : undefined;
    const body = { action, target_id: target, payload };
    const context=target&&!action.startsWith('idea-')?{offering:offering?.title,session:path.startsWith('/sessions/')||action.startsWith('exit-')||action==='page-explanation-update'?activeSession?.title:undefined}:{};
    const controller=new AbortController();managementRequests.current.add(controller);
    let preview:LearningPreview;
    try{
      preview=await gateway.write<LearningPreview>("/action-previews",body,"POST",undefined,
        requestedActor?{"X-Campus-Reader-Actor":requestedActor}:{},controller.signal);
      if(controller.signal.aborted||!managementLifetime.current)throw new Error(t("lwx.1"));
    }finally{managementRequests.current.delete(controller);}
    setManagementConfirmed(false);
    return new Promise<T>((resolve, reject) => {const next={ action,title, path, payload, method, preview, actorId: requestedActor,context, resolve:(value:unknown)=>resolve(value as T),reject };currentManagement.current=next;setManagement(next);});
  }
  function cancelManagement() { management?.reject(new Error(t("lwx.11"))); currentManagement.current=null;setManagement(null); }
  async function confirmManagement() {
    if (!management || !managementConfirmed || confirmingManagement.current || !session.canAccess.current) return;
    confirmingManagement.current=true;setManagementSubmitting(true);
    try {
      const body = { ...management.payload, preview_id: management.preview.preview_id, confirmation_token: management.preview.confirmation_token };
      const key = `learning-action:${management.preview.preview_id}`;
      const result = management.actorId
        ? await gateway.write(management.path, body, management.method, key, { "X-Campus-Reader-Actor": management.actorId })
        : await gateway.write(management.path, body, management.method, key);
      management.resolve(result); currentManagement.current=null;setManagement(null);
    } catch (caught) { management.reject(caught instanceof Error ? caught : new Error(errorText(caught))); currentManagement.current=null;setManagement(null); }
    finally { confirmingManagement.current=false;setManagementSubmitting(false); }
  }
  async function reloadMaterials() { if (sessionId) setMaterials(await gateway.materials(sessionId)); }
  async function openVersion(versionId: string, pageNo?: number, noteId?:string, sourceSessionId?:string, citation?: ReaderSelection) {
    await flushReaderState();
    const metadata = await gateway.reader(versionId);
    if(pageNo&&pageNo>metadata.page_count)throw new Error(t("lwx.5"));
    const [saved, marks] = await Promise.all([
      gateway.request<{ revision?: number; state?: ReaderState } & Partial<ReaderState>>(
        `/me/reader-state/${versionId}`, { headers: { "X-Campus-Reader-Actor": actorId } },
      ),
      gateway.list<Bookmark>(`/me/bookmarks?version_id=${versionId}`),
    ]);
    const sync = readerSync.current.get(versionId) ?? { actorId, revision: saved.revision ?? 0 };
    if (!sync.pending) sync.revision = saved.revision ?? 0;
    readerSync.current.set(versionId, sync);
    const initial = sync.pending ?? (saved.state || (saved.page_no ? saved : undefined)) as ReaderState | undefined;
    setReaderSessionId(sourceSessionId);
    setIdeaCitation(citation);
    setReaderState(pageNo?{...initial,page_no:pageNo,offset_x:0,offset_y:0} as ReaderState:initial);
    setBookmarks(marks); if(readerId!==versionId){setAnnotations([]);labelDraft.current="";} setSelection(null);setAnchorId(noteId);setPresentation(null);setReaderPage(pageNo||initial?.page_no||1); setReaderGeneration(++readerEpoch.current); setReader(metadata);
  }
  function beginIdea(selection: ReaderSelection) {
    setIdeaDraftRequest(previous => ({ sequence: (previous?.sequence ?? 0) + 1, selection }));
  }
  function openStudySource(page: number, quote?: string) {
    if (!readerId || !reader || !Number.isInteger(page) || page < 1 || page > reader.page_count) return;
    setOcrNavigation(previous => ({ generation: readerGeneration, sequence: (previous?.sequence ?? 0) + 1, page, quote }));
    setIdeaCitation(undefined);
    bringIntoView("learning-reader-page", focusLost() ? "learning-reader" : undefined);
  }
  /** Open a lecture with a question in the assistant's box, for the student to send or change. */
  function askIn(versionId: string, page: number, text: string) {
    openDocument(versionId, async () => {
      await openVersion(versionId, page, undefined, versionId === readerId ? readerSessionId : undefined);
      setStudyDraft({ versionId, sequence: Date.now(), text });
      setTimeout(() => bringIntoView("lecture-tutor", "lecture-tutor-question"), 300); // the panel of another lecture is drawn first
    });
  }
  /** On a narrow screen the tutor stands below the page it cites: go there, or the button seems to do nothing. */
  function bringIntoView(id: string, focus?: string) {
    requestAnimationFrame(() => {
      const target = document.getElementById(id), box = target?.getBoundingClientRect();
      if (target && box && (box.bottom < 160 || box.top > window.innerHeight - 160)) target.scrollIntoView?.({ block: "start",
        behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      if (focus) document.getElementById(focus)?.focus({ preventScroll: true });
    });
  }
  function openOcrSource(page: number, anchor?: LearningOcrAnchor, focus = true) {
    if (!readerId || !reader || !Number.isInteger(page) || page < 1 || page > reader.page_count) return;
    setOcrNavigation(previous => ({ generation: readerGeneration, sequence: (previous?.sequence ?? 0) + 1, page }));
    setIdeaCitation(anchor ? { version_id: readerId, page_no: page, anchor: { kind: "REGION", rects: [anchor] } } : undefined);
    if (focus) requestAnimationFrame(() => document.getElementById("learning-reader")?.focus());
  }
  async function openIdeaSource(source: IdeaSource) {
    const citation = source.kind === "REGION" ? { version_id: source.version_id, page_no: source.page_no,
      anchor: { kind: "REGION" as const, rects: source.rects } } : undefined;
    if (source.offering_id !== offeringId) {
      await flushReaderState();
      const available = await gateway.offerings(admin);
      if (!available.some(item => item.id === source.offering_id && item.capabilities.read)) throw new Error(t("lwx.12"));
      pendingNavigation.current = { version_id: source.version_id, offering_id: source.offering_id, page_no: source.page_no, citation };
      setOfferings(available); setOfferingId(source.offering_id);
      return;
    }
    await openVersion(source.version_id, source.page_no, undefined, undefined, citation);
    requestAnimationFrame(() => document.getElementById("learning-reader")?.focus());
  }
  function setSyncIssue(id: string, issue?: "conflict" | "retry") {
    setSyncIssues(previous => {
      if (previous[id] === issue) return previous;
      const next = { ...previous };
      if (issue) next[id] = issue;
      else delete next[id];
      return next;
    });
  }
  async function closeReader() { await flushReaderState(); setStudyRequest(undefined); setStudyDraft(undefined); setReader(null); }
  async function flushReaderState(id = readerId) {
    if (!session.canAccess.current) return;
    const sync = id && readerSync.current.get(id);
    if (!id || !sync) return;
    clearTimeout(sync.timer);
    sync.timer = undefined;
    while (sync.saving) {
      if (!(await sync.saving)) return;
    }
    if (!sync.pending || sync.conflict) return;
    const snapshot = sync.pending;
    const save = (async () => {
      try {
        const saved = await gateway.write<{ revision: number }>(
          `/me/reader-state/${id}`, { ...snapshot, revision: sync.revision }, "PUT", undefined,
          { "X-Campus-Reader-Actor": sync.actorId },
        );
        sync.revision = saved.revision;
        if (sync.pending === snapshot) sync.pending = undefined;
        setSyncIssue(id);
        return true;
      } catch (caught) {
        sync.conflict = caught instanceof LearningApiError && caught.status === 409;
        setSyncIssue(id, sync.conflict ? "conflict" : "retry");
        return false;
      }
    })();
    sync.saving = save;
    try { await save; }
    finally { if (sync.saving === save) sync.saving = undefined; }
  }
  function saveReaderState(state: ReaderState) {
    const sync = readerId ? readerSync.current.get(readerId) : undefined;
    if (!readerId || !sync || readerGeneration !== readerEpoch.current) return;
    sync.pending = state;
    if (!sync.timer && !sync.conflict) {
      sync.timer = setTimeout(() => { void flushReaderState(readerId); }, 5000);
    }
  }
  async function saveBookmark(page: number, label?: string) {
    if (!readerId) return;
    try {
      await gateway.write("/me/bookmarks", { version_id: readerId, page_no: page, label: label?.trim() || `Trang ${page}` });
      const marks = await gateway.list<Bookmark>(`/me/bookmarks?version_id=${readerId}`);
      if (readerEpoch.current !== readerGeneration) return;
      setBookmarks(marks);
      setError(""); setNotice(t("lwx.13"));
    } catch (caught) {
      setError(errorText(caught));
      throw caught;
    }
  }
  async function removeBookmark(id: string) {
    const mark = bookmarks.find(one => one.id === id);
    if (!mark || !readerId) return;
    const tell = wordOn(id);
    try {
      try { await gateway.write(`/me/bookmarks/${id}`, { status: "ARCHIVED", revision: mark.revision }, "PATCH"); } catch (refused) {
        const marks = await gateway.list<Bookmark>(`/me/bookmarks?version_id=${readerId}`); // taken off in another window: done all the same
        if (marks.some(one => one.id === id)) { if (readerEpoch.current === readerGeneration) setBookmarks(marks); throw refused; }
      }
      tell(true);
      if (readerEpoch.current !== readerGeneration) return;
      setBookmarks(current => current.filter(one => one.id !== id));
      setError(""); setNotice(t("lwx.unmarked"));
    } catch (caught) { tell(false); setError(errorText(caught)); }
  }
  async function resolveReaderConflict(useLocal: boolean) {
    const sync = readerId ? readerSync.current.get(readerId) : undefined;
    if (!readerId || !sync?.conflict) return;
    const saved = await gateway.request<ReaderState & {revision:number}>(
      `/me/reader-state/${readerId}`, { headers: { "X-Campus-Reader-Actor": sync.actorId } },
    );
    sync.revision = saved.revision;
    sync.conflict = false;
    if (useLocal) {
      await flushReaderState(readerId);
      if (sync.pending) return;
    } else {
      sync.pending = undefined;
      setReaderState(saved);
      setReaderPage(saved.page_no);
      setReaderGeneration(++readerEpoch.current);
    }
    setSyncIssue(readerId);
    setNotice(t("lwx.14"));
  }
  useEffect(() => {
    const reconnect = () => {
      for (const id of readerSync.current.keys()) void flushReaderState(id);
    };
    window.addEventListener("online", reconnect);
    return () => {
      window.removeEventListener("online", reconnect);
      for (const sync of readerSync.current.values()) clearTimeout(sync.timer);
    };
  }, []);
  useEffect(() => {
    if (!readerId || session.state !== "ready") return;
    const controller = new AbortController();
    let inflight = false;
    const revalidate = () => { inflight = true; void gateway.reader(readerId, controller.signal).then(metadata=>{
      if(!controller.signal.aborted)setReader(current=>(current?.version_id||current?.id)===readerId?metadata:current);
    }).catch(caught => {
      if (controller.signal.aborted)return;
      if(caught instanceof LearningApiError&&caught.status===401){ void session.check(); return; }
      if(caught instanceof LearningApiError&&[403,404].includes(caught.status)){
        setReader(null);setError(caught.status===404?t("lwx.15"):errorText(caught));
      }
    }).finally(() => { inflight = false; }); };
    // A focus also re-checks the account, which briefly leaves the "ready" state and tears this effect down.
    // Without this retry the check that was cut off would be lost and a newer or retracted version unseen.
    if (revalidateInterrupted.current) { revalidateInterrupted.current = false; revalidate(); }
    const visibility = () => { if (document.visibilityState === "visible") revalidate(); else void flushReaderState(); };
    window.addEventListener("focus", revalidate); document.addEventListener("visibilitychange", visibility);
    const interval = setInterval(revalidate, 30000);
    return () => { if (inflight) revalidateInterrupted.current = true; controller.abort(); clearInterval(interval); window.removeEventListener("focus", revalidate); document.removeEventListener("visibilitychange", visibility); };
  }, [readerId, session.state, session.check]);
  useEffect(()=>{
    if(!anchorId||!readerId)return;
    const note=annotations.find(item=>item.id===anchorId&&item.version_id===readerId&&item.page_no===readerPage);
    if(note)setSelection({version_id:readerId,page_no:note.page_no,anchor:note.anchor});
  },[anchorId,annotations,readerId,readerPage]);

  async function publishPreview(versionId: string, action: "publish" | "retract" | "cancel-publication", scheduledAt?: string, replacementId?: string) {
    if(currentManagement.current||managementRequests.current.size)throw new Error(t("lwx.9"));
    if(!session.canAccess.current)throw new Error(t("lwx.10"));
    const generation=++publicationGeneration.current;publicationPending.current=true;
    const material=materials.find(item=>item.versions.some(version=>version.id===versionId));
    const version=material?.versions.find(item=>item.id===versionId);
    const context={offeringTitle:offering?.title,sessionTitle:activeSession?.title,materialTitle:material?.title,versionNo:version?.version_no,timeZone};
    setConfirmed(false);
    try{
    let changeRevision: number | undefined;
    if (action === "publish") {
      const material = materials.find(item => item.versions.some(version => version.id === versionId));
      const version = material?.versions.find(item => item.id === versionId);
      if (material && version?.capabilities?.version_changes && olderPublishedVersions(material, version).length) {
        const { change_set: change } = await gateway.request<{ change_set: LearningVersionChangeSet | null }>(
          `/versions/${versionId}/change-set`, { headers: { "X-Campus-Reader-Actor": actorId } });
        if (!change?.base_available) throw new Error("Hãy lưu mô tả thay đổi và chọn phạm vi trước khi công bố.");
        changeRevision = change.revision;
      }
    }
    if(generation!==publicationGeneration.current||!managementLifetime.current)throw new Error("Yêu cầu xem trước đã đổi; bản đang soạn vẫn được giữ.");
    const result = await gateway.preview(versionId, action, scheduledAt, replacementId, changeRevision);
    if(generation!==publicationGeneration.current||!managementLifetime.current)throw new Error("Yêu cầu xem trước đã đổi; bản đang soạn vẫn được giữ.");
    const next={ preview: result, versionId, action, scheduledAt, replacementId,context };currentPublication.current=next;setPreview(next);
    }finally{if(generation===publicationGeneration.current)publicationPending.current=false;}
  }
  /** The sessions or lectures of a confirmation in their new order, by name: an id says nothing to the person who confirms. */
  function orderText(ids: unknown[]) {
    if (!ids.length) return "Không có mục nào";
    return ids.map((id, index) => `${index + 1}. ${[...sessions, ...materials].find(item => item.id === id)?.title ?? "Mục không còn trong danh sách"}`).join("; ");
  }
  async function reorderSession(id: string, direction: number) {
    const ids = sessions.map(item=>item.id); const index=ids.indexOf(id); const next=index+direction;
    if(index<0 || next<0 || next>=ids.length) return;
    [ids[index],ids[next]]=[ids[next],ids[index]];
    await reviewedWrite(`/offerings/${offeringId}/session-order`,{session_ids:ids},"order_sessions","Đổi thứ tự buổi học","PUT");
    setSessions(await gateway.sessions(offeringId));
  }
  async function reorderMaterial(id:string,direction:number) {
    const ids=materials.map(item=>item.id),index=ids.indexOf(id),next=index+direction;
    if(index<0||next<0||next>=ids.length)return;
    [ids[index],ids[next]]=[ids[next],ids[index]];
    await reviewedWrite(`/sessions/${sessionId}/material-links`,{material_ids:ids},"material_links","Sắp xếp học liệu trong buổi","PUT");await reloadMaterials();
  }
  async function applyPublication() {
    if (!preview || !confirmed) return;
    if (Date.parse(preview.preview.expires_at) <= Date.now()) throw new Error(t("lwx.16"));
    await gateway.write(`/versions/${preview.versionId}/${preview.action}`, {
      preview_id: preview.preview.preview_id, confirmation_token: preview.preview.confirmation_token,
      ...(preview.scheduledAt ? { scheduled_at: preview.scheduledAt } : {}),
      ...(preview.replacementId ? { replacement_version_id: preview.replacementId } : {}),
      ...(preview.preview.change_set ? { change_set_revision: preview.preview.change_set.revision } : {}),
    }, "POST", `learning-publication:${preview.preview.preview_id}`);
    setPreview(null); await reloadMaterials(); setNotice(t("lwx.17"));
  }
  async function upload(draft:UploadDraft,file:File,signal:AbortSignal,onIntent:(id:string)=>void,materialId?:string) {
    if(!session.canAccess.current)throw new Error(t("lwx.10"));
    let targetId=materialId??draft.targetId;
    if(!targetId){
      // The lecture is made before its file is sent: a file that is no PDF or PowerPoint inside must not leave an empty one behind.
      if(!await hasLectureContent(file))throw new Error("Tệp này không phải PDF hay PowerPoint thật dù tên có đuôi như vậy. Hãy chọn tệp khác.");
      draft.creating=true;
      const created=await gateway.write<LearningMaterial>(`/offerings/${offeringId}/materials`,{title:draft.title.trim(),description:"",session_id:sessionId},"POST",draft.createKey,{},signal);
      targetId=created.id;draft.targetId=targetId;
    }
    const version=await gateway.upload(targetId,file,signal,onIntent,draft.attempt);
    if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId&&currentWorkspace.current.sessionId===sessionId){
      const rows=await gateway.materials(sessionId);
      if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId&&currentWorkspace.current.sessionId===sessionId)setMaterials(rows);
    }
    return version;
  }
  function acceptedUpload(version:LearningVersion){
    if(currentWorkspace.current.actorId!==actorId||currentWorkspace.current.offeringId!==offeringId||currentWorkspace.current.sessionId!==sessionId)return;
    setNotice(`Đã nhận phiên bản ${version.version_no}. Hệ thống đang kiểm tra tệp; trạng thái sẽ tự cập nhật. Chỉ công bố sau khi xem trước bản sẵn sàng.`);
    setPendingUpload({id:version.version_id||version.id,versionNo:version.version_no,sessionId});
  }

  const canAsk = !!reader && !!reader.capabilities.study_assistant?.available && has("learning.study_assistant");
  const pdfReader = reader && <LearningPdfReader key={`${reader.version_id || reader.id}:${readerGeneration}`}
    version={{...reader,version_id:reader.version_id||reader.id,download_allowed:reader.capabilities.download,download_path:`/v1/learning/versions/${reader.version_id||reader.id}/download`}}
    initialState={readerState} onStateChange={saveReaderState} onPageChange={setReaderPage} presentation={presentation}
    bookmarks={bookmarks} annotations={annotations} citation={ideaCitation}
    navigation={ocrNavigation?.generation === readerGeneration ? ocrNavigation : undefined} focusedAnnotationId={anchorId}
    onSelection={value=>{setAnchorId(undefined);setSelection(value);}} onIdeaSelection={reader.capabilities.idea_cards && has("learning.idea_cards") ? beginIdea : undefined}
    onAsk={canAsk ? value => { setStudyRequest(previous => ({ sequence: (previous?.sequence ?? 0) + 1, selection: value })); bringIntoView("lecture-tutor"); } : undefined}
    onAnnotationClick={note=>{setAnchorId(note.id);setSelection({version_id:reader.version_id||reader.id,page_no:note.page_no,anchor:note.anchor});}}
    onBookmark={saveBookmark} onUnmark={removeBookmark} labelDraft={labelDraft}/>;

  // An open document or exit ticket gets the page to itself; a lecturer keeps the class tools below, because
  // an exit ticket or a shared explanation is written from the page being read.
  const reading = !!reader || !!exitTicketId;
  return <><LearningSessionNotice state={session.state} onCheck={() => void session.check()} />
    <PreservedActivity mode={session.state === "ready" ? "visible" : "hidden"}>
    <AppShell activeNav="learning" userRole={role}><div className={styles.workspace} data-reading={reading||undefined}>
    <header className={styles.heading} hidden={reading}>
      <div><h1><PageMark />{t("lwx.18")}</h1><p>{t("lwx.19")}</p></div>
      <div className={styles.headingTools}>
        {loading && !offerings.length && <i className={`campus-skeleton ${styles.offeringWait}`} aria-hidden="true" />}
        {offerings.length > 0 && <label className={styles.offering}>
          <span>{t("lwx.27")}</span>
          <select aria-label={t("lwx.27")} value={offeringId} onChange={event => {
            const id = event.target.value;
            turnTo(async () => { await flushReaderState(); setSessions([]); setSessionId(""); setOfferingId(id); });
          }}>
            <option value="">{t("lwx.28")}</option>
            {offerings.map(item => <option key={item.id} value={item.id}>
              {item.title || item.section_code}{item.term_name && offerings.some(other => other.id !== item.id && other.title === item.title) ? ` · ${item.term_name}` : ""}{item.status === "ARCHIVED" ? ` · ${t("lwx.29")}` : ""}
            </option>)}
          </select>
        </label>}
        <IconButton label={t("lwx.21")} variant="outline" icon={<RefreshCw size={18} />} disabled={busy || loading} onClick={() => {
          if (!capabilities || capabilities.enabled === false || capabilities.available === false) {
            restart(); return;
          }
          void run(async () => { setOfferings(await gateway.offerings(admin)); if (sessionId) await reloadMaterials(); setNotice(t("lwx.20")); });
        }} />
      </div>
    </header>
    {error && (role === "guest" ? <div role="alert" className="campus-panel campus-empty-state">
      <BookOpen aria-hidden="true" /><p>{error}</p>
      {signedOut ? <Link className="fluent-btn-primary" href={`/login?redirect=${encodeURIComponent(loginTarget)}`}>{t("lwx.22")}</Link>
        : <button type="button" className="fluent-btn-secondary" onClick={restart}>{t("asx.retry")}</button>}
    </div> : <div role="alert" className={`${styles.alert} ${styles.error}`}><p>{error}</p></div>)}
    {notice && <p role="status" className={`${styles.alert} ${styles.done}`}>{notice}</p>}
    {busy&&<p role="status" className={styles.busy}>{t("lwx.23")}</p>}
    {loading ? <div className={styles.columns}><p role="status" className="sr-only">{t("lwx.24")}</p><i className="campus-skeleton card-skeleton" aria-hidden="true" /><i className="campus-skeleton card-skeleton" aria-hidden="true" /></div>
      : capabilities && (capabilities.enabled === false || capabilities.available === false) ? <div className="campus-panel campus-empty-state"><BookOpen aria-hidden="true" /><p>{t("lwx.25")}</p></div> : <>
      <div className={styles.library} hidden={reading && (!manageable || (!!exitTicketId && !reader))}>
      {!offerings.length && role !== "guest" && <div className="campus-panel campus-empty-state">
        <BookOpen aria-hidden="true" /><h2>{t("lwx.31")}</h2><p>{t("lwx.32")}</p>
      </div>}
      {actorId && <LearningNotifications actorId={actorId} classNames={Object.fromEntries(offerings.map(item=>[item.id,item.title||item.section_code]))} onOpen={followUpdate}/>}
      {admin && <details className={styles.panel} onToggle={event => { if (event.currentTarget.open) void run(refreshCatalogs); }}><summary>Quản trị học kỳ, học phần và thành viên</summary><div className={styles.adminTools}>
        <section><h2>Học kỳ mới</h2>
        <LearningMetadataForm actorId={actorId} draftId="admin:new-term" className={styles.form} disabled={busy}
          initialValues={{name:"",start_date:"",end_date:""}} basis={{timezone:CAMPUS_TIMEZONE}}
          toPayload={({values,basis})=>{if(values.start_date&&values.end_date&&values.end_date<values.start_date)throw new Error("Ngày kết thúc phải bằng hoặc sau ngày bắt đầu.");return {name:values.name.trim(),start_date:values.start_date,end_date:values.end_date,timezone:basis.timezone};}}
          onSave={async payload=>{await reviewedWrite("/terms",payload,"create_term","Tạo học kỳ");await refreshCatalogs();if(currentWorkspace.current.actorId===actorId)setNotice("Đã tạo học kỳ.");}}>
          {(values,change)=><><label>Tên học kỳ<input name="name" required value={values.name} onChange={event=>change("name",event.target.value)}/></label><label>Ngày bắt đầu<DateInput name="start_date" required value={values.start_date} onChange={event=>change("start_date",event.target.value)}/></label><label>Ngày kết thúc<DateInput name="end_date" required value={values.end_date} onChange={event=>change("end_date",event.target.value)}/></label><button>Tạo học kỳ</button></>}
        </LearningMetadataForm></section>
        <section><h2>Học phần mới</h2>
        <LearningMetadataForm actorId={actorId} draftId="admin:new-course" className={styles.form} disabled={busy} initialValues={{code:"",name:""}}
          toPayload={({values})=>({code:values.code.trim(),name:values.name.trim()})}
          onSave={async payload=>{await reviewedWrite("/courses",payload,"create_course","Tạo học phần");await refreshCatalogs();if(currentWorkspace.current.actorId===actorId)setNotice("Đã tạo học phần.");}}>
          {(values,change)=><><label>Mã học phần<input name="code" required value={values.code} onChange={event=>change("code",event.target.value)}/></label><label>Tên học phần<input name="name" required value={values.name} onChange={event=>change("name",event.target.value)}/></label><button>Tạo học phần</button></>}
        </LearningMetadataForm></section>
        <section><h2>Lớp học phần mới</h2>
        <LearningMetadataForm actorId={actorId} draftId="admin:new-offering" className={styles.form} disabled={busy} initialValues={{term_id:"",course_id:"",section_code:"",title:""}}
          toPayload={({values})=>({term_id:values.term_id,course_id:values.course_id,section_code:values.section_code.trim(),title:values.title.trim()})}
          onSave={async payload=>{
            const created=await reviewedWrite<LearningOffering>("/offerings",payload,"create_offering","Tạo lớp học phần");
            if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId){const rows=await gateway.offerings(true);if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId){setOfferings(rows);setOfferingId(created.id);setNotice("Đã tạo lớp học phần.");}}
          }}>
          {(values,change)=><><label>Học kỳ<select aria-label="Học kỳ" name="term_id" required value={values.term_id} onChange={event=>change("term_id",event.target.value)}><option value="">Chọn học kỳ</option>{catalogs.terms.map(item=><option key={item.id} value={item.id}>{label(item)}</option>)}</select></label><label>Học phần<select aria-label="Học phần" name="course_id" required value={values.course_id} onChange={event=>change("course_id",event.target.value)}><option value="">Chọn học phần</option>{catalogs.courses.map(item=><option key={item.id} value={item.id}>{label(item)}</option>)}</select></label><label>Mã lớp<input name="section_code" required value={values.section_code} onChange={event=>change("section_code",event.target.value)}/></label><label>Tên lớp<input name="title" required value={values.title} onChange={event=>change("title",event.target.value)}/></label><button>Tạo lớp</button></>}
        </LearningMetadataForm></section>
        {offeringId && <section className={styles.wide}><h2>Thành viên của {offering?.title || offering?.section_code || "lớp đang chọn"}</h2>
        <LearningMetadataForm actorId={actorId} draftId={`admin:member:${offeringId}`} className={styles.form} disabled={busy} initialValues={{actor_subject_id:"",role:"STUDENT"}}
          toPayload={({values})=>({actor_subject_id:values.actor_subject_id,role:values.role})}
          onSave={async payload=>{
            await reviewedWrite(`/offerings/${offeringId}/members`,payload,"add_member","Phân công thành viên lớp");await refreshCatalogs();
            if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId){const rows=await gateway.offerings(true);if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId){setOfferings(rows);setNotice("Đã phân công thành viên.");}}
          }}>
          {(values,change)=><><label>Tài khoản<select aria-label="Tài khoản" name="actor_subject_id" required value={values.actor_subject_id} onChange={event=>change("actor_subject_id",event.target.value)}><option value="">Chọn tài khoản</option>{catalogs.actors.map(item=><option key={item.id || item.subject_id || item.user_id} value={item.subject_id || item.user_id || item.id}>{label(item)}</option>)}</select></label><label>Vai trò trong lớp<select aria-label="Vai trò trong lớp" name="role" value={values.role} onChange={event=>change("role",event.target.value)}><option value="STUDENT">Sinh viên</option><option value="INSTRUCTOR">Giảng viên</option></select></label><button>Thêm thành viên</button></>}
        </LearningMetadataForm>
        {activeMembers.length > 0 && <ul className={styles.members}>{activeMembers.map(item=><li key={item.id}>
          <span><strong>{label(item)}</strong><small>{item.role === "INSTRUCTOR" ? "Giảng viên" : "Sinh viên"} · {item.status === "INACTIVE" ? "Ngưng phân công" : "Đang tham gia"}</small></span>
          <button aria-label={`${item.status === "INACTIVE" ? "Khôi phục" : "Ngưng phân công"}: ${label(item)}`} disabled={busy} onClick={()=>void run(async()=>{await reviewedWrite(`/offerings/${offeringId}/members/${item.id}`,{status:item.status === "INACTIVE" ? "ACTIVE" : "INACTIVE",revision:item.revision},"update_member",`${item.status === "INACTIVE" ? "Khôi phục phân công" : "Ngưng phân công"}: ${label(item)}`,"PATCH");await refreshCatalogs();})}>{item.status === "INACTIVE" ? "Khôi phục" : "Ngưng phân công"}</button>
        </li>)}</ul>}
        </section>}
        {offeringId && offering?.status === "ACTIVE" && <section className={`${styles.wide} ${styles.archive}`}><p>Khi lớp đã kết thúc, bạn có thể lưu trữ. Nội dung và lịch sử vẫn được giữ.</p>
          <button disabled={busy} onClick={()=>void run(async()=>{await reviewedWrite(`/offerings/${offeringId}/archive`,{revision:(offering as LearningOffering & {revision:number}).revision},"archive_offering","Lưu trữ lớp học phần");setOfferings(await gateway.offerings(true));})}>Lưu trữ lớp học phần</button>
        </section>}
        {offeringId && offering?.status === "ARCHIVED" && <section className={`${styles.wide} ${styles.archive}`}><p>Lớp đang lưu trữ nên chỉ đọc. Mở lại nếu lớp còn học hoặc đã lưu trữ nhầm.</p>
          <button disabled={busy} onClick={()=>void run(async()=>{await reviewedWrite(`/offerings/${offeringId}/restore`,{revision:offering.revision},"restore_offering","Mở lại lớp học phần");setOfferings(await gateway.offerings(true));})}>Mở lại lớp học phần</button>
        </section>}
      </div></details>}
      {offering && !offering.capabilities.read && <p className={`${styles.panel} ${styles.muted}`}>{t("lwx.35")}</p>}
      {offering?.capabilities.read && <div className={styles.columns}><aside className={`${styles.panel} ${styles.outline}`}><h2>{t("lwx.33")}</h2>{offering.status === "ARCHIVED" && <p className={styles.muted}>{t("lwx.34")}</p>}
        {!sessions.length && sessionsRead !== offeringId && <i className={`campus-skeleton ${styles.sessionsWait}`} aria-hidden="true" />}
        {!sessions.length ? <p className={sessionsRead === offeringId ? styles.muted : "sr-only"}>{t(sessionsRead === offeringId ? "lwx.36" : "stx.5")}</p> : <nav ref={sessionList} aria-label={t("lwx.37")} className={styles.sessions}>{sessionRows(sessions, sessionId, manageable ? null : openRuns).map(row=>{if("run" in row){const [first,last]=[row.run[0],row.run[row.run.length-1]].map(item=>sessionLabel(item).when);return <button key={row.run[0].id} className={styles.run} onClick={()=>setOpenRuns(old=>new Set([...old,...row.run.map(item=>item.id)]))}>
          <small>{first} – {last.replace(/^\D+/u,"")}</small> <span>{t("lwx.noDocs",{n:row.run.length})}<ChevronDown size={16} aria-hidden="true" /></span></button>;}
          const item=row.item,name={...sessionLabel(item),what:called.get(item.id)};return <button key={item.id} aria-pressed={item.id===sessionId} onClick={()=>item.id!==sessionId&&turnTo(async()=>{await flushReaderState();setSessionId(item.id);})}>
          <small>{[name.when, item.starts_at && `${shortWeekday(item.starts_at, t)} ${dayMonth(item.starts_at)}`].filter(Boolean).join(" · ")}</small> <span>{name.what}</span>
          {!!item.material_count && <> <em>{t("lwx.docs", { n: item.material_count })}</em></>}{!!item.assisted_count && has("learning.study_assistant") && <> <em className={styles.aiMark}><Sparkles size={14} aria-hidden="true" /> {t("sta.badgeShort")}</em></>}</button>;})}</nav>}
        {manageable && <details className={styles.addSession}><summary>Thêm buổi học</summary><LearningMetadataForm actorId={actorId} draftId={`new-session:${offeringId}`} className={styles.stack} disabled={busy}
          initialValues={{title:""}} basis={{sequence_no:Math.max(0,...sessions.map(item=>item.sequence_no))+1}}
          toPayload={({values,basis})=>({title:values.title.trim(),description:"",sequence_no:basis.sequence_no,starts_at:null})}
          onSave={async(payload,key)=>{
            if(!session.canAccess.current)throw new Error(t("lwx.10"));
            const created=await gateway.write<LearningSession>(`/offerings/${offeringId}/sessions`,payload,"POST",key);
            if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId){
              const rows=await gateway.sessions(offeringId);
              if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId){setSessions(rows);setSessionId(created.id);}
            }
          }}>{(values,change)=><><label>Tên buổi mới<input name="title" required maxLength={200} value={values.title} onChange={event=>change("title",event.target.value)}/></label><button className={styles.primary}>Thêm buổi</button></>}</LearningMetadataForm></details>}
        {manageable && offering && <label className="campus-check"><input type="checkbox" checked={offering.download_allowed !== false} disabled={busy}
          onChange={event=>{const download_allowed=event.target.checked;void run(async()=>{await gateway.write(`/offerings/${offeringId}`,{download_allowed,revision:offering.revision},"PATCH");setOfferings(await gateway.offerings(admin));});}}/><span>Cho sinh viên tải tệp gốc của học liệu</span></label>}
      </aside><section className={styles.session} aria-label={t("lwx.38")}><div className={styles.panel}>
        <header className={styles.sessionHead}><div>
          <h2>{activeSession ? called.get(activeSession.id) ?? sessionLabel(activeSession).what : t("lwx.39")}</h2>
          {activeSession && <p>{[sessionLabel(activeSession).when, activeSession.starts_at ? classDateTimeText(activeSession.starts_at, timeZone, language) : "", materials.length ? t("lwx.docs", { n: materials.length }) : ""].filter(Boolean).join(" · ")}</p>}
          {activeSession?.description && <p className={styles.sessionAbout}>{activeSession.description.replaceAll(" · ", "\u00a0· ")}</p>}
        </div>
        {manageable && activeSession && sessions.length > 1 && <div className={styles.order}><IconButton label="Đưa buổi lên" icon={<ArrowUp size={18} />} disabled={busy||sessions[0]?.id===sessionId} onClick={()=>void run(()=>reorderSession(sessionId,-1))} /><IconButton label="Đưa buổi xuống" icon={<ArrowDown size={18} />} disabled={busy||sessions.at(-1)?.id===sessionId} onClick={()=>void run(()=>reorderSession(sessionId,1))} /></div>}
        </header>
        {manageable && <p id="learning-class-timezone" className="sr-only">Giờ nhập theo {zoneName(timeZone)}.</p>}
        {sessionId && !materials.length && <div className="campus-empty-state"><FileText aria-hidden="true" /><p>{t("lwx.40")}</p></div>}
        <ul className={styles.materials}>{materials.map(item=><li key={item.id} className={styles.material}>
          <div className={styles.materialHead}><i aria-hidden="true"><FileText size={20} /></i><div>
            <h3>{item.title}</h3>{item.description && <p>{item.description}</p>}
            {has("learning.study_assistant") && item.versions?.some(version => version.id === item.current_published_version_id && version.capabilities?.study_assistant?.available)
              && <p className={styles.aiMark}><Sparkles size={14} aria-hidden="true" /> {t("sta.badge")}</p>}
            {(manageable || item.visibility === "HIDDEN" || !item.current_published_version_id) && <p className={`${styles.badge} ${item.visibility === "HIDDEN" || !item.current_published_version_id ? styles.badgeMuted : styles.badgeLive}`}>{item.visibility === "HIDDEN" ? "Đang ẩn" : item.current_published_version_id ? "Đã công bố" : "Chưa công bố"}</p>}
          </div>
          {item.current_published_version_id && <button className={styles.primary} disabled={busy} onClick={()=>turnTo(()=>openVersion(item.current_published_version_id!,undefined,undefined,sessionId))}>{t("lwx.41")}</button>}
          {manageable&&materials.length>1&&<div className={styles.order}><IconButton label="Đưa bài lên" icon={<ArrowUp size={18} />} disabled={busy||materials[0]?.id===item.id} onClick={()=>void run(()=>reorderMaterial(item.id,-1))} /><IconButton label="Đưa bài xuống" icon={<ArrowDown size={18} />} disabled={busy||materials.at(-1)?.id===item.id} onClick={()=>void run(()=>reorderMaterial(item.id,1))} /></div>}
          </div>
          {(manageable || (item.versions?.length ?? 0) > 1 || !item.current_published_version_id) && <div className={styles.tools}>
          <details><summary>{t("lwx.42")}</summary>{item.versions?.length ? item.versions.map(version=><div className={styles.version} key={version.id}>
            <span>Phiên bản {version.version_no} · {stateLabel(version.processing_state)} · {stateLabel(version.publication_state)}</span>
            {version.source_media_type==='application/vnd.openxmlformats-officedocument.presentationml.presentation'&&<span>{t("lwx.44")}</span>}
            {manageable && !!version.hidden_slides && <p className="campus-note">{t("lwx.hiddenSlides", { n: version.hidden_slides })}</p>}
            {['FAILED','REJECTED'].includes(version.processing_state)&&<p role="alert">{version.error_detail||t("lwx.45")}</p>}
            {version.publication_state==="QUARANTINED"&&<p role="alert">Tệp này bị cách ly vì không vượt qua kiểm tra an toàn nên đã được ẩn khỏi sinh viên và không thể mở hay công bố. Hãy kiểm tra tệp rồi tải lên một bản mới.</p>}
            {version.processing_state === "READY" && version.publication_state!=="QUARANTINED" && <button disabled={busy} onClick={()=>turnTo(()=>openVersion(version.id,undefined,undefined,sessionId))}>{version.publication_state === "PUBLISHED" ? "Mở" : "Xem trước"}</button>}
            {manageable && version.processing_state === "READY" && version.publication_state!=="QUARANTINED" && <><button disabled={busy} onClick={()=>void run(()=>publishPreview(version.id,version.publication_state === "PUBLISHED" ? "retract" : "publish"))}>{version.publication_state === "PUBLISHED" ? "Thu hồi" : "Công bố"}</button>
              {version.publication_state !== "PUBLISHED" && <LearningMetadataForm actorId={actorId} draftId={`publication-schedule:${version.id}`} className={styles.form} disabled={busy} clearOnSuccess={false}
                initialValues={{scheduled_at:""}} basis={{timeZone}} toPayload={({values,basis})=>({scheduled_at:classDateTimeToUtc(values.scheduled_at,String(basis.timeZone))})}
                onSave={payload=>publishPreview(version.id,"publish",String(payload.scheduled_at))}>
                {(values,change)=><><label>Hẹn giờ công bố<DateInput name="scheduled_at" type="datetime-local" aria-describedby="learning-class-timezone" required value={values.scheduled_at} onChange={event=>change("scheduled_at",event.target.value)}/></label><button>Đặt lịch công bố</button></>}
              </LearningMetadataForm>}
              {version.publication_state === "SCHEDULED" && <button disabled={busy} onClick={()=>void run(()=>publishPreview(version.id,"cancel-publication"))}>Hủy lịch công bố</button>}
              {version.schedule_error === "CHANGE_SET_STALE" && <p role="status">Lịch đã dừng do mô tả hoặc bản trước thay đổi. Hãy xem trước lại.</p>}
              {version.capabilities?.version_changes && version.publication_state !== "RETRACTED" && <VersionChangeEditor
                key={`${actorId}:${version.id}`} actorId={actorId} version={version} material={item}
                onSave={(payload, key) => version.publication_state === "PUBLISHED"
                  ? reviewedWrite<LearningVersionChangeSet>(`/versions/${version.id}/change-set`, payload,
                    "version-change-save", `Đính chính mô tả của bản ${version.version_no}`, "PUT")
                  : gateway.write<LearningVersionChangeSet>(`/versions/${version.id}/change-set`, payload, "PUT",
                    key, { "X-Campus-Reader-Actor": actorId })}
              />}
            </>}
          </div>) : <p>{t("lwx.43")}</p>}</details>
          {manageable && <details><summary>Chỉnh sửa thông tin học liệu</summary><LearningMetadataForm actorId={actorId} draftId={`material:${item.id}`} className={styles.stack} disabled={busy}
            initialValues={{title:item.title,description:item.description??"",visibility:item.visibility}} basis={{revision:item.revision}}
            fieldLabels={{title:'Tiêu đề',description:'Mô tả',visibility:'Hiển thị'}}
            valueLabels={{visibility:{VISIBLE:'Hiển thị trong lớp',HIDDEN:'Ẩn với sinh viên'}}}
            onRead={async signal=>{
              const rows=await gateway.materials(sessionId,signal);
              if(signal.aborted||!session.canAccess.current||currentWorkspace.current.actorId!==actorId||currentWorkspace.current.sessionId!==sessionId)throw new Error('Phạm vi học liệu đã thay đổi. Bản nháp vẫn được giữ.');
              const latest=rows.find(row=>row.id===item.id);
              if(!latest)throw new Error('Không còn quyền đọc học liệu để đối chiếu. Bản nháp vẫn được giữ.');
              return {values:{title:latest.title,description:latest.description??'',visibility:latest.visibility},basis:{revision:latest.revision}};
            }}
            toPayload={({values,basis})=>({...values,title:values.title.trim(),description:values.description.trim(),revision:basis.revision})}
            onSave={async payload=>{
              await reviewedWrite(`/materials/${item.id}`,payload,"hide_material","Cập nhật thông tin và quyền xem bài","PATCH");
              if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.sessionId===sessionId){
                const rows=await gateway.materials(sessionId);
                if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.sessionId===sessionId)setMaterials(rows);
              }
            }}>{(values,change)=><><label>Tiêu đề<input name="title" value={values.title} onChange={event=>change("title",event.target.value)} required/></label><label>Mô tả<textarea name="description" value={values.description} onChange={event=>change("description",event.target.value)}/></label><label>Hiển thị<select aria-label="Hiển thị" name="visibility" value={values.visibility} onChange={event=>change("visibility",event.target.value)}><option value="VISIBLE">Hiển thị trong lớp</option><option value="HIDDEN">Ẩn với sinh viên</option></select></label><div className={styles.row}><button>Lưu thông tin</button></div></>}</LearningMetadataForm></details>}
          {manageable && <details><summary>{t("lwx.55")}</summary><LearningUploadForm actorId={actorId} draftId={`version-upload:${item.id}`} existing accept={uploadAccept} pptxEnabled={pptxEnabled} disabled={busy}
            maxBytes={capabilities?.max_file_bytes||capabilities?.limits?.max_file_bytes||50*1024*1024} onUpload={(draft,file,signal,onIntent)=>upload(draft,file,signal,onIntent,item.id)} onAccepted={acceptedUpload}
            onCancelIntent={id=>gateway.write(`/upload-intents/${id}/abort`,{})}/></details>}
          </div>}
        </li>)}</ul>
        {manageable && sessionId && <div className={styles.tools}>
        <details><summary>{pptxEnabled?'Thêm bài giảng PDF hoặc PowerPoint':'Thêm bài giảng PDF'}</summary><LearningUploadForm actorId={actorId} draftId={`new-upload:${offeringId}:${sessionId}`} existing={false} accept={uploadAccept} pptxEnabled={pptxEnabled} disabled={busy}
          maxBytes={capabilities?.max_file_bytes||capabilities?.limits?.max_file_bytes||50*1024*1024} onUpload={upload} onAccepted={acceptedUpload}
          onCancelIntent={id=>gateway.write(`/upload-intents/${id}/abort`,{})}/><p className={styles.muted}>{pptxEnabled&&'PowerPoint được chuyển thành PDF để đọc, bản gốc được giữ riêng. '}Tệp được kiểm tra an toàn trước. Sau đó bạn xem trước rồi mới công bố cho lớp.</p></details>
        {activeSession && <details><summary>Chỉnh sửa buổi học</summary>
          <LearningMetadataForm actorId={actorId} draftId={`session:${activeSession.id}`} className={styles.stack} disabled={busy}
            initialValues={{title:activeSession.title,description:activeSession.description??"",starts_at:activeSession.starts_at?classDateTime(activeSession.starts_at,timeZone):""}}
            basis={{revision:activeSession.revision,timeZone}}
            fieldLabels={{title:'Tiêu đề buổi',description:'Mô tả buổi',starts_at:'Thời gian dự kiến'}}
            onRead={async signal=>{
              const rows=await gateway.sessions(offeringId,signal);
              if(signal.aborted||!session.canAccess.current||currentWorkspace.current.actorId!==actorId||currentWorkspace.current.offeringId!==offeringId||currentWorkspace.current.sessionId!==activeSession.id)throw new Error('Phạm vi buổi học đã thay đổi. Bản nháp vẫn được giữ.');
              const latest=rows.find(row=>row.id===activeSession.id);
              if(!latest)throw new Error('Không còn quyền đọc buổi học để đối chiếu. Bản nháp vẫn được giữ.');
              return {values:{title:latest.title,description:latest.description??'',starts_at:latest.starts_at?classDateTime(latest.starts_at,timeZone):''},basis:{revision:latest.revision,timeZone}};
            }}
            toPayload={({values,basis})=>({title:values.title.trim(),description:values.description.trim(),starts_at:values.starts_at?classDateTimeToUtc(values.starts_at,String(basis.timeZone)):null,revision:basis.revision})}
            onSave={async payload=>{
              await reviewedWrite(`/sessions/${activeSession.id}`,payload,"update_session","Cập nhật buổi học","PATCH");
              if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId){
                const rows=await gateway.sessions(offeringId);
                if(currentWorkspace.current.actorId===actorId&&currentWorkspace.current.offeringId===offeringId)setSessions(rows);
              }
            }}>{(values,change)=><>
            <label>Tiêu đề buổi<input name="title" value={values.title} onChange={event=>change("title",event.target.value)} required/></label><label>Mô tả buổi<textarea name="description" value={values.description} onChange={event=>change("description",event.target.value)}/></label><label>Thời gian dự kiến<DateInput type="datetime-local" name="starts_at" aria-describedby="learning-class-timezone" value={values.starts_at} onChange={event=>change("starts_at",event.target.value)}/></label><div className={styles.row}><button>Lưu buổi học</button></div>
          </>}</LearningMetadataForm>
        </details>}
        <details onToggle={event=>{if(event.currentTarget.open)void run(async()=>{const lists=await Promise.all(sessions.map(item=>gateway.materials(item.id)));const unique=new Map(lists.flat().map(item=>[item.id,item]));setLinkCandidates([...unique.values()].filter(item=>!materials.some(current=>current.id===item.id)));});}}><summary>Dùng lại bài giảng của buổi khác</summary><form className={styles.form} onSubmit={event=>{event.preventDefault();const id=formValue(event.currentTarget,"material_id");void run(async()=>{await reviewedWrite(`/sessions/${sessionId}/material-links`,{material_ids:[...materials.map(item=>item.id),id]},"material_links","Liên kết bài giảng vào buổi này","PUT");await reloadMaterials();});}}><label>Tài liệu trong cùng lớp<select aria-label="Tài liệu trong cùng lớp" name="material_id" required><option value="">Chọn tài liệu</option>{linkCandidates.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}</select></label><button disabled={busy||!linkCandidates.length}>Thêm vào buổi</button></form></details>
        </div>}
        </div>
        {sessionId&&has("learning.accessible_text")&&<ReadingInstructions key={`instruction:${actorId}:${sessionId}`} sessionId={sessionId} materials={materials} canManage={manageable}
          actorId={actorId || undefined} onRows={exitEnabled ? acceptInstructionRows : undefined}
          exitTickets={exitEnabled ? exitTickets : undefined} onExitTicket={exitEnabled ? selectExitTicket : undefined}
          onOpen={(id,page)=>openDocument(id,()=>openVersion(id,page,undefined,sessionId))}/>}
        {activeSession && actorId && exitEnabled && <SessionExitTickets key={`exit:${actorId}:${sessionId}`} actorId={actorId}
          sessionId={sessionId} materials={materials} instructions={instructions} zoneId={offering?.timezone || CAMPUS_TIMEZONE}
          canManage={manageable} source={exitReaderSource} refresh={exitRevision} onRows={acceptExitRows} onSelect={selectExitTicket} />}
        {activeSession && actorId && offering?.capabilities.practice && has("learning.practice") && <SessionPracticeSets key={`practice:${actorId}:${sessionId}`} actorId={actorId}
          sessionId={sessionId} materials={materials} canManage={manageable} offeringId={offering?.id} onAsk={askIn} />}
        {activeSession && offering?.capabilities.page_feedback && has("learning.page_feedback") && <SessionPageFeedback
          key={`feedback:${actorId}:${activeSession.id}`} actorId={actorId} sessionId={activeSession.id}
          startsAt={activeSession.starts_at} timeZone={timeZone} canOpen={manageable}
          onConfigure={closesAt => reviewedWrite(`/sessions/${activeSession.id}/page-feedback-window`,
            { closes_at: closesAt }, "feedback-window-open",
            `Mở báo vướng cho ${activeSession.title} đến ${classDateTimeText(closesAt, timeZone)}${zoneNote(timeZone)}`, "PUT")}
          onOpen={(versionId, page) => openDocument(versionId, () => openVersion(versionId, page, undefined, activeSession.id))}
        />}
        {activeSession && offering?.capabilities.page_explanations && has("learning.ai_explanations") && actorId && <PageExplanations
          key={`explanations:${actorId}:${activeSession.id}`} actorId={actorId} sessionId={activeSession.id} materials={materials} canManage={manageable}
          readerSource={readerId && readerSessionId === activeSession.id ? { versionId: readerId, page: readerPage } : undefined}
          onPublish={draft => reviewedWrite(`/page-explanations/${draft.id}`, { revision: draft.revision, publish: true },
            "page-explanation-update", "Công bố lời giải chung", "PATCH")}
          onOpen={(versionId, page) => openDocument(versionId, () => openVersion(versionId, page, undefined, activeSession.id))}
        />}
      </section></div>}
      </div>
      {(reader || exitTicketId) && <div className={reader && exitTicketId ? styles.exitReaderColumns : undefined}>
      {reader && <section id="learning-reader" tabIndex={-1} className={styles.reader} aria-label={t("lwx.46")}>
        <header className={styles.readerHeader}>
          <button type="button" className={styles.back} onClick={()=>turnTo(closeReader)}><ArrowLeft size={18} aria-hidden="true" /> {t("lwx.47")}</button>
          <div><h1>{reader.title}</h1><p>{t("lwx.version", { v: reader.version_no })}</p></div>
          <div className={styles.readerActions}>
          {canAsk && <button type="button" className={styles.askButton} onClick={() => bringIntoView("lecture-tutor", "lecture-tutor-question")}><Sparkles size={18} aria-hidden="true" /> {t("sta.open")}</button>}
          <IconButton label={t("lwx.49")} variant="outline" icon={<Link2 size={18} />} disabled={busy} onClick={()=>void run(async()=>{
            const note=annotations.find(item=>item.id===anchorId&&item.version_id===readerId&&item.page_no===readerPage);
            const url=new URL(linkPath({version_id:readerId!,page_no:readerPage,anchor_id:note?.id,session_id:readerSessionId}),window.location.origin);
            await navigator.clipboard.writeText(url.href);setNotice(t("lwx.48"));
          })} />
          </div>
        </header>
        <div className={styles.readerLayout}>
        <div className={styles.readerMain} id="learning-reader-page">
        {readerId && reader.capabilities.version_changes && reader.publication_state === "PUBLISHED" && actorId && <VersionChangeBanner
          key={`${actorId}:${readerId}:${readerGeneration}`} actorId={actorId} versionId={readerId}
          onOpen={(versionId, page) => openDocument(versionId, () => openVersion(versionId, page, undefined, readerSessionId))}
        />}
        {exitEnabled && exitReaderSource && exitTickets.map(ticket => ticket.state !== "SOURCE_UNAVAILABLE"
          && ticket.state !== "DRAFT" && ticket.version_id === readerId && ticket.page_no === readerPage
          && <button type="button" key={ticket.id} onClick={() => selectExitTicket(ticket.id)}>{t("lwx.ticket", { q: ticket.question })}</button>)}
        {reader.publication_state==="PUBLISHED"&&reader.current_published_version_id&&reader.current_published_version_id!==readerId&&
          <div className={styles.alert}><p role="status">{t("lwx.50")}</p><button disabled={busy} onClick={()=>turnTo(()=>openVersion(reader.current_published_version_id!,undefined,undefined,readerSessionId))}>{t("lwx.useCurrent")}</button></div>}
        {syncIssue === "conflict" && <div role="alert" className={styles.alert}><p>{t("lwx.51")}</p><button disabled={busy} onClick={()=>void run(()=>resolveReaderConflict(false))}>{t("lwx.takeOther")}</button><button disabled={busy} onClick={()=>void run(()=>resolveReaderConflict(true))}>{t("lwx.keepHere")}</button></div>}
        {syncIssue === "retry" && <div role="status" className={styles.alert}>{t("lwx.52")}<button disabled={busy} onClick={() => void flushReaderState()}>{t("lwx.53")}</button></div>}
        {has("learning.presentations") && <LearningPresentation key={`${reader.offering_id||offeringId}:${reader.version_id||reader.id}`} offeringId={reader.offering_id||offeringId} versionId={reader.version_id||reader.id} actorId={actorId} canManage={reader.capabilities.manage} pageNo={readerPage} onPresentation={setPresentation}/>}
        {actorId && readerId && (reader.capabilities.accessible_text || reader.capabilities.manage_accessible_text)
          ? <AccessibleText key={`ocr:${actorId}:${readerId}`} actorId={actorId} versionId={readerId} pageCount={reader.page_count} sourcePage={readerPage}
            canRead={!!reader.capabilities.accessible_text} canManage={!!reader.capabilities.manage_accessible_text}
            published={reader.publication_state === "PUBLISHED"} onSource={openOcrSource} confirmWrite={reviewedWrite}>
              {pdfReader}
            </AccessibleText>
          : pdfReader}
        </div>
        <aside className={styles.readerSide} aria-label={t("lwx.side")}>
        {readerId && canAsk && reader.capabilities.study_assistant && <LectureTutor key={`${actorId}:${readerId}`} actorId={actorId}
          versionId={readerId} pageNo={readerPage} capability={reader.capabilities.study_assistant} request={studyRequest} onSource={openStudySource}
          draft={studyDraft?.versionId === readerId ? studyDraft : undefined} onDraftTaken={() => setStudyDraft(undefined)} onElsewhere={askIn} />}
        {readerId && !canAsk && reader.capabilities.study_assistant && !reader.capabilities.study_assistant.settings && has("learning.study_assistant") && !reader.capabilities.explain
          && <p className={styles.muted}>{t("sta.offHere")}</p>}
        {readerId && reader.capabilities.study_assistant?.settings && has("learning.study_assistant") && reader.material_id && <LectureTutorSettings key={`study:${readerId}`} actorId={actorId}
          materialId={reader.material_id} versionId={readerId} capability={reader.capabilities.study_assistant} confirmWrite={reviewedWrite}
          onSaved={() => openVersion(readerId, readerPage, undefined, readerSessionId)} onOpenPage={page => openStudySource(page)} />}
        {readerId && reader.capabilities.page_feedback && has("learning.page_feedback") && actorId && <StudentPageFeedback
          key={`${actorId}:${readerId}:${readerGeneration}`} actorId={actorId} versionId={readerId}
          versionNumber={reader.version_no} pageNo={readerPage} sourceSessionId={readerSessionId} timeZone={timeZone}
        />}
        {readerId && reader.capabilities.idea_cards && has("learning.idea_cards") && <button type="button"
          onClick={() => beginIdea({ version_id: readerId, page_no: readerPage, anchor: { kind: "PAGE" } })}>{t("lwx.54")}</button>}
        <LearningDiscussion key={reader.version_id||reader.id} versionId={reader.version_id||reader.id} renditionId={reader.rendition_id} selection={selection} pageNo={readerPage} onClearSelection={()=>setSelection(null)} canManage={reader.capabilities.manage} closed={offering?.status==="ARCHIVED"} canShareNotes={reader.publication_state === "PUBLISHED"} actorId={actorId} onSource={page=>void run(async()=>{await openVersion(reader.version_id||reader.id,page,undefined,readerSessionId);document.getElementById("learning-reader")?.focus();})} onAnnotationsChange={setAnnotations}/>
        {!reader.capabilities.study_assistant?.available && reader.capabilities.explain===true && <LearningExplanation actorId={actorId} versionId={reader.version_id||reader.id} selection={selection} available onSource={(id,page)=>openDocument(id,()=>openVersion(id,page))}/>}
        </aside>
        </div>
      </section>}
      {exitTicketId && <ExitTicketDetail key={`${actorId}:${exitTicketId}`} actorId={actorId} ticketId={exitTicketId}
        staff={exitStaff} canManage={manageable} materials={materials} instructions={instructions}
        zoneId={offering?.timezone || CAMPUS_TIMEZONE} readerSource={exitReaderSource}
        onClose={closeExitTicket} onOpen={openExitSource} onChange={() => setExitRevision(current => current + 1)}
        confirmWrite={reviewedWrite} />}
      </div>}
      {actorId && capabilities?.idea_cards === true && has("learning.idea_cards") && <div hidden={!!exitTicketId && !reader}><IdeaCards
        key={`ideas:${actorId}`} actorId={actorId} offered={offerings.some(row => row.capabilities.idea_cards)} canCreate={role === "student" || offering?.member_role === "STUDENT"} sourceRequest={ideaDraftRequest}
        onOpen={source => source.offering_id === offeringId ? openDocument(source.version_id, () => openIdeaSource(source)) : turnTo(() => openIdeaSource(source))}
        onShare={(cardId, revision, recipientIds) => reviewedWrite(`/me/idea-cards/${cardId}/shares`,
          { revision, recipient_ids: recipientIds }, "idea-share-create", t("lwx.shareIdea"))}
      /></div>}
    </>}
    <AccessibleDialog open={!!preview} onClose={()=>setPreview(null)} preventClose={busy} labelledBy="learning-publication-title" className={`campus-sheet ${styles.dialog}`}>
      <h2 id="learning-publication-title">{t("lwx.57")} {preview?.action === "retract" ? "thu hồi" : preview?.action === "cancel-publication" ? "hủy lịch công bố" : "công bố"} học liệu</h2>
      <dl><div><dt>Tài liệu</dt><dd>{preview?.context.materialTitle} · Phiên bản {preview?.context.versionNo}</dd></div>
        <div><dt>Buổi</dt><dd>{preview?.context.sessionTitle}</dd></div><div><dt>Lớp</dt><dd>{preview?.context.offeringTitle}</dd></div></dl>
      <p>{preview?.action === "retract" ? "Sinh viên sẽ không mở được phiên bản này qua cả liên kết cũ sau khi thu hồi."
        : preview?.action === "cancel-publication" ? "Phiên bản sẽ trở về bản nháp và lịch công bố được hủy."
        : preview?.scheduledAt ? `Tài liệu sẽ được công bố lúc ${classDateTimeText(preview.scheduledAt, preview.context.timeZone)}${zoneNote(preview.context.timeZone)}.`
        : "Sinh viên của lớp sẽ được mở phiên bản này ngay sau khi công bố."}</p>
      {preview?.preview.change_set && <ChangeDetails change={preview.preview.change_set} />}
      {preview?.action === "retract" && preview.preview.retraction?.is_current && <label>
        Sau khi thu hồi, lớp dùng bản nào
        <select value={preview.replacementId ?? ""} disabled={busy} onChange={event => {
          const replacement = event.target.value || undefined;
          void run(() => publishPreview(preview.versionId, "retract", undefined, replacement));
        }}>
          <option value="">Tạm thời không có bản nào</option>
          {preview.preview.retraction.candidates.map(candidate => (
            <option key={candidate.id} value={candidate.id}>Phiên bản {candidate.version_no} đã công bố</option>
          ))}
        </select>
      </label>}
      <label className="campus-check"><input type="checkbox" checked={confirmed} disabled={busy} onChange={event=>setConfirmed(event.target.checked)}/><span>Tôi đã kiểm tra lớp, tài liệu và tác động của thao tác.</span></label>
      <div className="campus-sheet-foot"><button className="fluent-btn-secondary" disabled={busy} onClick={()=>setPreview(null)}>{t("lwx.56")}</button><button className="fluent-btn-primary" disabled={busy||!confirmed} onClick={()=>void run(applyPublication)}>{t("lwx.57")}</button></div>
    </AccessibleDialog>
    <AccessibleDialog open={!!management} onClose={cancelManagement} preventClose={managementSubmitting} labelledBy="learning-management-title" className={`campus-sheet ${styles.dialog}`}>
      <h2 id="learning-management-title">{management?.title}</h2>{management?.context.offering && <p>Lớp {management.context.offering}{management.context.session&&`, buổi ${management.context.session}`}.</p>}
      {management?.preview.page_explanation ? <div>
        <p>{t(explanationLabels[management.preview.page_explanation.category])} · Trang {management.preview.page_explanation.page_no}</p>
        <p style={{ whiteSpace: "pre-wrap" }}>{management.preview.page_explanation.body}</p>
        <p>Lời giải này sẽ hiển thị cho thành viên còn quyền đọc tài liệu trong buổi.</p>
      </div> : management?.preview.change_set ? <ChangeDetails change={management.preview.change_set} />
      : management?.preview.exit_ticket ? <ExitTicketPreviewDetails preview={management.preview.exit_ticket} />
      : management?.preview.exit_review ? <div>
        <p>Lời giải sẽ hiển thị cho thành viên còn quyền đọc phiếu.</p>
        <p className={styles.exitAnswer}>{management.preview.exit_review.explanation}</p>
      </div> : management?.preview.idea_share ? <IdeaShareSummary value={management.preview.idea_share} />
      : management?.preview.ocr_release ? <OcrReleasePreview value={management.preview.ocr_release} />
      : management?.preview.study_assistant ? <StudySettingsPreview value={management.preview.study_assistant} /> : <>
        <dl>{Object.entries(management?.payload || {}).filter(([key])=>key!=="revision").map(([key,value])=><div key={key}><dt>{fieldLabels[key] || "Thông tin"}</dt><dd>{Array.isArray(value) ? orderText(value) : catalogs.terms.concat(catalogs.courses,catalogs.actors).find(item=>[item.id,item.subject_id,item.user_id].includes(String(value))) ? label(catalogs.terms.concat(catalogs.courses,catalogs.actors).find(item=>[item.id,item.subject_id,item.user_id].includes(String(value)))!) : (typeof value==="string"&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}.*Z$/.test(value)?`${classDateTimeText(value,timeZone)}${zoneNote(timeZone)}`:valueLabels[String(value)] ?? String(value ?? "Không đặt"))}</dd></div>)}</dl>
        <p>{({
          create_term:'Bản ghi mới chưa được tạo. Kiểm tra thông tin trước khi xác nhận.',
          create_course:'Bản ghi mới chưa được tạo. Kiểm tra thông tin trước khi xác nhận.',
          create_offering:'Bản ghi mới chưa được tạo. Kiểm tra thông tin trước khi xác nhận.',
          update_session:'Cập nhật tiêu đề, mô tả hoặc thời gian buổi học theo thông tin đã xem trước.',
          order_sessions:'Cập nhật thứ tự buổi học trong lớp. Nội dung và lịch sử buổi học được giữ lại.',
          material_links:'Cập nhật danh sách hoặc thứ tự bài giảng được liên kết với buổi học này.',
          add_member:'Phân công tài khoản đã chọn vào lớp theo vai trò đã xem trước.',
          update_member:'Thay đổi trạng thái phân công có thể thay đổi quyền truy cập lớp của thành viên này.',
          archive_offering:'Lưu trữ lớp học phần có thể làm thay đổi quyền truy cập lớp. Nội dung và lịch sử được giữ lại.',
          restore_offering:'Giảng viên lại thêm được học liệu, sinh viên lại hỏi và làm bài được trong lớp này.',
          hide_material:'Cập nhật thông tin và trạng thái hiển thị bài giảng. Ẩn bài có thể làm sinh viên không mở được tài liệu.',
        } as Record<string,string>)[management?.action??'']??'Kiểm tra nội dung, phạm vi và tác động của thao tác trước khi xác nhận.'}</p>
      </>}
      <label className="campus-check"><input type="checkbox" checked={managementConfirmed} onChange={event=>setManagementConfirmed(event.target.checked)}/><span>Tôi đã kiểm tra thông tin và tác động.</span></label>
      <div className="campus-sheet-foot"><button className="fluent-btn-secondary" disabled={managementSubmitting} onClick={cancelManagement}>{t("lwx.56")}</button><button className="fluent-btn-primary" disabled={managementSubmitting||!managementConfirmed} onClick={()=>void confirmManagement()}>{management?.title.split(": ")[0]}</button></div>
    </AccessibleDialog>
  </div></AppShell></PreservedActivity></>;
}
