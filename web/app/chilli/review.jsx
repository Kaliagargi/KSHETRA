"use client";

import { useState } from "react";
import { causes } from "./words.mjs";
import { Viewer } from "./viewer";

export function BlindReview({ report, t, submit }) {
  const [labels,setLabels] = useState([]);
  const [note,setNote] = useState("");
  const [method,setMethod] = useState("unresolved");
  return <section className="ck-card ck-grid">
    <Viewer photos={report.photos} t={t}/>
    <div>
      <span className="ck-tag">Independent review</span>
      <h2>Record your assessment</h2>
      <p>AI results stay hidden until you submit. Review only what the evidence supports.</p>
      {Object.entries({...report.context,...report.answers}).map(([k,v])=>v && <p key={k}><b>{t(k)}</b> · {Object.hasOwn(report.answers,k)?t(v):v}</p>)}
      {report.conditions && <p>Open-Meteo · {report.conditions.celsius} °C · {report.conditions.humidity}% RH</p>}
      <div className="ck-row">{causes.map(k=><button key={k} aria-pressed={labels.includes(k)}
        onClick={()=>setLabels(labels.includes(k)?labels.filter(x=>x!==k):[...labels,k])}>{t(k)}</button>)}</div>
      <label>Basis for review<select value={method} onChange={e=>setMethod(e.target.value)}>
        <option value="unresolved">Unresolved</option><option value="more">Request more evidence</option>
        <option value="photo">Photo opinion</option><option value="field">Field inspection</option>
        <option value="lab">Lab evidence available</option>
      </select></label>
      <label>Observations for the grower<textarea value={note} maxLength={600} onChange={e=>setNote(e.target.value)}/></label>
      <button disabled={!note.trim()} className="ck-primary" onClick={()=>submit("review",{labels,note,method})}>Submit and compare</button>
    </div>
  </section>;
}

function download(rows,format) {
  const keys = Object.keys(rows[0]);
  const safe = value => '"' + String(value).replace(/^[=+@-]/,"'$&").replaceAll('"','""') + '"';
  const data = format==="json" ? JSON.stringify(rows,null,2) :
    [keys.join(","),...rows.map(r=>keys.map(k=>safe(r[k])).join(","))].join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));
  link.download = "chilli-reviews."+format;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}

export function Research({ rows }) {
  const comparable = rows.filter(r=>["photo","field","lab"].includes(r.method) && r.review.length && r.final.length);
  const overlap = comparable.filter(r=>r.final.some(k=>r.review.includes(k))).length;
  return <section className="ck-card">
    <span className="ck-tag">Research · consented reviews</span>
    <h2>{rows.length} reviewed cases</h2>
    {!rows.length ? <p>No reviewed cases with active research consent.</p> : <>
      <p>{new Set(rows.map(r=>r.group)).size} growers · {new Set(rows.flatMap(r=>r.images)).size} distinct image hashes</p>
      <p>{rows.filter(r=>r.rounds>1).length} reassessed · {rows.filter(r=>r.initial[0]!==r.final[0]).length} changed leading hypothesis</p>
      <p>{Math.round(rows.reduce((s,r)=>s+r.latency,0)/rows.length)} ms mean final latency</p>
      <p>{comparable.length ? overlap+" of "+comparable.length+" comparable reviews agree with the AI on at least one possible cause." : "No comparable reviews."} Agreement does not establish diagnostic accuracy.</p>
      <p>Group by grower and repeated photos before splitting. Check for near copies manually. Export excludes images, location and free text.</p>
      <div className="ck-row">{["csv","json"].map(f=><button key={f} onClick={()=>download(rows,f)}>Export {f.toUpperCase()}</button>)}</div>
    </>}
  </section>;
}
