"use client";

import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/learning";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { AccessibleDialog } from "../../components/shared/AccessibleDialog";
import { LearningGateway, type LearningPreview } from "../../lib/data/api/learning-gateway";
import type { ReaderAnchor, ReaderAnnotation, ReaderSelection } from "./reader/LearningPdfReader";
import styles from "./learning.module.css";
import { IconButton } from "../../components/shared/IconButton";
import { Pencil, Share2, RefreshCw, ArrowUpRight, Lock, BadgeCheck, Send, Trash2 } from "lucide-react";
import { useActorRouteState, useTabDraftOwner } from "../chat/draft-store";
import { useFeatureSwitch } from "@/lib/features";
import { wordOn } from "@/lib/mutation-feedback";
import { useSaveOver } from "@/lib/one-key";

type Note = ReaderAnnotation & { body: string; revision: number; status: string };
type Scope = "CLASS" | "PRIVATE_TO_INSTRUCTORS";
type Reply = { id: string; body: string; author_name: string; author_id?: string; revision: number; endorsed: boolean; visibility?: Scope };
type Question = { id: string; page_no: number; body: string; author_name: string; author_id: string; visibility: Scope; replies: Reply[]; revision: number };
type ScopeChange = { to: Scope; body: string; page_no: number; version_id: string; anchor: ReaderAnchor };
/** A question or a reply about to go: `own` when the reader wrote it, else a lecturer is taking it down and may say why. */
type Removal = { path: string; kind: "question" | "reply" | "note"; revision: number; body: string; own: boolean };
type SharingPreview = LearningPreview & { sharing: ScopeChange };
const message = (e: unknown, t: (key: MessageKey) => string) => e instanceof Error ? e.message : t("ldx.1");
type TextDraft = { text: string };
type NoteEditor = { active: Note | null; drafts: Record<string, TextDraft> };
type QuestionDraft = { text: string; visibility: Scope };
type PendingWrite = { fingerprint: string; key: string };
const emptyQuestion: QuestionDraft = { text: "", visibility: "PRIVATE_TO_INSTRUCTORS" };

