const $=s=>document.querySelector(s);
const T={en:{h1:"Resume upload karo, apna job role pata karo",sub:"Upload your resume. We find the roles that fit you, what skills you are missing, and how to learn them, free.",drop:"Drop your resume here or click to browse",priv:"stored only as extracted skills",extra:"No resume? Or want to add skills? Type them (comma separated)",go:"Find my job roles",you:"Your profile",skills:"Skills we found",top:"Best-fit roles for you",tips:"Resume improvement tips",hist:"Previous analyses"},
hi:{h1:"रिज़्यूमे अपलोड करो, अपना जॉब रोल पता करो",sub:"रिज़्यूमे अपलोड करें। हम बताएँगे कौन-से रोल आपके लिए सही हैं, कौन-सी स्किल कम है और उसे मुफ़्त में कैसे सीखें।",drop:"रिज़्यूमे यहाँ छोड़ें या क्लिक करें",priv:"सिर्फ़ स्किल्स सेव होती हैं",extra:"रिज़्यूमे नहीं है? या स्किल जोड़नी हैं? यहाँ लिखें (कॉमा से अलग)",go:"मेरे जॉब रोल खोजें",you:"आपकी प्रोफ़ाइल",skills:"मिली हुई स्किल्स",top:"आपके लिए सबसे सही रोल",tips:"रिज़्यूमे सुधारने के सुझाव",hist:"पिछले विश्लेषण"}};
let lang=localStorage.lang||"en";
function applyLang(){document.querySelectorAll("[data-i]").forEach(e=>e.textContent=T[lang][e.dataset.i]);$("#langBtn").textContent=lang==="en"?"हिंदी":"English";document.documentElement.lang=lang}
$("#langBtn").onclick=()=>{lang=lang==="en"?"hi":"en";localStorage.lang=lang;applyLang()};applyLang();

function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e}
function chips(box,arr,cls){arr.forEach(s=>box.append(el("span","chip "+(cls||""),s)))}
const file=$("#file"),drop=$("#drop");
file.onchange=()=>{$("#fname").textContent=file.files[0]?("✓ "+file.files[0].name):""};
["dragover","dragenter"].forEach(ev=>drop.addEventListener(ev,e=>{e.preventDefault();drop.classList.add("over")}));
["dragleave","drop"].forEach(ev=>drop.addEventListener(ev,e=>{e.preventDefault();drop.classList.remove("over")}));
drop.addEventListener("drop",e=>{if(e.dataTransfer.files.length){file.files=e.dataTransfer.files;file.onchange()}});
drop.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();file.click()}});

$("#form").onsubmit=async e=>{
 e.preventDefault();const err=$("#err");err.hidden=true;
 if(!file.files[0]&&!$("#extra").value.trim()){err.textContent="Upload a resume or type some skills.";err.hidden=false;return}
 const fd=new FormData();if(file.files[0])fd.append("resume",file.files[0]);fd.append("extra_skills",$("#extra").value);
 $("#go").disabled=true;$("#loading").hidden=false;$("#result").hidden=true;
 try{const r=await fetch("/api/analyze",{method:"POST",body:fd});const d=await r.json();
  if(!r.ok)throw new Error(d.error||"Something went wrong");render(d);loadHist()}
 catch(x){err.textContent=x.message;err.hidden=false}
 finally{$("#go").disabled=false;$("#loading").hidden=true}
};

function render(d){
 $("#result").hidden=false;
 $("#meta").textContent=`${d.filename} · ${d.level==="fresher"?"Fresher / entry level":d.years+"+ yrs experience"} · ${d.skills.length} skills detected`;
 const sk=$("#skills");sk.replaceChildren();chips(sk,d.skills);
 const box=$("#roles");box.replaceChildren();
 d.roles.forEach((r,i)=>{
  const c=el("div","card role");
  const h=el("h3",null,(i+1)+". "+r.title);if(r.fresher_friendly)h.append(el("span","badge","Fresher OK"));
  c.append(el("div","cat",r.category),h,el("div","pct",r.score+"% match"));
  const m=el("div","meter"),b=el("i");b.style.width=r.score+"%";m.append(b);c.append(m);
  c.append(el("p","muted",r.description),el("p",null,"💰 "+r.salary));
  if(r.ready)c.append(el("p",null,"✅ You have every core skill. Start applying!"));
  if(r.matched.length){c.append(el("div","sub","You have"));const w=el("div","chips");chips(w,r.matched,"ok");c.append(w)}
  if(r.missing_core.length){c.append(el("div","sub","Must-learn (core)"));const w=el("div","chips");chips(w,r.missing_core,"miss");c.append(w)}
  if(r.missing_nice.length){c.append(el("div","sub","Bonus skills"));const w=el("div","chips");chips(w,r.missing_nice,"nice");c.append(w)}
  if(r.learn.length){const dt=el("details");dt.append(el("summary",null,"📚 Free learning plan"));
   r.learn.forEach(l=>{const p=el("div","learn",l.skill+": ");const a=el("a",null,"YouTube");a.href=l.youtube;a.target="_blank";a.rel="noopener";
    const b2=el("a",null,"Free courses");b2.href=l.course;b2.target="_blank";b2.rel="noopener";p.append(a," · ",b2);dt.append(p)});c.append(dt)}
  const L=el("div","links");L.append(el("div","sub","Find jobs"));
  Object.entries(r.links).forEach(([n,u])=>{const a=el("a",null,n+" ↗");a.href=u;a.target="_blank";a.rel="noopener";L.append(a)});c.append(L);
  box.append(c)});
 const t=$("#tips");t.replaceChildren();d.tips.forEach(x=>t.append(el("li",null,x)));
 $("#result").scrollIntoView({behavior:"smooth"});
}
$("#print").onclick=()=>window.print();

async function loadHist(){
 const rows=await (await fetch("/api/history")).json();const ul=$("#hist");ul.replaceChildren();
 $("#histCard").hidden=!rows.length;
 rows.forEach(h=>{const li=el("li");li.append(el("span",null,`${h.filename} → ${h.top_role} (${h.created_at})`));
  const w=el("span"),v=el("button",null,"View"),d=el("button","del","Delete");
  v.onclick=async()=>{render(await (await fetch("/api/analysis/"+h.id)).json())};
  d.onclick=async()=>{await fetch("/api/analysis/"+h.id,{method:"DELETE"});loadHist()};
  w.append(v,d);li.append(w);ul.append(li)})}
loadHist();