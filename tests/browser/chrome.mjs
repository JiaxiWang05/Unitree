import {spawn} from "node:child_process"; import fs from "node:fs";
export async function open(url,{chrome,port=9333,profile,size=[1440,900]}){
 const p=spawn(chrome,["--headless=new","--no-sandbox","--no-first-run","--use-mock-keychain","--remote-debugging-port="+port,"--user-data-dir="+profile,`--window-size=${size}`,"about:blank"],{stdio:"ignore"});
 let t;for(let i=0;i<60;i++){try{t=(await(await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x=>x.type=="page");if(t)break}catch{}await new Promise(r=>setTimeout(r,250))}
 const w=new WebSocket(t.webSocketDebuggerUrl);await new Promise(r=>w.onopen=r);let n=0;const wait={},errors=[];
 w.onmessage=m=>{const d=JSON.parse(m.data);if(d.id){wait[d.id](d);delete wait[d.id]}else if(d.method=="Runtime.exceptionThrown")errors.push(d.params.exceptionDetails.exception?.description||d.params.exceptionDetails.text)};
 const c=(method,params={})=>new Promise(r=>{wait[++n]=r;w.send(JSON.stringify({id:n,method,params}))});
 await c("Runtime.enable");await c("Page.enable");await c("Emulation.setDeviceMetricsOverride",{width:size[0],height:size[1],deviceScaleFactor:1,mobile:false});await c("Page.navigate",{url});
 for(let i=0;i<75;i++){const r=await c("Runtime.evaluate",{expression:"document.readyState=='complete'&&location.href!='about:blank'",returnByValue:true});if(r.result?.result?.value)break;await new Promise(r=>setTimeout(r,200))} // the page is there before anything is asked of it
 const js=async e=>{const r=await c("Runtime.evaluate",{expression:e,awaitPromise:true,returnByValue:true});if(r.result.exceptionDetails)throw Error(e+": "+JSON.stringify(r.result.exceptionDetails.exception?.description));return r.result.result.value};
 const until=async(e,s=15)=>{for(let i=0;i<s*5;i++){if(await js(e))return true;await new Promise(r=>setTimeout(r,200))}throw Error("never: "+e+"\n"+await js("document.body.innerText"))};
 const shot=async f=>fs.writeFileSync(f,Buffer.from((await c("Page.captureScreenshot",{format:"png"})).result.data,"base64"));
 const mouse=async(x,y,n=1)=>{await c("Input.dispatchMouseEvent",{type:"mouseMoved",x,y});for(let i=1;i<=n;i++){if(i>1)await new Promise(r=>setTimeout(r,300));for(const type of ["mousePressed","mouseReleased"])await c("Input.dispatchMouseEvent",{type,x,y,button:"left",clickCount:i})}};
 const resize=(width,height)=>c("Emulation.setDeviceMetricsOverride",{width,height,deviceScaleFactor:1,mobile:false});
 return {js,until,shot,errors,mouse,resize,close:()=>{w.close();p.kill()}}}
