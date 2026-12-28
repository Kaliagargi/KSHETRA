"use client";

import { useState } from "react";
import Image from "next/image";

export async function prepare(file) {
  if (!["image/jpeg","image/png","image/webp"].includes(file.type) || file.size > 12582912)
    throw Error("Use a JPEG, PNG or WebP under 12 MB.");
  const source = await createImageBitmap(file);
  try {
    const factor = Math.min(1,1280/Math.max(source.width,source.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(source.width*factor);
    canvas.height = Math.round(source.height*factor);
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(source,0,0,canvas.width,canvas.height);
    return { data:canvas.toDataURL("image/jpeg",0.88).split(",")[1],view:"leaf" };
  } finally { source.close(); }
}

export function Viewer({ photos, result, t }) {
  const [selected,setSelected] = useState(0);
  const [overlay,setOverlay] = useState(true);
  const [opacity,setOpacity] = useState(55);
  const [zoom,setZoom] = useState(false);
  const index = Math.min(selected,photos.length-1);
  const regions = result?.regions?.filter(r=>r.photo===index) ?? [];
  const current = photos[index];
  if (!current) return null;
  return <div className="ck-view">
    <div className={zoom ? "ck-zoom" : ""}>
      <div className="ck-photo">
        <Image unoptimized width={900} height={900} alt={t(current.view)} src={"data:image/jpeg;base64,"+current.data} />
        {overlay && <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">
          {regions.map(({box:[y,x,b,r]},i)=><rect key={i} x={x} y={y} width={r-x} height={b-y}
            stroke="#fff" strokeWidth="5" fill="#ffb12c" fillOpacity={opacity/100}/>)}
        </svg>}
      </div>
    </div>
    <div className="ck-row ck-controls">
      <button onClick={()=>setZoom(!zoom)}>{zoom?"−":"+"} {t("Zoom|ज़ूम|ઝૂમ")}</button>
      <button aria-pressed={!overlay || !regions.length} onClick={()=>setOverlay(false)}>{t("Original|मूल|મૂળ")}</button>
      <button disabled={!regions.length} aria-pressed={overlay && !!regions.length} onClick={()=>setOverlay(true)}>{t("Regions|क्षेत्र|વિસ્તાર")}</button>
    </div>
    {result && <p className="ck-muted">{regions.length ? t("Gemini marked|Gemini संकेत|Gemini નિશાન")+" · "+regions.map(r=>t(r.sign)).join(", ") :
      t("No regions returned for this view.|इस फोटो में क्षेत्र नहीं मिले।|આ ફોટામાં વિસ્તાર મળ્યા નથી.")}</p>}
    {overlay && regions.length>0 && <label className="ck-controls">{t("Opacity|अपारदर्शिता|અપારદર્શિતા")} {opacity}%
      <input type="range" value={opacity} onChange={e=>setOpacity(+e.target.value)}/></label>}
    <div className="ck-row">{photos.map((p,i)=><button key={i} aria-pressed={i===index} onClick={()=>setSelected(i)}>{i+1} · {t(p.view)}</button>)}</div>
    <div className="ck-paper">{photos.map((p,i)=><Image unoptimized key={i} alt={t(p.view)} width={150} height={150} src={"data:image/jpeg;base64,"+p.data}/>)}</div>
  </div>;
}

export function Result({ round, t }) {
  const { result:r,conditions:w } = round;
  return <article>
    <div className="ck-row"><strong className="ck-tag">{t("AI observation|एआई अवलोकन|AI અવલોકન")}</strong><span className="ck-pill">{t(r.state)}</span></div>
    <h2>{t(r.signs[0] || r.state)}</h2>
    <p>{r.signs.slice(1).map(t).join(" · ")}</p>
    <p className="ck-muted">{round.model} · {(round.ms/1000).toFixed(2)} s · {new Date(round.at).toLocaleString()}</p>
    <p className="ck-note">{t("Preliminary only. Ask a specialist before spraying or removing plants.|शुरुआती जाँच। छिड़काव या पौधे हटाने से पहले विशेषज्ञ से पूछें।|પ્રાથમિક તપાસ. છંટકાવ કે છોડ દૂર કરતાં પહેલાં નિષ્ણાતને પૂછો.")}</p>
    {r.possibilities.length>0 && <h3>{t("What could explain this?|संभावित कारण|સંભવિત કારણો")}</h3>}
    {r.possibilities.map(p=><div key={p.cause} className="ck-cause">
      <div className="ck-row"><b>{t(p.cause)}</b><span className="ck-pill">{t(p.strength)}</span></div>
      <p>{t("Visible|दिखा|દેખાય છે")} · {p.support.map(t).join(", ")}</p>
      {!!p.against.length && <p>{t("Conflicting signs|विरोधी संकेत|વિરોધી સંકેતો")} · {p.against.map(t).join(", ")}</p>}
      <p>{t("Check next|आगे देखें|હવે તપાસો")} · {t(p.need)}</p>
    </div>)}
    {r.request.length>0 && <p><b>{t("Suggested photos|सुझाई गई तस्वीरें|સૂચવેલા ફોટા")}</b> · {r.request.map(t).join(", ")}</p>}
    {round.weatherConsent && <p className="ck-muted">{w ? "Open-Meteo · "+w.time+" IST · "+w.celsius+" °C · "+w.humidity+"% RH · "+w.rainMm+" mm · "+w.windKmh+" km/h" : t("Weather unavailable|मौसम उपलब्ध नहीं|હવામાન ઉપલબ્ધ નથી")}</p>}
    {Object.entries(round.context).map(([k,v])=>v && <p key={k}>{t(k)} · {v}</p>)}
    {Object.entries(round.answers).map(([k,v])=><p key={k}>{t(k)} {t(v)}</p>)}
    {round.previousReview && <p>{t("Expert|विशेषज्ञ|નિષ્ણાત")} · {round.previousReview.note}</p>}
  </article>;
}
