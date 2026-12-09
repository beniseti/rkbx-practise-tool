const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const p=await b.newPage();
await p.goto('file://'+__dirname+'/dossier.html');await p.waitForTimeout(800);
await p.pdf({path:__dirname+'/dossier.pdf',width:'297mm',height:'210mm',printBackground:true});
await p.setViewportSize({width:1123,height:794});await p.screenshot({path:'/tmp/claude-0/s/935103546730/scratchpad/d.png',fullPage:true});await b.close()})();
