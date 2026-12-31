// The same small set of commands as chrome.mjs, for Firefox (the browser that comes with Ubuntu), through geckodriver.
import {spawn} from "node:child_process"; import fs from "node:fs";
export async function open(url,{driver="geckodriver",port=4444,size=[1440,900]}){
 const p=spawn(driver,["--port",String(port)],{stdio:"ignore"}),at=`http://127.0.0.1:${port}`;
 const call=async(method,path,body)=>{const r=await fetch(at+path,{method,headers:{"Content-Type":"application/json"},body:body&&JSON.stringify(body)}),j=await r.json();if(!r.ok)throw Error(path+": "+JSON.stringify(j.value).slice(0,400));return j.value};
 for(let i=0;i<60;i++){try{if((await call("GET","/status")).ready)break}catch{}await new Promise(r=>setTimeout(r,250))}
 const s=await call("POST","/session",{capabilities:{alwaysMatch:{browserName:"firefox","moz:firefoxOptions":{args:["-headless",`--width=${size[0]}`,`--height=${size[1]}`]}}}}),me="/session/"+s.sessionId;
 await call("POST",me+"/url",{url});
 const js=async e=>{const r=await call("POST",me+"/execute/async",{script:"const done=arguments[arguments.length-1];Promise.resolve().then(()=>(0,eval)(arguments[0])).then(v=>done({v}),e=>done({e:String(e)}))",args:[e]});if(r.e)throw Error(e+": "+r.e);return r.v};
 await js("window.wrong=[];addEventListener('error',e=>wrong.push(e.message));addEventListener('unhandledrejection',e=>wrong.push(String(e.reason)));1");
 const errors=[],until=async(e,s=15)=>{for(let i=0;i<s*5;i++){if(await js(e))return true;await new Promise(r=>setTimeout(r,200))}throw Error("never: "+e+"\n"+await js("document.body.innerText"))};
 const shot=async f=>{fs.writeFileSync(f,Buffer.from(await call("GET",me+"/screenshot"),"base64"));errors.splice(0,errors.length,...await js("window.wrong||[]"))};
 const mouse=(x,y,n=1)=>call("POST",me+"/actions",{actions:[{type:"pointer",id:"m",parameters:{pointerType:"mouse"},actions:[{type:"pointerMove",x:Math.round(x),y:Math.round(y),duration:0},...Array.from({length:n},(_,i)=>[...(i?[{type:"pause",duration:300}]:[]),{type:"pointerDown",button:0},{type:"pointerUp",button:0}]).flat()]}]});
 const resize=(width,height)=>call("POST",me+"/window/rect",{width,height});
 return {js,until,shot,errors,mouse,resize,close:async()=>{await call("DELETE",me).catch(()=>0);p.kill()}}}
