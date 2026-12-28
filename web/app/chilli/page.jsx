"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { SessionProvider, useSession } from "@/lib/session";
import { languages, translator, fields, answers, views } from "./words.mjs";
import { Viewer, Result, prepare } from "./viewer";
import { BlindReview, Research } from "./review";
import "./pilot.css";

export default function Page() {
  return <SessionProvider><Pilot/></SessionProvider>;
}

function Pilot() {
  const { me } = useSession();
  const staff = me.role !== "farmer";
  const [lang,setLang] = useState(me.language==="hi"?1:0);
  const t = translator(lang);
  const [tab,setTab] = useState("check");
  const [list,setList] = useState(null);
  const [report,setReport] = useState(null);
  const [photos,setPhotos] = useState([]);
  const [context,setContext] = useState({});
  const [replies,setReplies] = useState({});
  const [permissions,permit] = useState({});
  const [research,setResearch] = useState([]);
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const [view,setView] = useState("leaf");
  const [draftId,setDraftId] = useState(()=>crypto.randomUUID());
  const last = report?.rounds?.at(-1);
  const total = (report?.photos.length || 0)+photos.length;
  const mine = list?.rows.filter(r=>r.own) ?? [];
  const queue = list?.rows.filter(r=>!r.own) ?? [];
  const api = useCallback(async payload=>{
    const response = await fetch("/chilli/service",{method:"POST",headers:{
      "Content-Type":"application/json","X-CSRF-Token":me.csrf_token
    },body:JSON.stringify(payload),cache:"no-store"});
    if (!response.headers.get("content-type")?.includes("application/json")) throw Error("Service unavailable.");
    const data = await response.json();
    if (!response.ok) {
      // Server diagnostics may include the provider name or deployment settings.
      const unavailable = {
        429: "Too many checks. Please try again later.",
        502: "No reliable result returned. Try a clearer photo or retry later.",
        503: "Analysis is unavailable. Please check the server setup or retry later.",
        504: "Analysis timed out. Please try again."
      };
      throw Error(unavailable[response.status] || data.error || "Request failed.");
    }
    return data;
  },[me.csrf_token]);
  useEffect(()=>{
    let live=true;
    api({action:"list"}).then(data=>{if(live)setList(data);},e=>{if(live)setError(e.message);});
    return ()=>{live=false;};
  },[api]);

  function reset(next=null) {
    setReport(next);
    setContext(next?.rounds?.at(-1).context ?? {});
    setPhotos([]); setReplies({}); permit({}); setView("leaf");
    setDraftId(crypto.randomUUID());
  }
  async function perform(work) {
    setError(""); setBusy(true);
    try { await work(); }
    catch (e) { setError(e.message || "Could not finish. Please try again."); }
    finally { setBusy(false); }
  }
  function navigate(target) {
    if (photos.length && !window.confirm(t("Discard unsent photos?|फ़ोटो हटाएँ?|મોકલ્યા વગરના ફોટા કાઢવા છે?"))) return;
    perform(async()=>{
      if (target==="research") setResearch((await api({action:"research"})).rows);
      reset(); setTab(target);
      setList(await api({action:"list"}));
    });
  }
  function submit(action,extra={}) {
    perform(async()=>{
      const data = await api({action,id:report.id,revision:report.revision,...extra});
      reset(data.removed?null:data);
      if (data.removed) setTab("history");
      setList(await api({action:"list"}));
    });
  }
  function upload(e) {
    const files = [...e.target.files];
    e.target.value="";
    perform(async()=>{
      if (files.length+total>6) throw Error(t("Up to six photos.|अधिकतम छह फोटो।|વધુમાં વધુ છ ફોટા."));
      const added=[];
      for (const file of files) added.push({...await prepare(file),view});
      setPhotos(old=>[...old,...added]);
    });
  }
  function analyse() {
    perform(async()=>{
      let location;
      if (permissions.weather) {
        const pos = await new Promise((ok,fail)=>navigator.geolocation.getCurrentPosition(ok,fail,{timeout:9000}));
        location = {latitude:+pos.coords.latitude.toFixed(1),longitude:+pos.coords.longitude.toFixed(1)};
      }
      const next = await api({action:"analyse",id:report?.id ?? draftId,revision:report?.revision ?? 0,
        photos,context,answers:replies,location,...permissions});
      reset(next); window.scrollTo(0,0);
      setList(await api({action:"list"}));
    });
  }
  const tabs = { check:"New check|नई जाँच|નવી તપાસ", history:"My reports|मेरी रिपोर्ट|મારા અહેવાલ",
    ...(staff?{queue:"Review queue",research:"Research"}:{}) };
  const consents = {
    process:"Process and save this case on the pilot server.|इस केस को सर्वर पर जाँचें और सहेजें।|આ કેસ સર્વર પર તપાસો અને સાચવો.",
    gemini:"Send all photos, details and answers to Google’s AI service for this check.|इस जाँच के लिए सभी फ़ोटो, जानकारी और जवाब Google की एआई सेवा को भेजें।|આ તપાસ માટે બધા ફોટા, વિગતો અને જવાબો Google ની AI સેવાને મોકલો.",
    weather:"Optional · Use approximate location with Open-Meteo and send weather to the AI service.|वैकल्पिक · अनुमानित स्थान से Open-Meteo का मौसम एआई सेवा को भेजें।|વૈકલ્પિક · અંદાજિત સ્થાનથી Open-Meteo નું હવામાન AI સેવાને મોકલો."
  };
  return <main className="ck" lang={["en","hi","gu"][lang]}>
    <fieldset disabled={busy}>
      <header className="ck-row ck-controls">
        <Link href="/fields">← KSHETRA</Link>
        <select aria-label="Language" value={lang} onChange={e=>setLang(+e.target.value)}>
          {languages.map((s,i)=><option key={s} value={i}>{s}</option>)}
        </select>
      </header>
      <div className="ck-layout">
        <nav className="ck-controls">
          <span className="ck-tag">KSHETRA / 01</span>
          {Object.entries(tabs).map(([k,v])=><button key={k} aria-pressed={tab===k && !(k==="check" && report)} onClick={()=>navigate(k)}>{t(v)}</button>)}
          <Link href="/fields">{t("My fields|मेरे खेत|મારા ખેતર")} ↗</Link>
          <Link href="/settings">{t("Settings|सेटिंग|સેટિંગ્સ")} ↗</Link>
        </nav>
        <div className="ck-body">
          <div className="ck-row"><h1>{t("Chilli check|मिर्च जाँच|મરચાંની તપાસ")}</h1><span className="ck-tag">GUJARAT · PILOT</span></div>
          {busy && <p role="status">{t("Working…|कृपया प्रतीक्षा करें…|રાહ જુઓ…")}</p>}
          {error && <p role="alert">{error}</p>}
          {!list && !error && <p>…</p>}
          {tab==="research" && <Research rows={research}/>}
          {["queue","history"].includes(tab) && <section className="ck-card">
            <h2>{t(tabs[tab])}</h2>
            {!(tab==="queue"?queue:mine).length && <p>{t("No reports yet.|अभी कोई रिपोर्ट नहीं।|હજી કોઈ અહેવાલ નથી.")}</p>}
            {(tab==="queue"?queue:mine).map(r=><button key={r.id} className="ck-record" onClick={()=>perform(async()=>{
              reset(await api({action:"get",id:r.id})); setTab("check");
            })}>#{r.id.slice(0,8)} · {new Date(r.changed).toLocaleString()} · {r.reviewed?t("Reviewed|समीक्षित|સમીક્ષા થઈ"):r.shared?t("Pending|लंबित|બાકી"):t("Private|निजी|ખાનગી")} →</button>)}
          </section>}
          {tab==="check" && <>
            {!report && list && <div className="ck-stats">
              {[[mine.length,"Reports|रिपोर्ट|અહેવાલ"],[mine.filter(r=>r.shared&&!r.reviewed).length,"In review|समीक्षा में|સમીક્ષામાં"],[mine.filter(r=>r.reviewed).length,"Reviewed|समीक्षित|સમીક્ષા થઈ"]].map(([count,label])=><div key={label}><b>{count}</b>{t(label)}</div>)}
            </div>}
            {report?.blind && <BlindReview report={report} t={t} submit={submit}/>}
            {last && <section className="ck-card">
              <div className="ck-row"><span className="ck-tag">#{report.id.slice(0,8)} · {t("Saved|सहेजा गया|સાચવ્યું")}</span>
                <button className="ck-controls" onClick={()=>window.print()}>{t("Print / Save PDF|प्रिंट / PDF|પ્રિન્ટ / PDF")}</button></div>
              <div className="ck-grid"><Viewer key={report.revision} photos={report.photos} result={last.result} t={t}/><Result round={last} t={t}/></div>
              {report.rounds.length>1 && <details open><summary>{t("Earlier assessments|पहले की जाँच|અગાઉની તપાસ")}</summary>
                {report.rounds.slice(0,-1).map(r=><Result key={r.at} round={r} t={t}/>)}</details>}
              {report.review && <div className="ck-note"><strong>{t("Expert review|विशेषज्ञ की राय|નિષ્ણાત સમીક્ષા")} · {report.review.method}</strong>
                <p>{report.review.causes.map(t).join(", ")}</p><p>{report.review.note}</p></div>}
              {report.own && <div className="ck-controls">
                <p>{t("Sharing applies to this whole case, including future updates.|साझा करने में आगे के बदलाव भी शामिल हैं।|આગામી ફેરફારો પણ શેર થશે.")}</p>
                <div className="ck-row">
                  <button aria-pressed={report.shared} onClick={()=>submit("permissions",{shared:!report.shared,research:report.research})}>
                    {report.shared?t("Stop expert sharing|साझा करना रोकें|શેર બંધ કરો"):t("Share with reviewers|विशेषज्ञ को भेजें|નિષ્ણાતને મોકલો")}</button>
                  <button aria-pressed={report.research} onClick={()=>submit("permissions",{shared:report.shared,research:!report.research})}>
                    {report.research?t("Withdraw research consent|शोध की अनुमति हटाएँ|સંશોધન મંજૂરી પાછી લો"):t("Allow coded research export|शोध हेतु कोडित डेटा दें|સંશોધન માટે કોડ કરેલ માહિતી આપો")}</button>
                  <button onClick={()=>{if(window.confirm(t("Delete this case permanently?|केस हमेशा के लिए हटाएँ?|કેસ કાયમ કાઢવો છે?")))submit("delete");}}>{t("Delete|हटाएँ|કાઢો")}</button>
                </div>
              </div>}
            </section>}
            {(!report || (report.own && (!report.review || report.review.method==="more"))) && <section className="ck-card ck-controls">
              <div className="ck-grid">
                <div>
                  <span className="ck-tag">01 / {t("Evidence|तस्वीरें|ફોટા")}</span>
                  <h2>{t(report?"Add evidence|जानकारी जोड़ें|માહિતી ઉમેરો":"Show the affected plant|प्रभावित पौधा दिखाएँ|અસરગ્રસ્ત છોડ બતાવો")}</h2>
                  {!!photos.length && <Viewer photos={photos} t={t}/>}
                  {photos.map((p,i)=><div className="ck-row" key={i}>
                    <select aria-label={"Photo "+(i+1)} value={p.view} onChange={e=>setPhotos(photos.map((x,j)=>i===j?{...x,view:e.target.value}:x))}>
                      {views.map(v=><option value={v} key={v}>{i+1} · {t(v)}</option>)}</select>
                    <button onClick={()=>setPhotos(photos.filter((_,j)=>i!==j))}>{t("Remove|हटाएँ|કાઢો")}</button>
                  </div>)}
                  {total<6 && <div className="ck-drop">
                    <label>{t("Next photo|अगली तस्वीर|આગલો ફોટો")} · {total}/6
                      <select value={view} onChange={e=>setView(e.target.value)}>{views.map(v=><option key={v} value={v}>{t(v)}</option>)}</select>
                    </label>
                    <div className="ck-row">
                      <label className="ck-pick">＋ {t("Upload|अपलोड|અપલોડ")}<input type="file" multiple accept="image/jpeg,image/png,image/webp" onChange={upload}/></label>
                      <label className="ck-pick">{t("Camera|कैमरा|કૅમેરા")}<input type="file" capture="environment" accept="image/*" onChange={upload}/></label>
                    </div>
                    <small>JPEG · PNG · WebP / 12 MB</small>
                  </div>}
                </div>
                <div>
                  <span className="ck-tag">02 / {t("Field context|खेत की जानकारी|ખેતરની માહિતી")}</span>
                  <h2>{t("What have you noticed?|आपने क्या देखा?|તમે શું જોયું?")}</h2>
                  {last?.result.questions.map(q=><label key={q}>{t(q)}
                    <select value={replies[q]??""} onChange={e=>setReplies({...replies,[q]:e.target.value})}>
                      <option value="" disabled>—</option>{answers.map(a=><option key={a} value={a}>{t(a)}</option>)}
                    </select></label>)}
                  <p className="ck-muted">{t("Optional. Leave out names, faces, addresses and phone numbers.|नाम, चेहरे, पते और फ़ोन नंबर न दें।|નામ, ચહેરા, સરનામાં અને ફોન નંબર આપશો નહીં.")}</p>
                  <label>{t("notes")}<textarea maxLength={350} value={context.notes??""} onChange={e=>setContext({...context,notes:e.target.value})}/></label>
                  <details><summary>{t("Add field details|खेत की जानकारी जोड़ें|ખેતરની માહિતી ઉમેરો")}</summary>
                    <div className="ck-fields">{fields.filter(k=>k!=="notes").map(k=><label key={k}>{t(k)}
                      <input maxLength={100} type={k==="onset"?"date":"text"} value={context[k]??""} onChange={e=>setContext({...context,[k]:e.target.value})}/></label>)}</div>
                  </details>
                </div>
              </div>
              {Object.entries(consents).map(([k,label])=><label key={k} className="ck-choice">
                <input type="checkbox" checked={!!permissions[k]} onChange={e=>permit({...permissions,[k]:e.target.checked})}/>{t(label)}</label>)}
              {list && !list.ready && <p className="ck-note">{t("AI analysis needs server setup|एआई जाँच के लिए सर्वर सेटअप आवश्यक है|AI તપાસ માટે સર્વર સેટઅપ જરૂરી છે")}</p>}
              <button className="ck-primary" disabled={!list?.ready || !total || !permissions.process || !permissions.gemini} onClick={analyse}>
                {busy?"…":t(report?"Reassess and save|फिर जाँचें और सहेजें|ફરી તપાસો અને સાચવો":"Analyse and save|जाँचें और सहेजें|તપાસો અને સાચવો")} →
              </button>
            </section>}
          </>}
        </div>
      </div>
    </fieldset>
  </main>;
}
