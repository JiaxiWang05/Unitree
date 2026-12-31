// Clicks through the control page in a real browser, as the user does: node panel.mjs URL PROGRAM FOLDER (Chrome, or geckodriver for Firefox). Needs node 22.
const [url,program,out]=process.argv.slice(2),fox=/gecko/.test(program),{open}=await import(fox?"./firefox.mjs":"./chrome.mjs"),b=await open(url,{chrome:program,driver:program,profile:out+"/chrome",size:[1440,900]});
const wait=ms=>new Promise(r=>setTimeout(r,ms)),need=(ok,what)=>{if(!ok)throw Error(what)};
// A real mouse, not element.click(): something that lies on a button must be noticed. The page ignores clicks in the first 0.6 s after it has changed.
const seen=t=>`[...document.querySelectorAll("button")].filter(e=>e.offsetParent&&e.innerText.includes(${JSON.stringify(t)}))[0]`;
const covered='[...document.querySelectorAll("button")].filter(e=>e.offsetParent&&getComputedStyle(e).pointerEvents!="none").flatMap(e=>{const r=e.getBoundingClientRect();return [.08,.5,.92].filter(f=>{const h=document.elementFromPoint(r.x+r.width*f,r.y+r.height/2);return h&&!e.contains(h)}).map(f=>e.innerText.split("\\n")[0]+" at "+f)})';
const click=async(t,n)=>{await b.until("!!"+seen(t),30);await wait(700);const p=await b.js(`(()=>{const e=${seen(t)};e.scrollIntoView({block:"nearest"});const r=e.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`),c=await b.js(covered);need(!c.length,"something lies on: "+c);await b.mouse(...p,n)};
const asks=async t=>{await b.until(`!document.querySelector("#ask").hidden&&document.querySelector("#ask").innerText.includes(${JSON.stringify(t)})`,40)};
await b.until('!document.querySelector("#home").hidden&&document.querySelector("#p-robot").innerText=="Robot connected"');
await click("Head");await b.until('document.body.dataset.cam=="head"&&document.querySelector(".spot.on").innerText.includes("The webcam is here")');await b.until("document.fonts.check('16px Archivo')&&[...document.querySelectorAll('#pic img')].every(i=>i.naturalWidth>800)");await wait(1500);
for(const [w,h] of [[1366,768],[1920,1080],[1440,900]]){await b.resize(w,h);await wait(400);const c=await b.js(covered);need(!c.length,`${w} x ${h}: something lies on ${c}`)}
await b.shot(out+"/1-home.png");
await click("Start");await asks("Did you hear");await b.shot(out+"/2-question.png");await click("Yes");await asks("stand 1.5 m");await click("Continue");
await asks("tilt the webcam UP");await b.shot(out+"/3-tilt.png");await click("Look again");
await b.until('!document.querySelector("#show").hidden&&document.querySelector("#log").textContent.includes("POINT IS OPEN")',40);await wait(1500);await b.shot(out+"/4-live.png");await click("Stop");
await b.until('!document.querySelector("#end").hidden',60);await b.shot(out+"/5-end.png");const end=await b.js('document.querySelector("#end").innerText');await click("See the results");await b.until('!document.querySelector("#doc").hidden');await b.shot(out+"/6-results.png");
const text=await b.js('document.querySelector("#doc article").innerText');await b.js('document.querySelector("#doc .close").click()');await click("Home");await b.until('document.querySelector("#startwhy").textContent.includes("already today")');
// A double click answers one question, not two. And the page after a program is that of this program, also when it wrote as many lines as the one before.
const ends=async t=>b.until(`!document.querySelector("#end").hidden&&document.querySelector("#end").innerText.includes(${JSON.stringify(t)})`,20);
await click("Tools");await wait(300);need(await b.js('document.querySelectorAll("#tabs .on").length')==1,"two tabs are on");await click("Small check");await asks("First one?");await click("Yes",2);await asks("Second one?");await wait(1200);await asks("Second one?");await click("Yes");await ends("It stopped because of a problem");
await click("Try again");await asks("First one?");await click("Yes");await asks("Second one?");await click("Yes");await ends("Finished");
// What the page says at the end, for ends that are hard to produce here.
let nth=0;const says=async(o,more={},where="#end")=>{const j={began:++nth,...o};await b.js(`(()=>{const s=document.createElement("script");s.textContent='news({...V,...'+${JSON.stringify(JSON.stringify(more))}+',job:{...V.job,page:null,notes:[],said:[],asked:null,stopping:null,open:false,number:1,...'+${JSON.stringify(JSON.stringify(j))}+'}});document.body.dataset.says=document.querySelector("${where}").innerText';document.head.append(s)})()`);return b.js("document.body.dataset.says")};
const cut=await says({kind:"session",open:true,code:-1,stopping:1});need(cut.includes("still on the robot")&&cut.includes("Copy them now")&&!cut.includes("saved"),"cut off while copying: "+cut);
const early=await says({kind:"session",code:-1,stopping:1});need(early.includes("It had not started to talk yet"),early);
const upd=[await says({kind:"update",code:-1,stopping:1}),await says({kind:"update",code:1,reason:"fatal: no internet"}),await says({kind:"update",code:0})];need(upd[0].includes("was stopped")&&upd[1].includes("did not work")&&upd[2].includes("Up to date"),upd.join(" | "));
const lost=await says({kind:"session",open:true,code:null},{robot:false,live:false},"#step");need(lost.includes("The robot does not answer"),lost);
const dots=await b.js('CSS.supports("-webkit-text-security","disc")');console.log(JSON.stringify({dots,end,results:text.length,errors:b.errors}));await b.close();process.exit(b.errors.length||!dots||!end.includes("Everything is saved")||text.length<100?1:0);
