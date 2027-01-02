"use client";
import { RefreshCw } from "lucide-react";
import { IconButton } from "@/components/shared/IconButton";
import { useEffect,useMemo,useRef,useState } from "react";
import { LearningGateway } from "../../lib/data/api/learning-gateway";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/learning";
import { whenText } from "@/lib/vn-date";
import styles from "./learning.module.css";
type EventType = "MATERIAL_PUBLISHED" | "QUESTION_CREATED" | "QUESTION_REPLIED" | "QUESTION_SCOPE_CHANGED" | "REPLY_ENDORSED" | "PAGE_EXPLANATION_PUBLISHED" | "EXIT_TICKET_UPDATED" | "MATERIAL_QUARANTINED" | "QUESTION_REMOVED" | "REPLY_REMOVED";
const FIRST = 6;
export interface LearningUpdate {id:string;title:string;version_id:string;material_id:string;offering_id?:string;session_id?:string|null;read_at:string|null;created_at:string;revision:number;event_type?:EventType;question_id?:string;page_no?:number;exit_ticket_id?:string;reason?:string}
export function LearningNotifications({onOpen,actorId,classNames={}}:{onOpen:(update:LearningUpdate)=>void;actorId?:string;classNames?:Record<string,string>}){
  const t=useT();
  const api=useMemo(()=>new LearningGateway(undefined,actorId),[actorId]);
  const [items,setItems]=useState<LearningUpdate[]>([]),[error,setError]=useState("");
  const [loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[all,setAll]=useState(false),[read,setRead]=useState(false);
  const latest=useRef(onOpen);latest.current=onOpen; // what is open may have changed while the notice was being marked as read
  const mounted=useRef(false),opening=useRef(false),request=useRef<AbortController|null>(null);
  async function reload(){
    if(!mounted.current)return;
    request.current?.abort();
    const controller=new AbortController();request.current=controller;setLoading(true);
    try{
      const rows=await api.list<LearningUpdate>("/me/notifications",controller.signal);
      if(mounted.current&&request.current===controller&&!controller.signal.aborted){setItems(rows);setError("");}
    }catch(e){
      if(mounted.current&&request.current===controller&&!controller.signal.aborted)setError(e instanceof Error?e.message:t("lnx.reloadError"));
    }finally{
      if(mounted.current&&request.current===controller){setLoading(false);setRead(true);}
    }
  }
  useEffect(()=>{
    mounted.current=true;void reload();
    const interval=setInterval(()=>void reload(),30000);
    return()=>{mounted.current=false;request.current?.abort();request.current=null;clearInterval(interval);};
  },[api]);
  async function open(update:LearningUpdate){
    if(opening.current)return;
    opening.current=true;setBusy(true);setError("");
    try{
      if(!update.read_at)await api.write(`/me/notifications/${update.id}`,{read_at:new Date().toISOString(),revision:update.revision},"PATCH");
      if(!mounted.current)return;
      await reload();
      if(mounted.current)latest.current(update);
    }catch(e){
      if(mounted.current)setError(e instanceof Error?e.message:t("lnx.openError"));
    }finally{
      opening.current=false;if(mounted.current)setBusy(false);
    }
  }
  const unread=items.filter(item=>!item.read_at).length;
  // The first answer decides whether there is a row at all; its place is held until then.
  if(!items.length&&!error&&!read)return <i className={`campus-skeleton ${styles.updatesWait}`} aria-hidden="true" />;
  // Nothing new and nothing wrong: no empty row on the page.
  if(!items.length&&!error)return null;
  return <details className={styles.panel} aria-busy={loading||busy}><summary><span>{t("lnx.title")}{unread>0&&<> <small className="campus-count">{t("lnx.unread",{n:unread})}</small></>}</span></summary>
    <div className={styles.stack}>
      {error&&<div className={styles.row}><p role="alert">{error}</p><IconButton label={t("lnx.reload")} variant="outline" disabled={busy} onClick={()=>void reload()} icon={<RefreshCw size={18} />} /></div>}
      <ul className="campus-entries">{(all?items:items.slice(0,FIRST)).map(item=><li key={item.id} className="campus-entry" data-muted={item.read_at?true:undefined}>
        <span className="campus-entry-what"><strong>{item.title}</strong>
          <span>{t(`lnx.${item.event_type||"MATERIAL_PUBLISHED"}`)}{item.page_no && item.event_type !== "PAGE_EXPLANATION_PUBLISHED" && item.event_type !== "EXIT_TICKET_UPDATED" && ` · ${t("lnx.page",{p:item.page_no})}`}{item.reason && ` · ${t("lnx.reason",{r:item.reason})}`}</span>
          <small>{item.offering_id&&classNames[item.offering_id]&&`${classNames[item.offering_id]} · `}{whenText(item.created_at,t)}{item.read_at&&` · ${t("lnx.seen")}`}</small></span>
        <button disabled={busy} onClick={()=>void open(item)}>{t(item.event_type === "EXIT_TICKET_UPDATED" ? "lnx.openTicket" : item.event_type === "PAGE_EXPLANATION_PUBLISHED" ? "lnx.openExplanation" : item.question_id&&item.event_type!=="QUESTION_REMOVED"&&item.event_type!=="REPLY_REMOVED"?"lnx.openQuestion":"lnx.openLecture")}</button>
      </li>)}</ul>
      {!all&&items.length>FIRST&&<button onClick={()=>setAll(true)}>{t("lnx.more",{n:items.length-FIRST})}</button>}
    </div>
  </details>;
}