export function LearningDiscussion({ versionId, renditionId, selection: chosen, pageNo, onClearSelection, canManage, closed = false, actorId, canShareNotes, onSource, onAnnotationsChange }: {
  versionId: string; renditionId?: string | null; selection: ReaderSelection | null; canManage: boolean;
  /** An archived class: what was said stays readable, nothing new is asked or answered. */
  closed?: boolean;
  /** The page being read. With nothing selected, a note or a question belongs to this whole page. */
  pageNo?: number; onClearSelection?: () => void;
  actorId?: string;
  canShareNotes?: boolean;
  onSource?: (page: number) => void;
  onAnnotationsChange: (notes: ReaderAnnotation[]) => void;
}) {
  const t = useT();
  const picked = chosen?.version_id === versionId ? chosen : null;
  const selection: ReaderSelection | null = picked ?? (pageNo ? { version_id: versionId, page_no: pageNo, anchor: { kind: "PAGE" } } : chosen);
  const api = useMemo(() => new LearningGateway(undefined, actorId), [actorId]);
  const owner = useTabDraftOwner();
  const draftKey = JSON.stringify(["learning-discussion", actorId, versionId, renditionId || null]);
  const [notes,setNotes]=useState<Note[]>([]),[questions,setQuestions]=useState<Question[]>([]);
  const [error,setError]=useActorRouteState(owner.scope,draftKey+":error","");
  const [notice,setNotice]=useActorRouteState(owner.scope,draftKey+":notice","");
  const [busy,setBusy]=useActorRouteState(owner.scope,draftKey+":busy",false);
  const [editor,setEditor]=useActorRouteState<NoteEditor>(owner.scope,draftKey+":notes",()=>({active:null,drafts:{}}));
  const editing = editor.active;
  const noteKey = editing?.id || "new";
  const setEditing = (note: Note | null) => setEditor(old => ({ ...old, active: note }));
  const [questionDraft,setQuestionDraft]=useActorRouteState<QuestionDraft>(owner.scope,draftKey+":question",emptyQuestion);
  const [replyDrafts,setReplyDrafts]=useActorRouteState<Record<string,TextDraft>>(owner.scope,draftKey+":replies",()=>({}));
  const [sharing,setSharing]=useActorRouteState<{id:string; revision:number; preview:SharingPreview; kind:"note"|"question"}|null>(owner.scope,draftKey+":sharing",null);
  const [confirmed,setConfirmed]=useActorRouteState(owner.scope,draftKey+":confirmed",false);
  const [removal,setRemoval]=useState<Removal|null>(null),[reason,setReason]=useState("");
  // Notes stay when the class questions are switched off.
  const asking = useFeatureSwitch()("learning.discussion");
  const [chosenTab,setTab]=useActorRouteState<"notes"|"questions">(owner.scope,draftKey+":tab","notes");
  const tab = asking ? chosenTab : "notes";
  const [readRevision,setReadRevision]=useActorRouteState(owner.scope,draftKey+":revision",0);
  const [writeKeys,setWriteKeys]=useActorRouteState<Record<string,PendingWrite>>(owner.scope,draftKey+":write-keys",()=>({}));
  const scopeKey=`${actorId || ""}:${versionId}`;
  const currentVersion=useRef(scopeKey);currentVersion.current=scopeKey;
  const mounted=useRef(true);
  const saveOver=useSaveOver<Note>();
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  async function load(signal?: AbortSignal) {
    const [items,threads]=await Promise.all([api.list<Note>(`/me/annotations?version_id=${versionId}`,signal),asking?api.list<Question>(`/versions/${versionId}/questions`,signal):[]]);
    if(!signal?.aborted&&currentVersion.current===scopeKey) {setNotes(items);setQuestions(threads);onAnnotationsChange(items.filter(item=>item.status!=="ARCHIVED"));}
    return [...items.filter(item=>item.status!=="ARCHIVED"),...threads,...threads.flatMap(thread=>thread.replies)].map(one=>one.id);
  }
  const lastScope = useRef(`${actorId || ""}:${versionId}`);
  /** The bell names a question: show that one, or say that it was withdrawn, once for each visit. */
  const shownQuestion = useRef("");
  function showNamedQuestion(found: string[]) {
    const address = new URLSearchParams(window.location.search), id = address.get("question_id");
    if (!asking || !id || address.get("version_id") !== versionId || shownQuestion.current === id) return;
    shownQuestion.current = id;
    setTab("questions");
    if (!found.includes(id)) setNotice(t("ldx.goneQuestion"));
    requestAnimationFrame(() => document.getElementById(found.includes(id) ? `question-${id}` : "learning-discussion")?.scrollIntoView?.({ block: "center" }));
  }
  async function writeDraft(path: string, payload: unknown, method = "POST") {
    const fingerprint = JSON.stringify([path, method, payload]);
    const previous = writeKeys[path];
    const pending = previous?.fingerprint === fingerprint ? previous : { fingerprint, key: crypto.randomUUID() };
    setWriteKeys(current => ({ ...current, [path]: pending }));
    const value = await api.write(path, payload, method, pending.key);
    setWriteKeys(current => { if (current[path] !== pending) return current; const { [path]: saved, ...remaining } = current; return remaining; });
    return value;
  }
  useEffect(()=>{const controller=new AbortController();const scope=`${actorId || ""}:${versionId}`;if(lastScope.current!==scope){setNotes([]);setQuestions([]);if(!owner.enabled||!owner.scope){setEditor({active:null,drafts:{}});setQuestionDraft(emptyQuestion);setReplyDrafts({});setSharing(null);setConfirmed(false);setError("");}lastScope.current=scope;}void load(controller.signal).then(found=>{if(!controller.signal.aborted)showNamedQuestion(found);}).catch(e=>{if(!controller.signal.aborted)setError(message(e, t));});return()=>controller.abort();},[actorId,versionId,readRevision]);
  async function run(work:()=>Promise<void>) {if(busy)return;setBusy(true);setError("");setNotice("");try{await work();if(mounted.current&&currentVersion.current===scopeKey)await load();}catch(e){setError(message(e, t));}finally{setBusy(false);if(!mounted.current||currentVersion.current!==scopeKey)setReadRevision(value=>value+1);}}
  function saveNote(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();const form=event.currentTarget;const body=String(new FormData(form).get("body")||"").trim();
    const submitted = editor.drafts[noteKey];
    if(!editing&&(!selection||selection.version_id!==versionId)){setError(t("ldx.2"));return;}
    void run(async()=>{if(editing)await saveOver(editing.id,body,before=>api.write<Note>(`/me/annotations/${editing.id}`,{body,revision:(before??editing).revision},"PATCH"));else await writeDraft("/me/annotations",{version_id:versionId,...(renditionId?{rendition_id:renditionId}:{}),page_no:selection!.page_no,anchor:selection!.anchor,body});setEditor(current=>{if(current.drafts[noteKey]!==submitted)return current;const {[noteKey]:saved,...remaining}=current.drafts;return {active:current.active===editing?null:current.active,drafts:remaining};});setNotice(t("ldx.46"));});
  }
  function ask(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();const form=event.currentTarget;const data=new FormData(form);
    if(!selection||selection.version_id!==versionId){setError(t("ldx.3"));return;}
    const submitted=questionDraft;
    void run(async()=>{await writeDraft(`/versions/${versionId}/questions`,{...(renditionId?{rendition_id:renditionId}:{}),page_no:selection.page_no,anchor:selection.anchor,body:String(data.get("body")||"").trim(),visibility:String(data.get("visibility")||"PRIVATE_TO_INSTRUCTORS")});setQuestionDraft(current=>current===submitted?emptyQuestion:current);setNotice(t("ldx.47"));});
  }
  async function previewSharing(question:Question) {
    const visibility:Scope=question.visibility==="CLASS"?"PRIVATE_TO_INSTRUCTORS":"CLASS";
    const preview=await api.write<SharingPreview>("/action-previews",{action:"question-update",target_id:question.id,payload:{visibility,revision:question.revision}});
    if(currentVersion.current!==scopeKey)return;
    if(preview.sharing?.version_id!==versionId||preview.sharing.to!==visibility)throw new Error(t("ldx.4"));
    setConfirmed(false);
    setSharing({id:question.id,revision:question.revision,preview,kind:"question"});
  }
  async function previewNoteSharing(note: Note) {
    const preview = await api.write<SharingPreview>("/action-previews", {
      action: "annotation-share", target_id: note.id, payload: { revision: note.revision },
    });
    if (currentVersion.current !== scopeKey) return;
    if (preview.sharing?.version_id !== versionId || preview.sharing.to !== "PRIVATE_TO_INSTRUCTORS") {
      throw new Error(t("ldx.4"));
    }
    setConfirmed(false);
    setSharing({id:note.id,revision:note.revision,preview,kind:"note"});
  }
  async function applySharing() {
    if(!sharing||!confirmed)return;
    const {id,revision,preview,kind}=sharing;
    setSharing(null);
    setConfirmed(false);
    if (kind === "note") {
      await api.write(`/me/annotations/${id}/share`, {revision,preview_id:preview.preview_id,confirmation_token:preview.confirmation_token},
        "POST", `learning-note:${preview.preview_id}`);
      setNotice(t("ldx.5"));
      return;
    }
    await api.write(`/questions/${id}`,{visibility:preview.sharing.to,revision,preview_id:preview.preview_id,confirmation_token:preview.confirmation_token},"PATCH",`learning-question:${preview.preview_id}`);
    setNotice(preview.sharing.to==="CLASS"?t("ldx.6"):t("ldx.7"));
  }
  function askRemoval(next: Removal) { setReason(""); setRemoval(next); }
  async function remove() {
    if (!removal) return;
    const { path, kind, revision, own } = removal, why = reason.trim();
    setRemoval(null);
    const id = path.split("/").pop()!, tell = wordOn(id);
    try {
      try { await api.write(path, { status: "ARCHIVED", revision, ...(!own && why ? { reason: why } : {}) }, "PATCH"); }
      catch (refused) { if ((await load()).includes(id)) throw refused; } // gone already, by an earlier try or in another window: done all the same
    } catch (refused) { tell(false); throw refused; }
    tell(true);
    setNotice(t(kind === "note" ? "ldx.deletedNote" : own ? kind === "question" ? "ldx.withdrawnQuestion" : "ldx.withdrawnReply" : kind === "question" ? "ldx.removedQuestion" : "ldx.removedReply"));
  }
  /** The person who wrote it, or a lecturer of the class. */
  const mayRemove = (author?: string) => canManage || (!!actorId && actorId === author);
  if (owner.enabled && !owner.scope) return <p role="status">{t("ldx.8")}</p>;
  const liveNotes = notes.filter(note => note.status !== "ARCHIVED");
  return <section id="learning-discussion" className={`${styles.panel} ${styles.stack}`} aria-label={t("ldx.9")}>
    <div className={styles.row}>
      <h2 className="sr-only">{t("ldx.10")}</h2>
      <div className="campus-segments" role="group" aria-label={t("ldx.10")}>
        <button type="button" aria-pressed={tab==="notes"} onClick={()=>setTab("notes")}>{t("ldx.56")}{liveNotes.length>0&&<small>{liveNotes.length}</small>}</button>
        {asking&&<button type="button" aria-pressed={tab==="questions"} onClick={()=>setTab("questions")}>{t("ldx.57")}{questions.length>0&&<small>{questions.length}</small>}</button>}
      </div>
      <IconButton label={t("ldx.11")} icon={<RefreshCw size={18} />} disabled={busy} onClick={()=>void run(async()=>{})} />
    </div>
    {error&&<p role="alert">{error}</p>}{notice&&<p role="status" className={`${styles.alert} ${styles.done}`}>{notice}</p>}
    <p className={styles.where} data-chosen={picked&&picked.anchor.kind!=="PAGE"?true:undefined}>
      {selection?picked&&picked.anchor.kind!=="PAGE"?t("ldx.48", { p: selection.page_no }):t("ldx.58", { p: selection.page_no }):t("ldx.12")}
      {picked&&onClearSelection&&<button type="button" className="campus-text-button" onClick={onClearSelection}>{t("ldx.59")}</button>}
    </p>
    <section className={styles.stack} hidden={tab!=="notes"} aria-label={t("ldx.13")}>
      <form className={styles.stack} key={editing?.id||"new-note"} onSubmit={saveNote}><label>{editing?t("ldx.15"):t("ldx.16")}<textarea name="body" placeholder={t("ldx.60")} value={editor.drafts[noteKey]?.text??editing?.body??""} onChange={event=>{const text=event.target.value;setEditor(current=>({...current,drafts:{...current.drafts,[noteKey]:{text}}}));}} required maxLength={5000}/></label>
        <p className={styles.muted}>{t("ldx.14")}</p>
        <div className={styles.row}><button disabled={busy||(!selection&&!editing)}>{t("ldx.17")}</button>{editing&&<button type="button" onClick={()=>setEditing(null)}>{t("ldx.18")}</button>}</div></form>
      {liveNotes.length>0&&<ul className={styles.list}>{liveNotes.map(note=><li key={note.id} className={styles.material}><div className={styles.row}><strong>{t("ldx.53", { p: note.page_no })}</strong></div><p style={{whiteSpace:"pre-wrap"}}>{note.body}</p><div className="campus-icon-actions"><IconButton label={t("ldx.15")} icon={<Pencil size={16} />} disabled={busy} onClick={()=>setEditing(note)} /><IconButton label={t("ldx.20")} icon={<Trash2 size={16} />} disabled={busy} onClick={()=>askRemoval({path:`/me/annotations/${note.id}`,kind:"note",revision:note.revision,body:note.body,own:true})} />{canShareNotes && !closed && <IconButton label={t("ldx.21")} icon={<Share2 size={16} />} disabled={busy} onClick={()=>void run(()=>previewNoteSharing(note))} />}</div></li>)}</ul>}
    </section>
    <section className={styles.stack} hidden={tab!=="questions"} aria-label={t("ldx.57")}>
    {closed?<p className={styles.muted}>{t("ldx.closed")}</p>:<details open={!questions.length||!!questionDraft.text||undefined}><summary>{t("ldx.22")}</summary><form className={styles.stack} onSubmit={ask}><label>{t("ldx.23")}<textarea name="body" value={questionDraft.text} onChange={event=>{const text=event.target.value;setQuestionDraft(current=>({...current,text}));}} required maxLength={5000}/></label><label>{t("ldx.24")}<select aria-label={t("ldx.24")} name="visibility" value={questionDraft.visibility} onChange={event=>{const visibility=event.target.value as Scope;setQuestionDraft(current=>({...current,visibility}));}}><option value="PRIVATE_TO_INSTRUCTORS">{t("ldx.25")}</option><option value="CLASS">{t("ldx.26")}</option></select></label><div className={styles.row}><button disabled={busy||!selection}>{t("ldx.27")}</button></div></form></details>}
    {!questions.length&&<p className={styles.muted}>{t("ldx.28")}</p>}
    <ul className={styles.list}>{questions.map(question=><li id={`question-${question.id}`} className={styles.material} key={question.id}>
      <div className={styles.row}><span className={styles.asker}><h3>{t("ldx.53", { p: question.page_no })} · {question.author_name||t("ldx.29")}</h3>
      <small>{question.visibility==="CLASS"?t("ldx.30"):t("ldx.31")}</small></span>
        {onSource&&<IconButton label={t("ldx.54", { p: question.page_no })} icon={<ArrowUpRight size={16} />} disabled={busy} onClick={()=>onSource(question.page_no)} />}
        {actorId&&actorId===question.author_id&&!closed&&<IconButton label={question.visibility==="CLASS"?t("ldx.32"):t("ldx.33")} icon={question.visibility==="CLASS"?<Lock size={16} />:<Share2 size={16} />} disabled={busy} onClick={()=>void run(()=>previewSharing(question))} />}
        {mayRemove(question.author_id)&&<IconButton label={t(actorId===question.author_id?"ldx.withdrawQuestion":"ldx.removeQuestion")} icon={<Trash2 size={16} />} disabled={busy}
          onClick={()=>askRemoval({path:`/questions/${question.id}`,kind:"question",revision:question.revision,body:question.body,own:actorId===question.author_id})} />}
      </div>
      <p style={{whiteSpace:"pre-wrap"}}>{question.body}</p>
      {question.replies?.length>0&&<ul className={styles.thread}>{question.replies.map(reply=><li key={reply.id}>
        <strong>{reply.author_name||t("ldx.29")}</strong>
        {reply.visibility==="PRIVATE_TO_INSTRUCTORS"&&question.visibility==="CLASS"&&<span> {t("ldx.34")}</span>}
        {reply.endorsed&&<span> {t("ldx.35")}</span>}
        <p style={{whiteSpace:"pre-wrap"}}>{reply.body}</p>
        <div className="campus-icon-actions">{canManage&&!closed&&!reply.endorsed&&<IconButton label={t("ldx.36")} icon={<BadgeCheck size={16} />} showLabel variant="outline" disabled={busy} onClick={()=>void run(async()=>{await api.write(`/replies/${reply.id}/endorse`,{});})} />}
        {mayRemove(reply.author_id)&&<IconButton label={t(actorId===reply.author_id?"ldx.withdrawReply":"ldx.removeReply")} icon={<Trash2 size={16} />} disabled={busy}
          onClick={()=>askRemoval({path:`/replies/${reply.id}`,kind:"reply",revision:reply.revision,body:reply.body,own:actorId===reply.author_id})} />}</div>
      </li>)}</ul>}
      {!closed&&<details open={!!replyDrafts[question.id]?.text||undefined}><summary>{t("ldx.61")}</summary>
      <form className={styles.stack} onSubmit={event=>{
        event.preventDefault();const form=event.currentTarget;const body=String(new FormData(form).get("body")||"").trim();
        const submitted=replyDrafts[question.id];
        void run(async()=>{await writeDraft(`/questions/${question.id}/replies`,{body,question_revision:question.revision});setReplyDrafts(current=>current[question.id]===submitted?{...current,[question.id]:{text:""}}:current);});
      }}>
        <label>{t("ldx.37")}<textarea name="body" value={replyDrafts[question.id]?.text??""} onChange={event=>{const text=event.target.value;setReplyDrafts(current=>({...current,[question.id]:{text}}));}} required maxLength={5000}/></label>
        <p className={styles.muted}>{question.visibility==="CLASS"?t("ldx.38"):t("ldx.39")}</p>
        <IconButton label={t("ldx.40")} icon={<Send size={16} />} showLabel variant="primary" type="submit" disabled={busy} />
      </form>
      </details>}
    </li>)}</ul>
    </section>
    <AccessibleDialog open={!!sharing} onClose={()=>setSharing(null)} preventClose={busy} labelledBy="learning-question-sharing-title" className={`campus-sheet ${styles.dialog}`}>
      <h2 id="learning-question-sharing-title">{sharing?.kind === "note" ? t("ldx.41") : t("ldx.42")}</h2>
      {sharing&&<>
        <p>{t("ldx.53", { p: sharing.preview.sharing.page_no })} · {sharing.kind === "note" ? t("ldx.43") : sharing.preview.sharing.to==="CLASS"?t("ldx.49"):t("ldx.50")}</p>
        <blockquote style={{whiteSpace:"pre-wrap"}}>{sharing.preview.sharing.body}</blockquote>
        {sharing.preview.sharing.anchor.text_quote?.exact&&<p>{t("ldx.55", { q: sharing.preview.sharing.anchor.text_quote.exact })}</p>}
        <label className="campus-check"><input type="checkbox" checked={confirmed} onChange={event=>setConfirmed(event.target.checked)}/><span>{t("ldx.44")}</span></label>
        <div className="campus-sheet-foot"><button className="fluent-btn-secondary" disabled={busy} onClick={()=>setSharing(null)}>{t("ldx.45")}</button><button className="fluent-btn-primary" disabled={busy||!confirmed} onClick={()=>void run(applySharing)}>{sharing.kind === "note" ? t("ldx.51") : t("ldx.52")}</button></div>
      </>}
    </AccessibleDialog>
    <AccessibleDialog open={!!removal} onClose={()=>setRemoval(null)} preventClose={busy} closeOnBackdrop={!reason.trim()} labelledBy="learning-removal-title" className={`campus-sheet ${styles.dialog}`}>
      <h2 id="learning-removal-title">{removal&&t(removal.kind==="note"?"ldx.20":removal.own?removal.kind==="question"?"ldx.withdrawQuestion":"ldx.withdrawReply":removal.kind==="question"?"ldx.removeQuestion":"ldx.removeReply")}</h2>
      {removal&&<>
        <p>{t(removal.kind==="note"?"ldx.removalNote":removal.kind==="question"?"ldx.removalQuestion":"ldx.removalReply")}</p>
        <blockquote style={{whiteSpace:"pre-wrap"}}>{removal.body}</blockquote>
        {!removal.own&&<label>{t("ldx.removalReason")}<textarea value={reason} maxLength={500} onChange={event=>setReason(event.target.value)}/></label>}
        <div className="campus-sheet-foot"><button className="fluent-btn-secondary" disabled={busy} onClick={()=>setRemoval(null)}>{t("ldx.45")}</button><button className="fluent-btn-primary" disabled={busy} onClick={()=>void run(remove)}>{t(removal.kind==="note"?"ldx.delete":removal.own?"ldx.withdraw":"ldx.remove")}</button></div>
      </>}
    </AccessibleDialog>
  </section>;
}
