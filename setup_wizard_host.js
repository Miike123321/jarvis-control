"use strict";
(() => {
 const el=document.getElementById("jarvis-setup-mount");
 if (!el || !window.JarvisSetupWizard) return;
 let wizard, saved=null, busy=false;
 const initial={backendAvailable:false,currentStep:0};
 async function check(){
   if(busy)return; busy=true;
   const current=wizard.getState().currentStep;
   try{
     const r=await fetch("/api/setup/status",{cache:"no-store",credentials:"same-origin"});
     if(!r.ok) throw new Error("Check unavailable");
     const d=await r.json();
     wizard.update({...d,currentStep:current});
   }catch(e){wizard.update({...initial,currentStep:current,error:"Setup status unavailable. No connection confirmed."});}
   finally{busy=false;}
 }
 wizard=window.JarvisSetupWizard.mount(el,{data:initial,onPersist:s=>saved=s,onResumeRequest:()=>saved,onAction:e=>{
   if(e.action==="check")check();
   else wizard.setError("This integration is not wired yet; no action was executed.",e.stepId);
 }});
 if(location.hash==="#setup")check();
 window.addEventListener("hashchange",()=>{if(location.hash==="#setup")check();});
})();
